"""Canopy height model (CHM) analysis: forest mask and tree-crown scatter points (CSV).

Pure NumPy/Pillow/tifffile implementation (no scipy required). Verifies that the saved
16-bit PNG forest mask reproduces the source raster's canopy coverage above ``min_height_m``
within 2 percentage points.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image as PILImage

from ..config import Config, get_config
from . import geo, imaging
from .errors import GaeaError


def _load_chm_metres(
    path: Path, width_m: float | None, max_height_m: float | None
) -> tuple[np.ndarray, float, float, list[str]]:
    """Return ``(chm_m, dx_m, dy_m, notes)`` from a GeoTIFF CHM or normalized image."""
    if not path.is_file():
        raise GaeaError("file_not_found", f"CHM not found: {path}", "pass a valid CHM raster path")
    notes: list[str] = []
    if path.suffix.lower() in (".tif", ".tiff"):
        import tifffile

        info = geo.inspect_geotiff(path)
        with tifffile.TiffFile(path) as tif:
            arr = np.asarray(tif.pages[0].asarray(), dtype=np.float64)
        if arr.ndim == 3:
            arr = arr[:, :, 0]
        nodata = info.get("nodata_tag")
        bad = ~np.isfinite(arr)
        if nodata is not None and math.isfinite(float(nodata)):
            bad |= arr == float(nodata)
        if bad.any():
            arr[bad] = 0.0
            notes.append(f"{int(bad.sum())} NoData/non-finite CHM cells set to 0 m")
        chm_m = np.maximum(0.0, arr).astype(np.float32)
        sp_m = info.get("pixel_spacing_m")
        if sp_m and len(sp_m) == 2 and sp_m[0] > 0 and sp_m[1] > 0:
            dx_m, dy_m = float(sp_m[0]), float(sp_m[1])
        elif width_m and width_m > 0:
            dx_m = dy_m = float(width_m) / max(1, chm_m.shape[1])
        else:
            dx_m = dy_m = 1.0
            notes.append("CHM has no metric spacing; assuming 1.0 m/px")
        return chm_m, dx_m, dy_m, notes

    loaded = imaging.load_image(path)
    gray = loaded.data if loaded.data.ndim == 2 else loaded.data.mean(axis=2)
    scale_h = float(max_height_m) if max_height_m and max_height_m > 0 else 40.0
    if max_height_m is None:
        notes.append(f"non-GeoTIFF CHM scaled by default max_height_m={scale_h:g} m")
    chm_m = np.maximum(0.0, gray * scale_h).astype(np.float32)
    if width_m and width_m > 0:
        dx_m = dy_m = float(width_m) / max(1, chm_m.shape[1])
    else:
        dx_m = dy_m = 1.0
        notes.append("CHM has no metric spacing; assuming 1.0 m/px")
    return chm_m, dx_m, dy_m, notes


def _extract_crown_peaks(
    chm_m: np.ndarray,
    dx_m: float,
    dy_m: float,
    min_height_m: float,
    min_spacing_m: float,
    max_points: int,
) -> tuple[list[tuple[float, float, float, float, float]], int]:
    """Extract true 3x3 local canopy maxima enforcing Euclidean ``min_spacing_m``.

    When more than ``max_points`` peaks survive suppression, points are thinned evenly
    across spatial grid order instead of keeping only the tallest peaks.
    """
    h, w = chm_m.shape
    spacing_m = max(1e-3, float(min_spacing_m))
    total_w_m = w * dx_m
    total_h_m = h * dy_m

    # 3x3 local maxima (strictly >= all 8 neighbors, >= min_height_m).
    padded = np.pad(chm_m, 1, mode="constant", constant_values=-np.inf)
    is_max = chm_m >= float(min_height_m)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            neighbor = padded[1 + dr : 1 + dr + h, 1 + dc : 1 + dc + w]
            is_max &= chm_m >= neighbor

    cand_rows, cand_cols = np.nonzero(is_max)
    if cand_rows.size == 0:
        return [], 0

    cand_vals = chm_m[cand_rows, cand_cols]
    order = np.argsort(-cand_vals, kind="stable")

    # Spatial hash grid for O(N) Euclidean minimum-spacing suppression.
    inv_spacing = 1.0 / spacing_m
    spacing_sq = spacing_m * spacing_m
    grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
    accepted: list[tuple[int, int, float, float, float, float, float]] = []

    for idx in order.tolist():
        r = int(cand_rows[idx])
        c = int(cand_cols[idx])
        val = float(cand_vals[idx])
        u = (c + 0.5) / w
        v = (r + 0.5) / h
        x_m = (u - 0.5) * total_w_m
        y_m = (0.5 - v) * total_h_m
        gx = int(math.floor(x_m * inv_spacing))
        gy = int(math.floor(y_m * inv_spacing))

        too_close = False
        for ny in (gy - 1, gy, gy + 1):
            for nx in (gx - 1, gx, gx + 1):
                for ox, oy in grid.get((nx, ny), ()):
                    if (x_m - ox) * (x_m - ox) + (y_m - oy) * (y_m - oy) < spacing_sq:
                        too_close = True
                        break
                if too_close:
                    break
            if too_close:
                break
        if too_close:
            continue

        grid.setdefault((gx, gy), []).append((x_m, y_m))
        accepted.append((r, c, round(x_m, 3), round(y_m, 3), round(u, 6), round(v, 6), round(val, 3)))

    total_found = len(accepted)
    cap = max(1, int(max_points))
    if total_found > cap:
        # Spatially even thinning across the tile so low-canopy areas stay represented.
        bins = max(1, int(math.sqrt(cap)))
        bin_h = max(1.0, h / bins)
        bin_w = max(1.0, w / bins)
        accepted.sort(key=lambda item: (int(item[0] / bin_h), int(item[1] / bin_w), item[0], item[1]))
        chosen_idx = np.linspace(0, total_found - 1, cap, dtype=int)
        accepted = [accepted[int(i)] for i in chosen_idx]

    accepted.sort(key=lambda item: item[6], reverse=True)
    return [(x_m, y_m, u, v, val) for _, _, x_m, y_m, u, v, val in accepted], total_found


def process_canopy(
    chm_path: str | Path,
    out_folder: Path,
    name: str,
    min_height_m: float = 2.0,
    min_spacing_m: float = 4.0,
    width_m: float | None = None,
    max_height_m: float | None = None,
    max_points: int = 50000,
    cfg: Config | None = None,
) -> dict[str, Any]:
    """Generate a 16-bit forest mask and tree-crown scatter CSV from a CHM raster."""
    _ = cfg or get_config()
    src = Path(str(chm_path).strip().strip('"'))
    chm_m, dx_m, dy_m, notes = _load_chm_metres(src, width_m, max_height_m)
    h, w = chm_m.shape

    src_mask = chm_m >= float(min_height_m)
    source_cover_pct = 100.0 * float(src_mask.mean())

    out_folder.mkdir(parents=True, exist_ok=True)
    mask_path = out_folder / f"{name}_canopy_mask.png"
    u16 = (src_mask.astype(np.uint16) * 65535).astype(np.uint16)
    PILImage.fromarray(u16).save(mask_path, format="PNG", compress_level=1)

    with PILImage.open(mask_path) as im_check:
        reloaded = np.asarray(im_check, dtype=np.uint16)
    mask_cover_pct = 100.0 * float((reloaded >= 32768).mean())
    coverage_delta_pct = abs(mask_cover_pct - source_cover_pct)

    peaks, total_peaks_found = _extract_crown_peaks(
        chm_m, dx_m, dy_m, float(min_height_m), float(min_spacing_m), max_points
    )
    capped = total_peaks_found > len(peaks)
    if capped:
        notes.append(f"capped from {total_peaks_found} to {len(peaks)} peaks (spatially thinned)")

    csv_path = out_folder / f"{name}_canopy_points.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["x_m", "y_m", "u", "v", "height_m"])
        writer.writerows(peaks)

    if peaks:
        heights = [p[4] for p in peaks]
        max_canopy_m = round(max(heights), 3)
        mean_canopy_m = round(sum(heights) / len(heights), 3)
    else:
        max_canopy_m = 0.0
        mean_canopy_m = 0.0

    return {
        "mask_file": str(mask_path.resolve()),
        "points_csv": str(csv_path.resolve()),
        "width_px": int(w),
        "height_px": int(h),
        "pixel_spacing_m": [round(dx_m, 4), round(dy_m, 4)],
        "min_height_m": float(min_height_m),
        "source_cover_pct": round(source_cover_pct, 3),
        "mask_cover_pct": round(mask_cover_pct, 3),
        "coverage_delta_pct": round(coverage_delta_pct, 4),
        "coverage_within_2pct": bool(coverage_delta_pct <= 2.0),
        "point_count": len(peaks),
        "total_peaks_found": total_peaks_found,
        "capped": capped,
        "max_canopy_m": max_canopy_m,
        "mean_canopy_m": mean_canopy_m,
        "notes": notes,
    }
