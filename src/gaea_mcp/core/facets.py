"""DEM triangulation-facet detector: flag flat sloped TIN facets for localized smoothing.

Pure NumPy/Pillow/tifffile implementation (no scipy required). Identifies connected regions
whose slope exceeds ``min_slope_deg`` while second-derivative curvature remains below
``max_curvature`` (characteristic of triangulated NoData/interpolated patches in real DEMs).
"""

from __future__ import annotations

import math
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image as PILImage

from ..config import Config, get_config
from . import geo, images, imaging, scale
from .errors import GaeaError


def _load_dem_metres(
    path: Path, width_m: float | None, relief_m: float | None
) -> tuple[np.ndarray, float, list[str]]:
    if not path.is_file():
        raise GaeaError("file_not_found", f"DEM not found: {path}", "pass a valid DEM path")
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
            fill = float(arr[~bad].min()) if (~bad).any() else 0.0
            arr[bad] = fill
            notes.append(f"{int(bad.sum())} NoData cells filled with {fill:g} m")
        sp_m = info.get("pixel_spacing_m")
        if sp_m and len(sp_m) == 2 and sp_m[0] > 0 and sp_m[1] > 0:
            cell_m = 0.5 * (float(sp_m[0]) + float(sp_m[1]))
        elif width_m and width_m > 0:
            cell_m = float(width_m) / max(1, arr.shape[1])
        else:
            cell_m = 1.0
            notes.append("DEM has no metric spacing; assuming 1.0 m/px")
        return arr, cell_m, notes

    loaded = imaging.load_image(path)
    gray = loaded.data if loaded.data.ndim == 2 else loaded.data.mean(axis=2)
    sc = scale.for_output(path, width_m, relief_m)
    cell_m = float(sc.width_m) / max(1, gray.shape[1])
    return gray.astype(np.float64) * float(sc.relief_m), cell_m, notes


def _filter_connected_components(mask: np.ndarray, min_area_px: int) -> tuple[np.ndarray, int]:
    """Keep 4-connected regions with at least ``min_area_px`` pixels (pure Python BFS)."""
    h, w = mask.shape
    visited = np.zeros((h, w), dtype=bool)
    out = np.zeros((h, w), dtype=np.float32)
    regions = 0
    rows, cols = np.nonzero(mask)
    for sr_i, sc_i in zip(rows.tolist(), cols.tolist(), strict=True):
        if visited[sr_i, sc_i]:
            continue
        q: deque[tuple[int, int]] = deque([(sr_i, sc_i)])
        visited[sr_i, sc_i] = True
        comp: list[tuple[int, int]] = []
        while q:
            r, c = q.popleft()
            comp.append((r, c))
            if r > 0 and mask[r - 1, c] and not visited[r - 1, c]:
                visited[r - 1, c] = True
                q.append((r - 1, c))
            if r + 1 < h and mask[r + 1, c] and not visited[r + 1, c]:
                visited[r + 1, c] = True
                q.append((r + 1, c))
            if c > 0 and mask[r, c - 1] and not visited[r, c - 1]:
                visited[r, c - 1] = True
                q.append((r, c - 1))
            if c + 1 < w and mask[r, c + 1] and not visited[r, c + 1]:
                visited[r, c + 1] = True
                q.append((r, c + 1))
        if len(comp) >= min_area_px:
            regions += 1
            for r, c in comp:
                out[r, c] = 1.0
    return out, regions


def detect_dem_facets(
    dem_path: str | Path,
    out_folder: Path,
    name: str,
    min_area_px: int = 12,
    max_curvature: float | None = None,
    min_slope_deg: float = 3.0,
    feather_px: float = 2.0,
    width_m: float | None = None,
    relief_m: float | None = None,
    cfg: Config | None = None,
) -> dict[str, Any]:
    """Detect planar sloped TIN facets in a DEM and write a localized 16-bit smoothing mask."""
    _ = cfg or get_config()
    src = Path(str(dem_path).strip().strip('"'))
    hm, cell_m, notes = _load_dem_metres(src, width_m, relief_m)
    h, w = hm.shape

    dy, dx = np.gradient(hm, cell_m)
    slope_deg = np.degrees(np.arctan(np.hypot(dx, dy)))
    # np.gradient returns row axis (y) first, column axis (x) second.
    dxy, dxx = np.gradient(dx, cell_m)
    dyy, _dyx = np.gradient(dy, cell_m)
    curvature = np.sqrt(dxx * dxx + dyy * dyy + 2.0 * dxy * dxy)

    if max_curvature is None:
        max_abs_z = max(1.0, float(np.max(np.abs(hm))))
        eps_z = float(np.spacing(np.float32(max_abs_z)))
        eff_max_curv = max(1e-4, 4.0 * eps_z / max(cell_m * cell_m, 1e-4))
    else:
        eff_max_curv = float(max_curvature)

    raw_mask = (slope_deg >= float(min_slope_deg)) & (curvature <= eff_max_curv)
    filtered, region_count = _filter_connected_components(raw_mask, max(1, int(min_area_px)))
    facet_pixels = int(np.count_nonzero(filtered > 0.5))
    facet_cover_pct = 100.0 * float(facet_pixels) / max(1, h * w)
    mean_facet_slope_deg = float(slope_deg[filtered > 0.5].mean()) if facet_pixels > 0 else 0.0

    final_mask = images.box_blur(filtered, float(feather_px)) if feather_px > 0 and facet_pixels else filtered
    final_mask = np.clip(final_mask, 0.0, 1.0)

    out_folder.mkdir(parents=True, exist_ok=True)
    mask_path = out_folder / f"{name}_facet_mask.png"
    u16 = np.clip(np.round(final_mask * 65535.0), 0, 65535).astype(np.uint16)
    PILImage.fromarray(u16).save(mask_path, format="PNG", compress_level=1)

    return {
        "mask_file": str(mask_path.resolve()),
        "width_px": int(w),
        "height_px": int(h),
        "cell_m": round(cell_m, 4),
        "max_curvature": round(eff_max_curv, 6),
        "facet_regions": region_count,
        "facet_pixels": facet_pixels,
        "facet_cover_pct": round(facet_cover_pct, 3),
        "mean_facet_slope_deg": round(mean_facet_slope_deg, 2),
        "recommended_blur_px": round(max(1.0, min(8.0, math.sqrt(max(1.0, facet_pixels)) * 0.08)), 2),
        "notes": notes,
    }
