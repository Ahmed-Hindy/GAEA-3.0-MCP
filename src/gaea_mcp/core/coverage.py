"""Verifiable catalog coverage matrix and unmapped GUI parameter qualification.

Distinguishes for every node in Gaea's catalog whether it has a template, whether its
serialization is writable/readable, its Swarm build status, its measured runtime effect,
and the reason any GUI label in ``Help.json`` has no matching JSON property.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import g3compat
from .catalog import Catalog, norm
from .templates import Templates

G3_CHECK_FILE = Path(__file__).resolve().parents[1] / "data" / "g3_baseline_check.json"

# All 20 unmapped GUI parameters on templated Gaea 3.0.0.3000 nodes, keyed by (saved_type, gui_param).
UNMAPPED_GUI_CLASSIFICATION: dict[tuple[str, str], dict[str, str]] = {
    # 15 UI-only readouts / status / warning labels with no backing JSON property
    ("Accumulator", "Warning"): {
        "category": "ui_readonly",
        "reason": "GUI diagnostic warning label with no serialized property",
    },
    ("Debris", "Information"): {
        "category": "ui_readonly",
        "reason": "GUI info banner with no serialized property",
    },
    ("Export", "Information Houdini"): {
        "category": "ui_readonly",
        "reason": "GUI Houdini integration info banner with no serialized property",
    },
    ("Export", "Information Color Management"): {
        "category": "ui_readonly",
        "reason": "GUI color management info banner with no serialized property",
    },
    ("LoopEnd", "Information"): {
        "category": "ui_readonly",
        "reason": "GUI info banner with no serialized property",
    },
    ("Mesher", "Topology Warning"): {
        "category": "ui_readonly",
        "reason": "GUI compatibility warning label with no serialized property",
    },
    ("Mesher", "Mesh Info"): {
        "category": "ui_readonly",
        "reason": "GUI computed mesh stats label with no serialized property",
    },
    ("Mesher", "LOD Info"): {
        "category": "ui_readonly",
        "reason": "GUI computed LOD summary label with no serialized property",
    },
    ("Normals", "Information 1"): {
        "category": "ui_readonly",
        "reason": "GUI info banner with no serialized property",
    },
    ("Rivers", "Information"): {
        "category": "ui_readonly",
        "reason": "GUI info banner with no serialized property",
    },
    ("TextureBaker", "Information"): {
        "category": "ui_readonly",
        "reason": "GUI info banner with no serialized property",
    },
    ("TextureBaker", "LOD Info"): {
        "category": "ui_readonly",
        "reason": "GUI computed LOD summary label with no serialized property",
    },
    ("TileInput", "Tile Info"): {
        "category": "ui_readonly",
        "reason": "GUI computed tile summary label with no serialized property",
    },
    ("Trees", "Preview Info"): {
        "category": "ui_readonly",
        "reason": "GUI tree preview summary label with no serialized property",
    },
    ("Unreal", "LOD Info"): {
        "category": "ui_readonly",
        "reason": "GUI computed LOD summary label with no serialized property",
    },
    # 1 UI command button
    ("MathX", "Open Editor"): {
        "category": "ui_command",
        "reason": "GUI button that opens the expression editor dialog",
    },
    # 4 legacy Help.json labels superseded in Gaea 3.0 Mesher
    ("Mesher", "Artifact Reduction"): {
        "category": "legacy_doc_label",
        "reason": "Legacy Help.json label with no backing property in Gaea 3.0 Mesher",
    },
    ("Mesher", "Create UVs"): {
        "category": "legacy_doc_label",
        "reason": "Legacy boolean label replaced by UVMode enum in Gaea 3.0",
        "replaced_by": "UVMode",
    },
    ("Mesher", "Create Walls"): {
        "category": "legacy_doc_label",
        "reason": "Legacy boolean label replaced by Edge property in Gaea 3.0",
        "replaced_by": "Edge",
    },
    ("Mesher", "Level of Detail"): {
        "category": "legacy_doc_label",
        "reason": "Legacy enum label replaced by LODs property in Gaea 3.0",
        "replaced_by": "LODs",
    },
}

EDGE_NODE_STATUS: dict[str, dict[str, str]] = {
    "CutNoise": {
        "status": "unregistered_in_swarm",
        "gaea_version": "3.0.0.3000",
        "error": "The given key 'CutNoise' was not present in the dictionary.",
    },
    "FileSequence": {
        "status": "unregistered_in_swarm",
        "gaea_version": "3.0.0.3000",
        "error": "The given key 'FileSequence' was not present in the dictionary.",
    },
    "Pond": {
        "status": "unregistered_in_swarm",
        "gaea_version": "3.0.0.3000",
        "error": "The given key 'Pond' was not present in the dictionary.",
    },
    "SpectralEmbedder": {
        "status": "unregistered_in_swarm",
        "gaea_version": "3.0.0.3000",
        "error": "The given key 'SpectralEmbedder' was not present in the dictionary.",
    },
    "Macro": {
        "status": "requires_macro_definition",
        "gaea_version": "3.0.0.3000",
        "error": "Needs an installed .macro definition and MacroId",
    },
    "MacroName": {
        "status": "macro_placeholder",
        "gaea_version": "3.0.0.3000",
        "error": "Macro placeholder without runtime class",
    },
}


def qualify_unmapped_param(saved_node: str, gui_param: str) -> dict[str, str]:
    """Return the qualification entry for an unmapped GUI parameter on a templated node."""
    found = UNMAPPED_GUI_CLASSIFICATION.get((saved_node, gui_param))
    if found is not None:
        return dict(found)
    return {
        "category": "unknown",
        "reason": "No matching JSON property found in Gaea.Nodes.dll",
    }


def _load_g3_check() -> dict[str, Any]:
    try:
        return json.loads(G3_CHECK_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def build_coverage_report(
    catalog: Catalog,
    templates: Templates,
    g3_check: dict[str, Any] | None = None,
    gaea_major: int = 3,
) -> dict[str, Any]:
    """Build a verifiable coverage matrix across all nodes in ``catalog``.

    Args:
        catalog: Loaded Gaea node catalog.
        templates: Loaded ``Templates`` bundle.
        g3_check: Optional parsed ``g3_baseline_check.json`` dict (loaded automatically if None).
        gaea_major: Major Gaea version (2 or 3).

    Returns:
        Dict with ``"summary"`` counts and ``"nodes"`` per-node verification entries.
    """
    if gaea_major >= 3:
        check_data = _load_g3_check() if g3_check is None else g3_check
    else:
        check_data = {}
    checked_nodes: dict[str, str] = check_data.get("nodes") or {}
    checked_schema: dict[str, str] = check_data.get("schema_nodes") or {}

    entries: list[dict[str, Any]] = []
    unmapped_by_category: dict[str, int] = {
        "ui_readonly": 0,
        "ui_command": 0,
        "legacy_doc_label": 0,
        "unknown": 0,
    }
    templated = 0
    build_verified = 0
    seen_in_example = 0
    known_swarm_noop = 0
    unavailable = 0
    params_mapped = 0
    params_total_templated = 0

    for gui_name in sorted(catalog.nodes):
        node = catalog.nodes[gui_name]
        saved_type = gui_name if gui_name in templates.nodes else None
        if saved_type is None and gaea_major >= 3:
            alias = g3compat.ALIASES.get(gui_name)
            if alias and alias in templates.nodes:
                saved_type = alias

        tpl = templates.nodes.get(saved_type) if saved_type else None
        has_template = tpl is not None

        if not has_template:
            source = "none"
            writable_readable = False
            is_edge = gaea_major >= 3 and gui_name in EDGE_NODE_STATUS
            build_status = EDGE_NODE_STATUS[gui_name]["status"] if is_edge else "missing_template"
            measured_effect = "unavailable" if is_edge else "untested"
            mapped_p = 0
            unmapped_params: dict[str, dict[str, str]] = {}
            unavailable += 1
        else:
            assert tpl is not None and saved_type is not None
            templated += 1
            writable_readable = True
            if tpl.instances > 0:
                source = "example"
            elif saved_type in checked_nodes:
                source = "baseline-g2"
            elif saved_type in checked_schema:
                source = "schema"
            else:
                source = "example"

            if checked_nodes.get(saved_type) == "ok" or checked_schema.get(saved_type) == "ok":
                build_status = "ok"
                build_verified += 1
            elif tpl.instances > 0:
                build_status = "seen_in_example"
                seen_in_example += 1
            elif gaea_major >= 3 and saved_type in EDGE_NODE_STATUS:
                build_status = EDGE_NODE_STATUS[saved_type]["status"]
            else:
                build_status = "untested"

            if gaea_major >= 3 and saved_type == "Mixer":
                measured_effect = "known_swarm_noop"
                known_swarm_noop += 1
            elif gaea_major >= 3 and saved_type in EDGE_NODE_STATUS:
                measured_effect = "unavailable"
            else:
                measured_effect = "untested"

            facts = tpl.params
            known_keys = {norm(k) for k in facts} | {
                norm(str(p.get("gui") or "")) for p in facts.values()
            }
            mapped_p = 0
            unmapped_params = {}
            for p in node.params:
                if norm(p.name) in known_keys:
                    mapped_p += 1
                else:
                    qual = qualify_unmapped_param(saved_type, p.name)
                    unmapped_params[p.name] = qual
                    cat_key = qual["category"]
                    unmapped_by_category[cat_key] = unmapped_by_category.get(cat_key, 0) + 1
            params_mapped += mapped_p
            params_total_templated += len(node.params)

        entries.append(
            {
                "name": gui_name,
                "saved_type": saved_type,
                "has_template": has_template,
                "source": source,
                "writable_readable": writable_readable,
                "build_status": build_status,
                "measured_effect": measured_effect,
                "mapped_params": mapped_p,
                "total_params": len(node.params),
                "unmapped_params": unmapped_params,
            }
        )

    return {
        "summary": {
            "catalog_nodes": len(catalog.nodes),
            "templated": templated,
            "missing_templates": len(catalog.nodes) - templated,
            "build_verified": build_verified,
            "seen_in_example": seen_in_example,
            "known_swarm_noop": known_swarm_noop,
            "unavailable": unavailable,
            "params_mapped": params_mapped,
            "params_total_templated": params_total_templated,
            "unmapped_by_category": unmapped_by_category,
        },
        "nodes": entries,
    }
