"""Mixer effect verification and Swarm-safe Combine color-blending alternative.

On Gaea 3.0.0.3000 Swarm, ``Mixer`` returns its ``In`` input unchanged (including Layer1,
Layer15, and QuadSpinner's own shipped example). This module provides:
- ``verify_mixer_effect`` to empirically compare a base output against a mixed output.
- ``combine_color_chain`` to construct a non-destructive ``GraphSpec`` fragment using
  ``Combine`` (``Mode="Blend"``) nodes that blend RGB maps reliably in Swarm.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from . import imaging
from .catalog import norm
from .errors import GaeaError

MIXER_SWARM_BUG_VERSION = "3.0.0.3000"
COMBINE_BLEND_MODES: tuple[str, ...] = (
    "Blend",
    "Add",
    "Screen",
    "Subtract",
    "Difference",
    "Multiply",
    "Divide",
    "Divide2",
    "Max",
    "Min",
    "Hypotenuse",
    "Overlay",
    "Power",
    "Exclusion",
    "Dodge",
    "Burn",
    "SoftLight",
    "HardLight",
    "PinLight",
    "GrainMerge",
    "GrainExtract",
    "Reflect",
    "Glow",
    "Phoenix",
)


def verify_mixer_effect(
    base_path: Path,
    mix_path: Path,
    threshold: float = 0.01,
) -> dict[str, Any]:
    """Compare two build outputs pixel-by-pixel to verify whether mixing changed the color.

    Args:
        base_path: Path to the base (``In``) image output.
        mix_path: Path to the mixed output image.
        threshold: Minimum per-channel absolute difference (0..1) counted as a changed pixel.

    Returns:
        Dictionary with ``max_diff``, ``mean_diff``, ``changed_pct``, and ``effective``.
    """
    base = imaging.load_image(base_path).data.astype(np.float32)
    mixed = imaging.load_image(mix_path).data.astype(np.float32)
    if base.shape != mixed.shape:
        raise GaeaError(
            "shape_mismatch",
            f"Base {base.shape} and mix {mixed.shape} dimensions differ",
            "export both outputs at the same resolution and channel count",
        )
    diff = np.abs(base - mixed)
    per_pixel = diff.max(axis=-1) if diff.ndim == 3 else diff
    max_diff = float(diff.max())
    mean_diff = float(diff.mean())
    changed_pct = float((per_pixel > float(threshold)).mean() * 100.0)
    effective = bool(changed_pct > 0.1 and max_diff > float(threshold))
    return {
        "base": str(Path(base_path).resolve()),
        "mix": str(Path(mix_path).resolve()),
        "max_diff": round(max_diff, 4),
        "mean_diff": round(mean_diff, 4),
        "changed_pct": round(changed_pct, 2),
        "threshold": float(threshold),
        "effective": effective,
    }


def combine_color_chain(
    base_id: str,
    layers: list[dict[str, Any]],
    id_prefix: str = "color_blend",
) -> dict[str, Any]:
    """Build a non-destructive ``GraphSpec`` fragment chaining ``Combine`` nodes for RGB blending.

    Args:
        base_id: Existing node id supplying the base color input.
        layers: Non-empty list of dicts with ``layer_id`` and optional ``mask_id``,
            ``blending`` (float 0..1, default 1.0), and ``mode`` (default ``"Blend"``).
        id_prefix: Prefix for generated ``Combine`` node ids.

    Returns:
        Dict with ``nodes``, ``edges``, and ``output_node`` suitable for appending to a ``GraphSpec``.
    """
    if not layers:
        raise GaeaError(
            "bad_mixer_layers",
            "combine_color_chain requires at least one layer",
            "pass layers=[{'layer_id': '...', 'mask_id': '...'}]",
        )
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    current = str(base_id)
    for idx, layer in enumerate(layers, start=1):
        if not isinstance(layer, dict) or not layer.get("layer_id"):
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx - 1}] is missing required key 'layer_id'",
                "provide a node id in 'layer_id' for each layer",
            )
        node_id = f"{id_prefix}_{idx}"
        raw_blend = layer.get("blending", 1.0)
        if (
            isinstance(raw_blend, bool)
            or not isinstance(raw_blend, int | float)
            or not math.isfinite(float(raw_blend))
            or not (0.0 <= float(raw_blend) <= 1.0)
        ):
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx - 1}].blending must be a finite number in 0..1, got {raw_blend!r}",
                "pass a float between 0.0 and 1.0",
            )
        ratio = float(raw_blend)
        raw_mode = layer.get("mode", "Blend")
        mode = (
            next((m for m in COMBINE_BLEND_MODES if norm(m) == norm(raw_mode)), None)
            if isinstance(raw_mode, str)
            else None
        )
        if mode is None:
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx - 1}].mode {raw_mode!r} is not a valid Combine mode",
                "use one of: " + ", ".join(COMBINE_BLEND_MODES),
            )
        nodes.append(
            {
                "id": node_id,
                "type": "Combine",
                "params": {"Mode": mode, "Ratio": ratio},
            }
        )
        edges.append({"from": current, "to": node_id, "to_port": "In"})
        edges.append({"from": str(layer["layer_id"]), "to": node_id, "to_port": "Input2"})
        if layer.get("mask_id"):
            edges.append({"from": str(layer["mask_id"]), "to": node_id, "to_port": "Mask"})
        current = node_id
    return {
        "nodes": nodes,
        "edges": edges,
        "output_node": current,
    }
