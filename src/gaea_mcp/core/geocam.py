"""GPS (WGS84 lat/lon) + compass bearing to terrain/Houdini/Blender camera placement.

Pure-Python forward projections (sub-metre accuracy, zero extra dependencies) for:
- ``EPSG:2154`` (RGF93 / Lambert-93, IGN France)
- ``EPSG:32601..32660`` (WGS84 UTM North) & ``EPSG:32701..32760`` (WGS84 UTM South)
- ``EPSG:25828..25838`` (ETRS89 UTM North)
- ``EPSG:3857`` (Web Mercator)
"""

from __future__ import annotations

import math
from typing import Any

from .errors import GaeaError

# GRS80 / WGS84 ellipsoid parameters (identical to < 0.1 mm for these projections)
_A = 6378137.0
_F = 1.0 / 298.257222101
_E2 = 2.0 * _F - _F * _F
_E = math.sqrt(_E2)


def _lambert93(lat_deg: float, lon_deg: float) -> tuple[float, float]:
    """WGS84/RGF93 (lat, lon) degrees -> EPSG:2154 Lambert-93 (easting, northing) metres."""
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)
    phi0 = math.radians(46.5)
    lam0 = math.radians(3.0)
    phi1 = math.radians(44.0)
    phi2 = math.radians(49.0)
    x0, y0 = 700000.0, 6600000.0

    def _m(p: float) -> float:
        return math.cos(p) / math.sqrt(1.0 - _E2 * math.sin(p) ** 2)

    def _t(p: float) -> float:
        es = _E * math.sin(p)
        return math.tan(math.pi / 4.0 - p / 2.0) / (((1.0 - es) / (1.0 + es)) ** (_E / 2.0))

    m1, m2 = _m(phi1), _m(phi2)
    t0, t1, t2, t = _t(phi0), _t(phi1), _t(phi2), _t(phi)
    n = (math.log(m1) - math.log(m2)) / (math.log(t1) - math.log(t2))
    c_val = m1 / (n * (t1**n))
    rho = _A * c_val * (t**n)
    rho0 = _A * c_val * (t0**n)
    theta = n * (lam - lam0)
    easting = x0 + rho * math.sin(theta)
    northing = y0 + rho0 - rho * math.cos(theta)
    return easting, northing


def _utm(lat_deg: float, lon_deg: float, zone: int, south: bool) -> tuple[float, float]:
    """WGS84 (lat, lon) degrees -> UTM (easting, northing) metres (Snyder series)."""
    k0 = 0.9996
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)
    lam0 = math.radians((zone - 1) * 6 - 180 + 3)

    ep2 = _E2 / (1.0 - _E2)
    sin_p, cos_p, tan_p = math.sin(phi), math.cos(phi), math.tan(phi)
    n_rad = _A / math.sqrt(1.0 - _E2 * sin_p * sin_p)
    t_val = tan_p * tan_p
    c_val = ep2 * cos_p * cos_p
    a_val = (lam - lam0) * cos_p

    e4 = _E2 * _E2
    e6 = e4 * _E2
    m = _A * (
        (1.0 - _E2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0) * phi
        - (3.0 * _E2 / 8.0 + 3.0 * e4 / 32.0 + 45.0 * e6 / 1024.0) * math.sin(2.0 * phi)
        + (15.0 * e4 / 256.0 + 45.0 * e6 / 1024.0) * math.sin(4.0 * phi)
        - (35.0 * e6 / 3072.0) * math.sin(6.0 * phi)
    )
    easting = 500000.0 + k0 * n_rad * (
        a_val
        + (1.0 - t_val + c_val) * (a_val**3) / 6.0
        + (5.0 - 18.0 * t_val + t_val * t_val + 72.0 * c_val - 58.0 * ep2) * (a_val**5) / 120.0
    )
    northing = k0 * (
        m
        + n_rad
        * tan_p
        * (
            (a_val**2) / 2.0
            + (5.0 - t_val + 9.0 * c_val + 4.0 * c_val * c_val) * (a_val**4) / 24.0
            + (61.0 - 58.0 * t_val + t_val * t_val + 600.0 * c_val - 330.0 * ep2) * (a_val**6) / 720.0
        )
    )
    if south:
        northing += 10000000.0
    return easting, northing


