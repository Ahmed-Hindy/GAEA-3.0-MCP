"""Gaea 3 ``Construction`` (Constructor) multi-landform placement authoring.

Exact .NET 10 schemas reflected from ``Gaea.Nodes.dll`` (3.0.0.3000) and
``Resources/Documentation/Construction.md``.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from .catalog import norm
from .errors import GaeaError
from .serializer import f32

CONSTRUCTION_PORT = re.compile(r"^terrain(\d+)$", re.IGNORECASE)
MAX_CONSTRUCTION_INPUTS = 16

BLEND_MODES = ("Max", "Min", "Add", "Subtract", "Replace", "Smooth", "Glue", "Glue2", "SuperGlue")
BLEND_MASKS = ("None", "Square", "Round", "Soft")
OPERATIONS = ("Union", "Excavate")
PIVOTS = (
    "TopLeft",
    "Top",
    "TopRight",
    "Left",
    "Center",
    "Right",
    "BottomLeft",
    "Bottom",
    "BottomRight",
    "Custom",
)
GROUNDING_MODES = ("None", "Pivot", "Average", "Adaptive")

def _signed_i32(value: int) -> int:
    """Convert an unsigned 0xAARRGGBB color integer into signed 32-bit .NET ``Int32``."""
    v = int(value) & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


DEFAULT_COLORS = (
    _signed_i32(0xFFE64D4D),
    _signed_i32(0xFF42D4F4),
    _signed_i32(0xFFFFE018),
    _signed_i32(0xFF4363D8),
    _signed_i32(0xFFF58231),
    _signed_i32(0xFF911EB4),
    _signed_i32(0xFF46F0F0),
    _signed_i32(0xFFF032E6),
)

TRANSFORM_DEFAULTS: dict[str, Any] = {
    "X": 0.5,
    "Y": 0.5,
    "ScaleX": 1.0,
    "ScaleY": 1.0,
    "Rotation": 0.0,
    "HeightScale": 1.0,
    "HeightOffset": 0.0,
    "Shape": 0.0,
    "FlipX": False,
    "FlipY": False,
    "Pivot": "Center",
    "InvertHeight": False,
    "LockAspectRatio": False,
    "CustomPivotX": 0.5,
    "CustomPivotY": 0.5,
    "Grounding": "None",
    "GroundingStrength": 1.0,
}

COMPOSITION_DEFAULTS: dict[str, Any] = {
    "BlendMode": "Max",
    "Mask": "Square",
    "MaskBias": 0.25,
    "UseThreshold": False,
    "Threshold": 0.02,
    "ThresholdFeather": 0.1,
    "InvertMask": False,
    "Opacity": 1.0,
    "Smoothness": 0.05,
    "Operation": "Union",
    "Transition": 0.025,
    "DetailPreservation": 0.8,
    "Integration": 0.4,
}

_TRANSFORM_ENUMS = {"Pivot": PIVOTS, "Grounding": GROUNDING_MODES}
_COMPOSITION_ENUMS = {"BlendMode": BLEND_MODES, "Mask": BLEND_MASKS, "Operation": OPERATIONS}

_FLAT_TRANSFORM_ALIASES: dict[str, str] = {
    "x": "X",
    "y": "Y",
    "scalex": "ScaleX",
    "scaley": "ScaleY",
    "rotation": "Rotation",
    "height": "HeightScale",
    "heightscale": "HeightScale",
    "offset": "HeightOffset",
    "heightoffset": "HeightOffset",
    "shape": "Shape",
    "flipx": "FlipX",
    "flipy": "FlipY",
    "pivot": "Pivot",
    "invertheight": "InvertHeight",
    "lockaspect": "LockAspectRatio",
    "lockaspectratio": "LockAspectRatio",
    "pivotx": "CustomPivotX",
    "custompivotx": "CustomPivotX",
    "pivoty": "CustomPivotY",
    "custompivoty": "CustomPivotY",
    "grounding": "Grounding",
    "strength": "GroundingStrength",
    "groundingstrength": "GroundingStrength",
}

_FLAT_COMPOSITION_ALIASES: dict[str, str] = {
    "blend": "BlendMode",
    "blendmode": "BlendMode",
    "mask": "Mask",
    "feather": "MaskBias",
    "maskbias": "MaskBias",
    "usethreshold": "UseThreshold",
    "threshold": "Threshold",
    "thresholdfeather": "ThresholdFeather",
    "invertmask": "InvertMask",
    "opacity": "Opacity",
    "smoothness": "Smoothness",
    "operation": "Operation",
    "transition": "Transition",
    "detailpreservation": "DetailPreservation",
    "integration": "Integration",
}


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _coerce_typed(
    key: str,
    value: Any,
    default: Any,
    enums: dict[str, tuple[str, ...]],
    label: str,
) -> Any:
    if key in enums:
        allowed = enums[key]
        if not isinstance(value, str):
            raise GaeaError("bad_value", f"{label}.{key} needs one of {'|'.join(allowed)}, got {value!r}")
        found = next((item for item in allowed if norm(item) == norm(value)), None)
        if found is None:
            raise GaeaError("bad_value", f"{label}.{key}: {value!r}", f"use {'|'.join(allowed)}")
        return found
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise GaeaError("bad_value", f"{label}.{key} needs true or false, got {value!r}")
        return value
    if not _is_finite_number(value):
        raise GaeaError("bad_value", f"{label}.{key} needs a finite number, got {value!r}")
    return f32(float(value))


def grow_construction_ports(node: dict[str, Any], count: int, new_port_fn: Any) -> None:
    """Ensure ``Construction`` has input ports ``Terrain1..Terrain{count}`` and synced counts."""
    if not 1 <= count <= MAX_CONSTRUCTION_INPUTS:
        raise GaeaError(
            "too_many_layers",
            f"Construction supports 1..{MAX_CONSTRUCTION_INPUTS} terrain inputs (asked: {count})",
            "use fewer placements or chain another Construction node",
        )
    ports = node["Ports"]["$values"]
    have = {p["Name"] for p in ports}
    for idx in range(1, count + 1):
        pname = f"Terrain{idx}"
        if pname not in have:
            ports.append(new_port_fn(node, pname, "In", pname))
    node["PortCount"] = max(int(node.get("PortCount", 1)), count)
    node["ConstructionLayers"] = max(int(node.get("ConstructionLayers", 0)), count)


def coerce_placements(value: Any) -> tuple[dict[str, Any], int, list[str]]:
    """Coerce user placement entries into Gaea 3 ``Construction.Placements`` JSON.

    Args:
        value: List of placement dicts (flat ergonomic aliases or nested ``Transform`` /
            ``Composition`` dicts) or a round-tripped ``{"$values": [...]}`` wrapper.

    Returns:
        Tuple of ``(stored_dict, required_input_count, warnings)``.
    """
    if isinstance(value, Mapping) and "$values" in value and isinstance(value["$values"], list):
        items = value["$values"]
    elif isinstance(value, Sequence) and not isinstance(value, str | bytes):
        items = list(value)
    else:
        raise GaeaError(
            "bad_value",
            f"Construction.Placements needs a list of placement objects, got {value!r}",
            'pass [{"source": 0, "x": 0.5, "y": 0.5, "blend": "Glue2"}]',
        )

    placements: list[dict[str, Any]] = []
    warnings: list[str] = []
    required_inputs = 1

    known_hint = ", ".join(
        sorted(
            {
                "source",
                "visible",
                "id",
                "color",
                "scale",
                *_FLAT_TRANSFORM_ALIASES,
                *_FLAT_COMPOSITION_ALIASES,
            }
        )
    )

    for idx, raw in enumerate(items):
        plabel = f"Construction.Placements[{idx}]"
        if not isinstance(raw, Mapping):
            raise GaeaError("bad_value", f"{plabel} must be an object, got {raw!r}")

        transform = dict(TRANSFORM_DEFAULTS)
        composition = dict(COMPOSITION_DEFAULTS)
        source_index = idx
        is_visible = True
        color = int(DEFAULT_COLORS[idx % len(DEFAULT_COLORS)])
        pid = str(uuid.uuid4())

        for rkey, rval in raw.items():
            nk = norm(str(rkey))
            if nk in ("source", "sourceindex"):
                if isinstance(rval, bool) or not isinstance(rval, int) or rval < 0:
                    raise GaeaError("bad_value", f"{plabel}.SourceIndex must be a non-negative integer")
                if rval >= MAX_CONSTRUCTION_INPUTS:
                    raise GaeaError(
                        "too_many_layers",
                        f"{plabel}.SourceIndex {rval} exceeds max {MAX_CONSTRUCTION_INPUTS - 1}",
                    )
                source_index = rval
            elif nk in ("visible", "isvisible"):
                if not isinstance(rval, bool):
                    raise GaeaError("bad_value", f"{plabel}.IsVisible must be true or false")
                is_visible = rval
            elif nk == "id":
                if not isinstance(rval, str) or not rval.strip():
                    raise GaeaError("bad_value", f"{plabel}.Id must be a non-empty string")
                try:
                    pid = str(uuid.UUID(rval))
                except ValueError as exc:
                    raise GaeaError("bad_value", f"{plabel}.Id must be a valid GUID: {rval!r}") from exc
            elif nk == "color":
                if isinstance(rval, bool) or not isinstance(rval, int):
                    raise GaeaError("bad_value", f"{plabel}.Color must be a 32-bit integer")
                color = _signed_i32(rval)
            elif nk == "scale":
                if not _is_finite_number(rval):
                    raise GaeaError("bad_value", f"{plabel}.scale must be a finite number")
                sc = f32(float(rval))
                transform["ScaleX"] = sc
                transform["ScaleY"] = sc
            elif nk == "transform":
                if not isinstance(rval, Mapping):
                    raise GaeaError("bad_value", f"{plabel}.Transform must be an object")
                for tk, tv in rval.items():
                    t_key = _FLAT_TRANSFORM_ALIASES.get(norm(str(tk)))
                    if t_key is None:
                        raise GaeaError(
                            "unknown_param",
                            f"{plabel}.Transform has no key {tk!r}",
                            "known: " + ", ".join(TRANSFORM_DEFAULTS),
                        )
                    transform[t_key] = _coerce_typed(
                        t_key, tv, TRANSFORM_DEFAULTS[t_key], _TRANSFORM_ENUMS, f"{plabel}.Transform"
                    )
            elif nk == "composition":
                if not isinstance(rval, Mapping):
                    raise GaeaError("bad_value", f"{plabel}.Composition must be an object")
                for ck, cv in rval.items():
                    c_key = _FLAT_COMPOSITION_ALIASES.get(norm(str(ck)))
                    if c_key is None:
                        raise GaeaError(
                            "unknown_param",
                            f"{plabel}.Composition has no key {ck!r}",
                            "known: " + ", ".join(COMPOSITION_DEFAULTS),
                        )
                    composition[c_key] = _coerce_typed(
                        c_key, cv, COMPOSITION_DEFAULTS[c_key], _COMPOSITION_ENUMS, f"{plabel}.Composition"
                    )
            elif nk in _FLAT_TRANSFORM_ALIASES:
                t_key = _FLAT_TRANSFORM_ALIASES[nk]
                transform[t_key] = _coerce_typed(
                    t_key, rval, TRANSFORM_DEFAULTS[t_key], _TRANSFORM_ENUMS, plabel
                )
            elif nk in _FLAT_COMPOSITION_ALIASES:
                c_key = _FLAT_COMPOSITION_ALIASES[nk]
                composition[c_key] = _coerce_typed(
                    c_key, rval, COMPOSITION_DEFAULTS[c_key], _COMPOSITION_ENUMS, plabel
                )
            else:
                raise GaeaError("unknown_param", f"{plabel} has no key {rkey!r}", f"known: {known_hint}")

        required_inputs = max(required_inputs, source_index + 1)
        placements.append(
            {
                "Id": pid,
                "SourceIndex": source_index,
                "IsVisible": is_visible,
                "Color": color,
                "Transform": transform,
                "Composition": composition,
            }
        )

    return {"$values": placements}, required_inputs, warnings


def plain_placements(stored: Any) -> list[dict[str, Any]]:
    """Convert stored ``Construction.Placements`` JSON back to plain dicts for ``to_spec``."""
    raw = stored.get("$values", []) if isinstance(stored, Mapping) else (stored or [])
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        entry: dict[str, Any] = {
            "Id": str(item.get("Id", uuid.uuid4())),
            "SourceIndex": int(item.get("SourceIndex", 0)),
            "IsVisible": bool(item.get("IsVisible", True)),
            "Color": int(item.get("Color", DEFAULT_COLORS[0])),
        }
        if isinstance(item.get("Transform"), Mapping):
            entry["Transform"] = {
                k: (float(v) if isinstance(v, float) else v) for k, v in item["Transform"].items()
            }
        if isinstance(item.get("Composition"), Mapping):
            entry["Composition"] = {
                k: (float(v) if isinstance(v, float) else v) for k, v in item["Composition"].items()
            }
        out.append(entry)
    return out
