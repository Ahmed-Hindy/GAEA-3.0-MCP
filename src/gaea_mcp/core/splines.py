"""Procedural spline and path authoring for Gaea 3 ``Vector``, ``SRivers``, and ``Road`` nodes.

Exact .NET 10 schemas reflected from ``Gaea.Nodes.dll`` (3.0.0.3000):

- ``Vector.Spline`` (``QuadSpinner.Gaea.Nodes.Core.ShapeCore.Spline2D``):
  ``{"Points": {"$values": [SplinePoint, ...]}, "Closed": bool, "Interpolation": str}``
  where each ``SplinePoint`` has ``Position``, ``InHandle``, ``OutHandle`` (``{X, Y}``) and
  ``TangentMode`` (``"Smooth" | "Aligned" | "Mirrored" | "Free"``).
- ``SRivers.RiverNodes`` and ``Road.RoadNodes`` (``List<System.Numerics.Vector2>``):
  ``{"$values": [{"X": float, "Y": float}, ...]}``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .catalog import norm
from .errors import GaeaError
from .serializer import f32

SPLINE_INTERPOLATIONS = ("Linear", "CatmullRom", "Constrained", "Bezier")
SPLINE_TANGENT_MODES = ("Smooth", "Aligned", "Mirrored", "Free")
PATH_PARAM_FOR_NODE = {"SRivers": "RiverNodes", "Road": "RoadNodes"}


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _match_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if not isinstance(value, str):
        raise GaeaError("bad_value", f"{label} needs one of {'|'.join(allowed)}, got {value!r}")
    found = next((item for item in allowed if norm(item) == norm(value)), None)
    if found is None:
        raise GaeaError("bad_value", f"{label}: unknown value {value!r}", f"use {'|'.join(allowed)}")
    return found


def _coerce_xy(raw: Any, label: str) -> tuple[float, float]:
    if isinstance(raw, Mapping):
        low = {norm(str(k)): v for k, v in raw.items()}
        unknown = [k for k in low if k not in {"x", "y"}]
        if unknown:
            raise GaeaError(
                "unknown_param",
                f"{label} has unknown key(s): {', '.join(sorted(unknown))}",
                "allowed keys: x, y",
            )
        if "x" not in low or "y" not in low:
            raise GaeaError("bad_value", f"{label} needs x and y, got {raw!r}", "pass [x, y]")
        x, y = low["x"], low["y"]
    elif isinstance(raw, Sequence) and not isinstance(raw, str | bytes) and len(raw) == 2:
        x, y = raw[0], raw[1]
    else:
        raise GaeaError("bad_value", f"{label} needs [x, y] or {{X, Y}}, got {raw!r}", "pass [x, y]")
    if not (_is_finite_number(x) and _is_finite_number(y)):
        raise GaeaError("bad_value", f"{label} coordinates must be finite numbers, got {raw!r}")
    return f32(float(x)), f32(float(y))


def _unwrap_list(raw: Any, label: str) -> list[Any]:
    if isinstance(raw, Mapping) and "$values" in raw:
        inner = raw["$values"]
        if isinstance(inner, list):
            return inner
    if isinstance(raw, Sequence) and not isinstance(raw, str | bytes):
        return list(raw)
    raise GaeaError("bad_value", f"{label} needs a list of points, got {raw!r}", "pass [[x, y], ...]")


def _check_bounds_warning(points: list[tuple[float, float]], owner: str) -> list[str]:
    out_of_range = any(not (-0.25 <= x <= 1.25 and -0.25 <= y <= 1.25) for x, y in points)
    if out_of_range:
        return [f"{owner}: some points lie outside normalized range [-0.25, 1.25]"]
    return []


def coerce_vector2_list(value: Any, owner: str) -> tuple[dict[str, Any], list[str]]:
    """Coerce user points into Gaea 3 ``List<Vector2>`` (``{"$values": [{"X": ..., "Y": ...}]}``).

    Args:
        value: List of ``[x, y]`` pairs, ``{"X", "Y"}`` dicts, or round-tripped ``{"$values": [...]}``.
        owner: Node/parameter label for errors and warnings.

    Returns:
        Tuple of ``(stored_dict, warnings)``.
    """
    items = _unwrap_list(value, owner)
    if len(items) < 2:
        raise GaeaError(
            "bad_value",
            f"{owner} requires at least 2 points (got {len(items)})",
            "pass [[x0, y0], [x1, y1], ...]",
        )
    coords = [_coerce_xy(item, f"{owner}[{idx}]") for idx, item in enumerate(items)]
    warnings = _check_bounds_warning(coords, owner)
    return {"$values": [{"X": x, "Y": y} for x, y in coords]}, warnings


def _compute_bezier_handles(
    coords: list[tuple[float, float]], closed: bool
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    n = len(coords)
    handles: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for i in range(n):
        if closed:
            x_prev, y_prev = coords[(i - 1) % n]
            x_next, y_next = coords[(i + 1) % n]
        else:
            x_prev, y_prev = coords[max(0, i - 1)]
            x_next, y_next = coords[min(n - 1, i + 1)]
        dx = (x_next - x_prev) / 6.0
        dy = (y_next - y_prev) / 6.0
        # Gaea stores Bezier handles as relative offsets from Position, not absolute coords.
        in_h = (f32(-dx), f32(-dy))
        out_h = (f32(dx), f32(dy))
        handles.append((in_h, out_h))
    return handles


def coerce_spline2d(value: Any, owner: str = "Vector.Spline") -> tuple[dict[str, Any], list[str]]:
    """Coerce user spline input into Gaea 3 ``Spline2D`` JSON.

    Args:
        value: Either a bare list of ``[x, y]`` points, or a dict with ``points`` (required),
            optional ``closed`` (bool, default ``False``), and optional ``interpolation``
            (``Linear | CatmullRom | Constrained | Bezier``, default ``CatmullRom``).
        owner: Node/parameter label for errors and warnings.

    Returns:
        Tuple of ``(stored_spline_dict, warnings)``.
    """
    closed = False
    interp = "CatmullRom"
    raw_points: Any
    if isinstance(value, Mapping) and "x" not in {norm(str(k)) for k in value}:
        by_norm = {norm(str(k)): v for k, v in value.items()}
        unknown = [k for k in by_norm if k not in {"points", "closed", "interpolation"}]
        if unknown:
            raise GaeaError(
                "unknown_param",
                f"{owner} has unknown key(s): {', '.join(sorted(unknown))}",
                "allowed keys: points, closed, interpolation",
            )
        if "points" not in by_norm:
            raise GaeaError(
                "bad_value",
                f"{owner} needs a 'points' list",
                'pass {"points": [[0.1, 0.2], [0.9, 0.8]], "closed": false, "interpolation": "CatmullRom"}',
            )
        raw_points = by_norm["points"]
        if "closed" in by_norm:
            if not isinstance(by_norm["closed"], bool):
                raise GaeaError("bad_value", f"{owner}.Closed must be true or false")
            closed = by_norm["closed"]
        if "interpolation" in by_norm:
            interp = _match_enum(by_norm["interpolation"], SPLINE_INTERPOLATIONS, f"{owner}.Interpolation")
    else:
        raw_points = value

    items = _unwrap_list(raw_points, f"{owner}.Points")
    if len(items) < 2:
        raise GaeaError(
            "bad_value",
            f"{owner}.Points requires at least 2 points (got {len(items)})",
            "pass at least 2 control points",
        )

    parsed_points: list[tuple[tuple[float, float], Any, Any, str]] = []
    for idx, item in enumerate(items):
        plabel = f"{owner}.Points[{idx}]"
        if isinstance(item, Mapping):
            by_norm = {norm(str(k)): v for k, v in item.items()}
            if "position" in by_norm:
                unknown = [
                    k for k in by_norm if k not in {"position", "inhandle", "outhandle", "tangentmode"}
                ]
                if unknown:
                    raise GaeaError(
                        "unknown_param",
                        f"{plabel} has unknown key(s): {', '.join(sorted(unknown))}",
                        "allowed keys: position, in_handle, out_handle, tangent_mode",
                    )
                pos = _coerce_xy(by_norm["position"], f"{plabel}.Position")
                in_h = (
                    _coerce_xy(by_norm["inhandle"], f"{plabel}.InHandle") if "inhandle" in by_norm else None
                )
                out_h = (
                    _coerce_xy(by_norm["outhandle"], f"{plabel}.OutHandle")
                    if "outhandle" in by_norm
                    else None
                )
                tmode = (
                    _match_enum(by_norm["tangentmode"], SPLINE_TANGENT_MODES, f"{plabel}.TangentMode")
                    if "tangentmode" in by_norm
                    else "Smooth"
                )
                parsed_points.append((pos, in_h, out_h, tmode))
                continue
        pos = _coerce_xy(item, plabel)
        parsed_points.append((pos, None, None, "Smooth"))

    coords = [p[0] for p in parsed_points]
    warnings = _check_bounds_warning(coords, owner)
    if closed and len(coords) < 3:
        warnings.append(f"{owner}: closed spline has fewer than 3 points")

    auto_handles = _compute_bezier_handles(coords, closed) if interp == "Bezier" else None
    stored_points: list[dict[str, Any]] = []
    for idx, (pos, in_h, out_h, tmode) in enumerate(parsed_points):
        if auto_handles is not None:
            def_in, def_out = auto_handles[idx]
        else:
            def_in, def_out = (0.0, 0.0), (0.0, 0.0)
        ix, iy = in_h if in_h is not None else def_in
        ox, oy = out_h if out_h is not None else def_out
        stored_points.append(
            {
                "Position": {"X": pos[0], "Y": pos[1]},
                "InHandle": {"X": ix, "Y": iy},
                "OutHandle": {"X": ox, "Y": oy},
                "TangentMode": tmode,
            }
        )

    return (
        {
            "Points": {"$values": stored_points},
            "Closed": closed,
            "Interpolation": interp,
        },
        warnings,
    )


def plain_vector2_list(stored: Any) -> list[list[float]]:
    """Convert stored ``List<Vector2>`` back to plain ``[[x, y], ...]``."""
    raw = stored.get("$values", []) if isinstance(stored, Mapping) else (stored or [])
    out: list[list[float]] = []
    for item in raw:
        if isinstance(item, Mapping) and "X" in item and "Y" in item:
            out.append([float(item["X"]), float(item["Y"])])
        elif isinstance(item, Sequence) and not isinstance(item, str | bytes) and len(item) == 2:
            out.append([float(item[0]), float(item[1])])
    return out


def plain_spline2d(stored: Any) -> dict[str, Any]:
    """Convert stored ``Spline2D`` JSON back to a clean ``to_spec`` dictionary."""
    if not isinstance(stored, Mapping):
        return {"points": [], "closed": False, "interpolation": "CatmullRom"}
    raw_pts = stored.get("Points", {})
    items = raw_pts.get("$values", []) if isinstance(raw_pts, Mapping) else (raw_pts or [])
    points: list[Any] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        pos = item.get("Position") or {}
        px, py = float(pos.get("X", 0.0)), float(pos.get("Y", 0.0))
        in_h = item.get("InHandle") or {}
        out_h = item.get("OutHandle") or {}
        ix, iy = float(in_h.get("X", 0.0)), float(in_h.get("Y", 0.0))
        ox, oy = float(out_h.get("X", 0.0)), float(out_h.get("Y", 0.0))
        tmode = str(item.get("TangentMode", "Smooth"))
        if (ix, iy) == (0.0, 0.0) and (ox, oy) == (0.0, 0.0) and tmode == "Smooth":
            points.append([px, py])
        else:
            points.append(
                {
                    "position": [px, py],
                    "in_handle": [ix, iy],
                    "out_handle": [ox, oy],
                    "tangent_mode": tmode,
                }
            )
    return {
        "points": points,
        "closed": bool(stored.get("Closed", False)),
        "interpolation": str(stored.get("Interpolation", "CatmullRom")),
    }