def _web_mercator(lat_deg: float, lon_deg: float) -> tuple[float, float]:
    r_earth = 6378137.0
    lat_c = max(-85.05112878, min(85.05112878, lat_deg))
    x = r_earth * math.radians(lon_deg)
    y = r_earth * math.log(math.tan(math.pi / 4.0 + math.radians(lat_c) / 2.0))
    return x, y


def project_wgs84(lat: float, lon: float, epsg: int) -> tuple[float, float]:
    """Project WGS84 ``(lat, lon)`` degrees into ``(easting, northing)`` metres for ``epsg``."""
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise GaeaError("bad_gps", f"Invalid lat/lon ({lat}, {lon})", "use lat in -90..90, lon in -180..180")
    if epsg == 2154:
        return _lambert93(lat, lon)
    if 32601 <= epsg <= 32660:
        return _utm(lat, lon, epsg - 32600, south=False)
    if 32701 <= epsg <= 32760:
        return _utm(lat, lon, epsg - 32700, south=True)
    if 25828 <= epsg <= 25838:
        return _utm(lat, lon, epsg - 25800, south=False)
    if epsg == 3857:
        return _web_mercator(lat, lon)
    raise GaeaError(
        "unsupported_epsg",
        f"EPSG:{epsg} is not supported for pure-Python GPS camera projection",
        "supported: 2154 (Lambert-93), 32601..32660 / 32701..32760 (UTM), 25828..25838 (ETRS89 UTM), 3857",
    )


def gps_to_scene_camera(
    lat: float,
    lon: float,
    azimuth_deg: float,
    origin_meta: dict[str, Any],
    eye_height_m: float = 2.0,
    target_distance_m: float | None = None,
) -> dict[str, Any]:
    """Convert GPS ``(lat, lon)`` and compass bearing into preview, Houdini, and Blender camera coords."""
    if not (0.0 <= azimuth_deg <= 360.0):
        raise GaeaError("bad_azimuth", f"Invalid azimuth {azimuth_deg}", "use 0..360 (0=N, 90=E)")
    for req in ("epsg", "center_easting", "center_northing", "width_m"):
        if req not in origin_meta or origin_meta[req] is None:
            raise GaeaError(
                "no_georef",
                f"Missing georeference metadata key {req!r}",
                "use a projected GeoTIFF DEM import with CRS metadata",
            )
    epsg = int(origin_meta["epsg"])
    cx = float(origin_meta["center_easting"])
    cy = float(origin_meta["center_northing"])
    width_m = float(origin_meta["width_m"])
    height_m = float(origin_meta.get("height_m") or width_m)
    if width_m <= 0.0 or height_m <= 0.0:
        raise GaeaError("bad_scale", f"width_m/height_m must be > 0, got {width_m}x{height_m}")

    easting, northing = project_wgs84(float(lat), float(lon), epsg)
    dx_m = easting - cx  # east positive
    dy_m = northing - cy  # north positive

    eye_u = 0.5 + dx_m / width_m
    eye_v = 0.5 - dy_m / height_m  # north = row 0 = v 0
    inside_tile = bool(0.0 <= eye_u <= 1.0 and 0.0 <= eye_v <= 1.0)

    dist_m = float(target_distance_m) if target_distance_m and target_distance_m > 0 else width_m * 0.25
    az_rad = math.radians(float(azimuth_deg))
    tgt_u = eye_u + math.sin(az_rad) * dist_m / width_m
    tgt_v = eye_v - math.cos(az_rad) * dist_m / height_m

    return {
        "epsg": epsg,
        "easting": round(easting, 3),
        "northing": round(northing, 3),
        "scene_x_m": round(dx_m, 3),
        "scene_y_m": round(dy_m, 3),
        "eye": [round(eye_u, 6), round(eye_v, 6)],
        "target": [round(tgt_u, 6), round(tgt_v, 6)],
        "inside_tile": inside_tile,
        "azimuth_deg": float(azimuth_deg),
        "eye_height_m": float(eye_height_m),
        "houdini": {
            "tx": round(dx_m, 3),
            "tz": round(-dy_m, 3),  # north = -Z in Houdini Y-up
            "ry_deg": round(-float(azimuth_deg), 2),
        },
        "blender": {
            "x_m": round(dx_m, 3),
            "y_m": round(dy_m, 3),  # north = +Y in Blender Z-up
            "rot_z_deg": round(-float(azimuth_deg), 2),
        },
    }
