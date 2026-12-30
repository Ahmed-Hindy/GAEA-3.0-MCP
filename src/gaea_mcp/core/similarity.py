"""Classical NumPy terrain similarity descriptors (v2.8 Step A).

Computes shift- and rotation-invariant morphological fingerprints from heightmaps using only
NumPy so candidates with different seeds or layouts can be ranked against a reference terrain
at the same physical scale and resolution:

- Elevation distribution (quantiles, hypsometric mean/std/skew, dimensionless relief ratio)
- Physical slope distribution (degrees from ``width_m`` and ``relief_m``)
- Multi-scale roughness (fast separable box-filter residual RMS across spatial scales)
- Radial power spectrum (log-spaced 2D FFT rings with Hann window)
- Ridge orientation & curvature (structure-tensor coherence, sorted gradient-angle histogram,
  and convex/concave curvature balance)

Scores rank candidates by morphological similarity; they do not replace metre-error checks
or visual inspection with ``preview sheet``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .errors import GaeaError
from .scale import TerrainScale

MAX_FINGERPRINT_SIDE = 512
ROUGHNESS_SCALES = (2, 4, 8, 16, 32, 64)
SPECTRUM_BINS = 12
ORIENTATION_BINS = 16
SCALE_TOLERANCE = 0.01  # 1% relative tolerance for width_m / relief_m equality

COMPONENT_WEIGHTS: dict[str, float] = {
    "elevation": 0.20,
    "slope": 0.22,
    "roughness": 0.22,
    "spectrum": 0.18,
    "orientation": 0.08,
    "polarity": 0.10,
}

# Exponential decay scales calibrated so identical = 1.0 and distinct archetypes separate cleanly.
_COMPONENT_ALPHAS: dict[str, float] = {
    "elevation": 3.5,
    "slope": 4.0,
    "roughness": 5.0,
    "spectrum": 3.0,
    "orientation": 3.5,
    "polarity": 5.0,
}


@dataclass(frozen=True)
class TerrainFingerprint:
    """Classical morphological fingerprint of a single heightmap."""

    shape: tuple[int, int]
    width_m: float
    relief_m: float
    elevation: np.ndarray
    slope: np.ndarray
    roughness: np.ndarray
    spectrum: np.ndarray
    orientation: np.ndarray
    polarity: np.ndarray


def _downsample(height: np.ndarray, max_side: int = MAX_FINGERPRINT_SIDE) -> np.ndarray:
    """Block-average heightmap when larger than ``max_side`` to keep fingerprinting fast."""
    h, w = height.shape
    side = max(h, w)
    if side <= max_side:
        return height
    step = int(math.ceil(side / max_side))
    nh = (h // step) * step
    nw = (w // step) * step
    trimmed = height[:nh, :nw]
    return trimmed.reshape(nh // step, step, nw // step, step).mean(axis=(1, 3)).astype(np.float32)


def _box_blur(arr: np.ndarray, radius: int) -> np.ndarray:
    """Fast O(N) separable 2D box blur with edge padding."""
    k = 2 * radius + 1
    if k <= 1:
        return arr
    padded_y = np.pad(arr, ((radius, radius), (0, 0)), mode="edge")
    cs_y = np.cumsum(padded_y, axis=0, dtype=np.float64)
    cs_y = np.vstack([np.zeros((1, arr.shape[1]), dtype=np.float64), cs_y])
    blur_y = (cs_y[k:] - cs_y[:-k]) / float(k)

    padded_x = np.pad(blur_y, ((0, 0), (radius, radius)), mode="edge")
    cs_x = np.cumsum(padded_x, axis=1, dtype=np.float64)
    cs_x = np.hstack([np.zeros((arr.shape[0], 1), dtype=np.float64), cs_x])
    return ((cs_x[:, k:] - cs_x[:, :-k]) / float(k)).astype(np.float32)


def _elevation_features(h: np.ndarray, scale: TerrainScale) -> np.ndarray:
    h_min = float(h.min())
    h_max = float(h.max())
    span = h_max - h_min
    if span <= 1e-6:
        return np.zeros(11, dtype=np.float64)
    rel = (h - h_min) / span
    qs = np.quantile(rel, [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95])
    mean = float(rel.mean())
    std = float(rel.std())
    skew = float(np.mean(((rel - mean) / max(std, 1e-6)) ** 3))
    skew_scaled = float(np.tanh(skew / 3.0))
    relief_ratio = float(np.tanh((span * scale.relief_m) / max(scale.width_m, 1.0)))
    return np.concatenate([qs, np.array([mean, std, skew_scaled, relief_ratio], dtype=np.float64)])


def _slope_features(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    grad_mag = np.hypot(gx, gy)
    slope_deg = np.degrees(np.arctan(grad_mag))
    qs = np.quantile(slope_deg, [0.10, 0.25, 0.50, 0.75, 0.90, 0.95]) / 90.0
    mean = float(slope_deg.mean()) / 90.0
    std = float(slope_deg.std()) / 90.0
    flat_share = float((slope_deg < 2.0).mean())
    steep_share = float((slope_deg > 35.0).mean())
    return np.concatenate([qs, np.array([mean, std, flat_share, steep_share], dtype=np.float64)])


def _roughness_features(dz: np.ndarray) -> np.ndarray:
    span_m = float(dz.max() - dz.min())
    if span_m <= 1e-4:
        return np.zeros(len(ROUGHNESS_SCALES), dtype=np.float64)
    h, w = dz.shape
    max_r = max(1, min(h, w) // 4)
    vals: list[float] = []
    for s in ROUGHNESS_SCALES:
        r = min(max(1, s // 2), max_r)
        smooth = _box_blur(dz, r)
        residual_rms = float(np.std(dz - smooth)) / span_m
        vals.append(min(1.0, residual_rms * 2.5))
    return np.array(vals, dtype=np.float64)


def _spectrum_features(h: np.ndarray) -> np.ndarray:
    std = float(h.std())
    if std <= 1e-6:
        return np.zeros(SPECTRUM_BINS, dtype=np.float64)
    norm_h = (h - float(h.mean())) / std
    ny, nx = norm_h.shape
    win = np.outer(np.hanning(ny), np.hanning(nx))
    fft2 = np.fft.rfft2(norm_h * win)
    power = (fft2.real * fft2.real + fft2.imag * fft2.imag).astype(np.float64)

    fy = np.fft.fftfreq(ny) * ny
    fx = np.fft.rfftfreq(nx) * nx
    rad = np.hypot(fy[:, None], fx[None, :])
    nyquist = max(2.0, min(ny, nx) / 2.0)
    edges = np.geomspace(1.0, nyquist, SPECTRUM_BINS + 1)

    bins = np.zeros(SPECTRUM_BINS, dtype=np.float64)
    for i in range(SPECTRUM_BINS):
        mask = (rad >= edges[i]) & (rad < edges[i + 1])
        if np.any(mask):
            bins[i] = math.log1p(float(power[mask].mean()))
    norm_l2 = float(np.linalg.norm(bins))
    if norm_l2 > 1e-9:
        bins /= norm_l2
    return bins


def _orientation_features(dz: np.ndarray, gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    mag = np.hypot(gx, gy)
    mag_sum = float(mag.sum())
    if mag_sum <= 1e-9:
        return np.zeros(7, dtype=np.float64)

    # Structure-tensor global anisotropy (rotation-invariant: 0 = isotropic, 1 = parallel ridges).
    jxx = float(np.mean(gx * gx))
    jyy = float(np.mean(gy * gy))
    jxy = float(np.mean(gx * gy))
    coherence = math.hypot(jxx - jyy, 2.0 * jxy) / max(jxx + jyy, 1e-12)

    # Gradient-angle histogram over [0, pi), sorted descending so it is rotation-invariant.
    angles = np.mod(np.arctan2(gy, gx), math.pi)
    hist, _ = np.histogram(angles, bins=ORIENTATION_BINS, range=(0.0, math.pi), weights=mag)
    probs = hist.astype(np.float64) / max(float(hist.sum()), 1e-12)
    nz = probs[probs > 1e-12]
    entropy = float(-np.sum(nz * np.log(nz)) / math.log(ORIENTATION_BINS)) if nz.size else 0.0
    sorted_p = np.sort(probs)[::-1]
    peak_ratio = min(1.0, float(sorted_p[0]) * ORIENTATION_BINS / 6.0)
    top1 = float(sorted_p[0])
    top2 = float(sorted_p[:2].sum())
    top4 = float(sorted_p[:4].sum())

    # Convex/concave curvature balance via 5-point discrete Laplacian.
    lap = (
        np.roll(dz, 1, axis=0)
        + np.roll(dz, -1, axis=0)
        + np.roll(dz, 1, axis=1)
        + np.roll(dz, -1, axis=1)
        - 4.0 * dz
    )
    inner = lap[1:-1, 1:-1] if lap.shape[0] > 2 and lap.shape[1] > 2 else lap
    convex_share = float((inner < 0.0).mean())

    return np.array([coherence, entropy, peak_ratio, top1, top2, top4, convex_share], dtype=np.float64)


def _polarity_features(h: np.ndarray, dz: np.ndarray) -> np.ndarray:
    """Signed valley-vs-ridge descriptor (invariant to rotation/shift/mirror, flips under h -> 1 - h)."""
    h_min = float(h.min())
    h_max = float(h.max())
    span = h_max - h_min
    if span <= 1e-6:
        return np.zeros(6, dtype=np.float64)
    rel = (h - h_min) / span
    mean = float(rel.mean())
    median = float(np.median(rel))
    std = float(rel.std())
    skew = float(np.mean(((rel - mean) / max(std, 1e-6)) ** 3))
    skew_scaled = float(np.tanh(skew / 3.0))

    max_r = max(1, min(dz.shape[0], dz.shape[1]) // 4)
    tpi_pos_8 = float((dz > _box_blur(dz, min(4, max_r))).mean())
    tpi_pos_32 = float((dz > _box_blur(dz, min(16, max_r))).mean())

    lap = (
        np.roll(dz, 1, axis=0)
        + np.roll(dz, -1, axis=0)
        + np.roll(dz, 1, axis=1)
        + np.roll(dz, -1, axis=1)
        - 4.0 * dz
    )
    inner = lap[1:-1, 1:-1] if lap.shape[0] > 2 and lap.shape[1] > 2 else lap
    convex_share = float((inner < 0.0).mean())
    return np.array([mean, median, skew_scaled, tpi_pos_8, tpi_pos_32, convex_share], dtype=np.float64)


def compute_fingerprint(height: np.ndarray, scale: TerrainScale) -> TerrainFingerprint:
    """Compute a classical NumPy morphological fingerprint for a normalized ``0..1`` 2D heightmap.

    Args:
        height: 2D array of normalized height values in ``0..1``.
        scale: Physical terrain dimensions (``width_m`` and ``relief_m``).

    Returns:
        ``TerrainFingerprint`` capturing elevation, slope, roughness, spectrum, orientation, and polarity.
    """
    arr = np.asarray(height, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] < 8 or arr.shape[1] < 8:
        raise GaeaError(
            "bad_heightmap",
            f"Expected a 2D heightmap at least 8x8, got shape {arr.shape}",
            "pass a 2D height output",
        )
    if not np.all(np.isfinite(arr)):
        raise GaeaError(
            "bad_heightmap",
            "Heightmap contains NaN or Inf values",
            "fill or clean invalid pixels before comparing terrains",
        )
    h_min = float(arr.min())
    h_max = float(arr.max())
    if h_min < -1e-3 or h_max > 1.0 + 1e-3:
        raise GaeaError(
            "unnormalized_heightmap",
            f"Height values [{h_min:g}, {h_max:g}] are outside 0..1 "
            "(looks like raw metres, not a normalized height map)",
            "prepare the DEM first with images(action='prepare', kind='dem') "
            "so heights are normalized to 0..1",
        )
    orig_shape = (int(arr.shape[0]), int(arr.shape[1]))
    work = _downsample(arr, MAX_FINGERPRINT_SIDE)
    _h, w = work.shape
    dx = max(scale.width_m / max(w - 1, 1), 1e-6)
    dy = dx  # square pixels: non-square maps keep the same metre-per-pixel spacing on both axes
    dz = work.astype(np.float64) * float(scale.relief_m)
    grads = np.gradient(dz, dy, dx)
    gy = np.asarray(grads[0], dtype=np.float64)
    gx = np.asarray(grads[1], dtype=np.float64)

    return TerrainFingerprint(
        shape=orig_shape,
        width_m=float(scale.width_m),
        relief_m=float(scale.relief_m),
        elevation=_elevation_features(work, scale),
        slope=_slope_features(gx, gy),
        roughness=_roughness_features(dz),
        spectrum=_spectrum_features(work),
        orientation=_orientation_features(dz, gx, gy),
        polarity=_polarity_features(work, dz),
    )


def _close(a: float, b: float, tol: float = SCALE_TOLERANCE) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1.0)


def compare_fingerprints(a: TerrainFingerprint, b: TerrainFingerprint) -> dict[str, Any]:
    """Compare two terrain fingerprints and return a similarity score in ``0..1``.

    Args:
        a: Reference terrain fingerprint.
        b: Candidate terrain fingerprint.

    Returns:
        Dict with ``score``, ``components``, ``same_scale``, ``same_resolution``, and ``warnings``.
    """
    components: dict[str, float] = {}
    for name in COMPONENT_WEIGHTS:
        va = getattr(a, name)
        vb = getattr(b, name)
        dist = float(np.mean(np.abs(va - vb)))
        sim = 1.0 if dist == 0.0 else float(math.exp(-_COMPONENT_ALPHAS[name] * dist))
        components[name] = round(sim, 4)

    score = sum(COMPONENT_WEIGHTS[name] * components[name] for name in COMPONENT_WEIGHTS)
    same_scale = _close(a.width_m, b.width_m) and _close(a.relief_m, b.relief_m)
    same_resolution = a.shape == b.shape
    warnings: list[str] = []
    if not same_scale:
        warnings.append(
            f"different physical scales ({a.width_m:g}x{a.relief_m:g} m vs {b.width_m:g}x{b.relief_m:g} m)"
        )
    if not same_resolution:
        warnings.append(f"different resolutions ({a.shape[1]}x{a.shape[0]} vs {b.shape[1]}x{b.shape[0]})")

    return {
        "score": round(float(score), 4),
        "components": components,
        "same_scale": same_scale,
        "same_resolution": same_resolution,
        "warnings": warnings,
    }


def rank_candidates(
    reference: tuple[str, np.ndarray, TerrainScale],
    candidates: list[tuple[str, np.ndarray, TerrainScale]],
) -> list[dict[str, Any]]:
    """Rank candidate heightmaps by morphological similarity to ``reference`` (best first).

    Args:
        reference: ``(label, height_array, scale)`` for the reference terrain.
        candidates: Non-empty list of ``(label, height_array, scale)`` candidates.

    Returns:
        Ranked list of dicts containing ``rank``, ``index``, ``label``, ``score``, ``components``,
        ``same_scale``, ``same_resolution``, and ``warnings``.
    """
    if not candidates:
        raise GaeaError(
            "no_candidates",
            "rank_candidates requires at least one candidate terrain",
            "pass at least one candidate in others",
        )
    ref_fp = compute_fingerprint(reference[1], reference[2])
    scored: list[dict[str, Any]] = []
    for idx, (label, height, scale) in enumerate(candidates):
        cand_fp = compute_fingerprint(height, scale)
        cmp = compare_fingerprints(ref_fp, cand_fp)
        scored.append({"index": idx, "label": label, **cmp})
    scored.sort(key=lambda item: (-float(item["score"]), int(item["index"])))
    for rank, item in enumerate(scored, start=1):
        item["rank"] = rank
    return scored
