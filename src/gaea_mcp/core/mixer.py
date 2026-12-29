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

from . import graph as g
from . import imaging
from .catalog import norm
from .errors import GaeaError
from .graph import BLEND_MODES

MIXER_SWARM_BUG_VERSION = "3.0.0.3000"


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
            next((m for m in BLEND_MODES if norm(m) == norm(raw_mode)), None)
            if isinstance(raw_mode, str)
            else None
        )
        if mode is None:
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx - 1}].mode {raw_mode!r} is not a valid Combine mode",
                "use one of: " + ", ".join(BLEND_MODES),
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


def apply_combine_color_chain(
    doc: dict[str, Any],
    templates: Any,
    base_ref: int | str,
    layers: list[dict[str, Any]],
    name_prefix: str = "ColorBlend",
    to_ref: int | str | None = None,
    to_port: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Create and wire a Swarm-safe ``Combine`` RGB blend chain directly into ``doc``.

    Resolves all node references and validates every layer before mutating ``doc``.

    Args:
        doc: Terrain JSON document to mutate.
        templates: Loaded node template registry.
        base_ref: Base color node id or name.
        layers: Non-empty list of layer dicts with ``layer_id`` (or ``layer``), optional
            ``mask_id`` (or ``mask``), ``blending`` (0..1, default 1.0), and ``mode``.
        name_prefix: Name prefix for created ``Combine`` nodes.
        to_ref: Optional downstream consumer node id or name to wire the final output into.
        to_port: Optional input port on ``to_ref`` (defaults to primary input).

    Returns:
        Tuple of ``(created_nodes, warnings)``.
    """
    if not isinstance(layers, list) or not layers:
        raise GaeaError(
            "bad_mixer_layers",
            "combine_colors requires a non-empty 'layers' list in params",
            "pass params={'layers': [{'layer_id': '...', 'mask_id': '...', 'blending': 1.0}]}",
        )
    base_node = g.find_node(doc, base_ref)
    consumer = g.find_node(doc, to_ref) if to_ref is not None else None
    resolved_layers: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(layers):
        if not isinstance(raw, dict):
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx}] must be a dict",
                "pass {'layer_id': '...', 'mask_id': '...', 'blending': 1.0, 'mode': 'Blend'}",
            )
        layer_ref = raw.get("layer_id") if raw.get("layer_id") is not None else raw.get("layer")
        if layer_ref is None or layer_ref == "":
            raise GaeaError(
                "bad_mixer_layers",
                f"layers[{idx}] is missing required key 'layer_id'",
                "provide a node id or name in 'layer_id' for each layer",
            )
        layer_node = g.find_node(doc, layer_ref)
        mask_ref = raw.get("mask_id") if raw.get("mask_id") is not None else raw.get("mask")
        mask_node = g.find_node(doc, mask_ref) if mask_ref not in (None, "") else None
        entry: dict[str, Any] = {"layer_id": str(layer_node["Id"])}
        if mask_node is not None:
            entry["mask_id"] = str(mask_node["Id"])
        if "blending" in raw:
            entry["blending"] = raw["blending"]
        if "mode" in raw:
            entry["mode"] = raw["mode"]
        normalized.append(entry)
        resolved_layers.append((layer_node, mask_node))

    chain = combine_color_chain(str(base_node["Id"]), normalized, id_prefix=name_prefix)
    combine_tpl = g.lookup_template(templates, "Combine")
    spot = base_node["Position"]
    base_x = float(spot.get("X", 0.0))
    base_y = float(spot.get("Y", g.ORIGIN[1]))

    created: list[dict[str, Any]] = []
    warnings: list[str] = []
    current_node = base_node
    for idx, (spec_node, (layer_node, mask_node)) in enumerate(
        zip(chain["nodes"], resolved_layers, strict=True), start=1
    ):
        new_node, node_warnings = g.create_node(
            doc, combine_tpl, spec_node["params"], name=f"{name_prefix}_{idx}"
        )
        warnings.extend(node_warnings)
        new_node["Position"] = {"X": g.f32(base_x + idx * g.X_STEP), "Y": g.f32(base_y)}
        g.connect(doc, current_node["Id"], new_node["Id"], g.primary_port(current_node, "Out"), "In")
        g.connect(doc, layer_node["Id"], new_node["Id"], g.primary_port(layer_node, "Out"), "Input2")
        if mask_node is not None:
            g.connect(doc, mask_node["Id"], new_node["Id"], g.primary_port(mask_node, "Out"), "Mask")
        created.append(new_node)
        current_node = new_node

    if consumer is not None:
        into = to_port or g.primary_port(consumer, "In")
        g.connect(doc, current_node["Id"], consumer["Id"], g.primary_port(current_node, "Out"), into)
    return created, warnings
