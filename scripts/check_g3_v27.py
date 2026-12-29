# ruff: noqa: T201
"""Reusable Gaea 3 v2.7 verification harness: Mixer vs Combine, edge nodes, and coverage matrix.

Usage (Windows, Gaea 3 installed)::

    set GAEA_PATH=C:\\Program Files\\QuadSpinner\\Gaea 3
    uv run python scripts/check_g3_v27.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from gaea_mcp import setup
from gaea_mcp.config import gaea_version, get_config
from gaea_mcp.core import catalog as cat
from gaea_mcp.core import coverage, mixer
from gaea_mcp.core.graph import from_spec
from gaea_mcp.core.serializer import dumps
from gaea_mcp.core.swarm import read_report, run_build
from gaea_mcp.core.templates import get_templates, templates_from_data


def _run_spec(tag: str, spec: dict, templates, cfg, tmp: Path) -> tuple[object, dict, dict[str, Path]]:
    doc = from_spec(spec, templates, cfg)
    tpath = tmp / f"{tag}.terrain"
    tpath.write_text(dumps(doc), encoding="utf-8", newline="")
    bdir = tmp / f"build_{tag}"
    res = run_build(tpath, bdir, resolution=512, timeout_s=120)
    rep = read_report(bdir)
    imgs = {p.stem: p for p in sorted(bdir.rglob("*.png"))}
    return res, rep, imgs


def main() -> int:
    cfg = get_config()
    if cfg.major < 3:
        print(f"needs Gaea 3; found {gaea_version(cfg)} at {cfg.gaea_path}")
        return 2
    tpls = get_templates()
    c = cat.get_catalog()
    schema = setup.load_g3_schema()

    print(f"=== Gaea {gaea_version(cfg)} v2.7 Verification ===")
    with tempfile.TemporaryDirectory(prefix="gaea-v27-check-") as raw_tmp:
        tmp = Path(raw_tmp)

        print("\n--- 1. Mixer vs Combine RGB Blend ---")
        for layer_idx in (1, 15):
            tag = f"mixer_l{layer_idx}"
            spec = {
                "name": tag,
                "nodes": [
                    {"id": "m", "type": "Mountain", "params": {"Seed": 42}},
                    {
                        "id": "c1",
                        "type": "Colorize",
                        "params": {"Mode": "Gradient", "Start": [0.9, 0.1, 0.1], "End": [1.0, 0.2, 0.1]},
                    },
                    {
                        "id": "c2",
                        "type": "Colorize",
                        "params": {"Mode": "Gradient", "Start": [0.1, 0.1, 0.9], "End": [0.1, 0.3, 1.0]},
                    },
                    {
                        "id": "mx",
                        "type": "Mixer",
                        "params": {
                            f"Layer{layer_idx}": {"BlendMode": "Blend", "Blending": 1.0, "IsVisible": True}
                        },
                    },
                ],
                "edges": [
                    {"from": "m", "to": "c1"},
                    {"from": "m", "to": "c2"},
                    {"from": "c1", "to": "mx", "to_port": "In"},
                    {"from": "c2", "to": "mx", "to_port": f"Layer{layer_idx}"},
                    {"from": "m", "to": "mx", "to_port": f"Mask{layer_idx}"},
                ],
                "exports": [
                    {"node": "c1", "filename": "Base", "format": "PNG8"},
                    {"node": "mx", "filename": "Mix", "format": "PNG8"},
                ],
            }
            res, rep, imgs = _run_spec(tag, spec, tpls, cfg, tmp)
            eff = mixer.verify_mixer_effect(imgs["Base_Out"], imgs["Mix_Out"])
            print(
                f"  [{tag}] exit={res.exit_code} result={rep.get('result')} "
                f"effective={eff['effective']} max_diff={eff['max_diff']} changed_pct={eff['changed_pct']}%"
            )

        chain = mixer.combine_color_chain("c1", [{"layer_id": "c2", "mask_id": "m", "blending": 1.0}])
        comb_spec = {
            "name": "combine_color",
            "nodes": [
                {"id": "m", "type": "Mountain", "params": {"Seed": 42}},
                {
                    "id": "c1",
                    "type": "Colorize",
                    "params": {"Mode": "Gradient", "Start": [0.9, 0.1, 0.1], "End": [1.0, 0.2, 0.1]},
                },
                {
                    "id": "c2",
                    "type": "Colorize",
                    "params": {"Mode": "Gradient", "Start": [0.1, 0.1, 0.9], "End": [0.1, 0.3, 1.0]},
                },
                *chain["nodes"],
            ],
            "edges": [{"from": "m", "to": "c1"}, {"from": "m", "to": "c2"}, *chain["edges"]],
            "exports": [
                {"node": "c1", "filename": "Base", "format": "PNG8"},
                {"node": chain["output_node"], "filename": "Mix", "format": "PNG8"},
            ],
        }
        res_c, rep_c, imgs_c = _run_spec("combine_color", comb_spec, tpls, cfg, tmp)
        eff_c = mixer.verify_mixer_effect(imgs_c["Base_Out"], imgs_c["Mix_Out"])
        print(
            f"  [combine_color] exit={res_c.exit_code} result={rep_c.get('result')} "
            f"effective={eff_c['effective']} max_diff={eff_c['max_diff']} changed_pct={eff_c['changed_pct']}%"
        )

        print("\n--- 2. Unregistered Edge Nodes Re-Test ---")
        sources = setup.read_sources(cfg)
        cat_fresh = cat.load_catalog(cfg)
        data, unmapped = setup.build(sources, cat_fresh, gaea_version(cfg))
        setup.merge_baseline(
            data, unmapped, setup.load_baseline(), cat_fresh, only=setup.g3_accepted(), tag="baseline-g2"
        )
        setup.apply_g3_schema(data, unmapped, schema, cat_fresh, make=set(schema["nodes"]), tag="candidate")
        all_tpls = templates_from_data(data, unmapped)

        fseq_dir = tmp / "seq"
        fseq_dir.mkdir()
        Image.fromarray(np.full((64, 64), 32768, dtype=np.uint16)).save(fseq_dir / "frame_0001.png")

        for en, params, extra_edges in [
            ("CutNoise", {}, []),
            ("FileSequence", {"Folder": str(fseq_dir), "Frame": 1}, []),
            ("Pond", {"Scale": 0.3, "Depth": 0.2, "X": 0.5, "Y": 0.5}, []),
            (
                "SpectralEmbedder",
                {},
                [
                    {"from": "m2", "to": "x", "to_port": "Target"},
                    {"from": "m", "to": "x", "to_port": "TargetMask"},
                ],
            ),
        ]:
            spec = {
                "name": f"edge_{en}",
                "nodes": [
                    {"id": "m", "type": "Mountain", "params": {"Seed": 11}},
                    {"id": "m2", "type": "Mountain", "params": {"Seed": 22}},
                    {"id": "x", "type": en, "params": params},
                ],
                "edges": [{"from": "m", "to": "x"}, *extra_edges],
                "exports": [{"node": "x", "filename": en, "format": "PNG16"}],
            }
            res_e, _rep_e, _ = _run_spec(f"edge_{en}", spec, all_tpls, cfg, tmp)
            msg = res_e.failure_lines[0] if res_e.failure_lines else "ok"
            if res_e.exit_code == 0:
                print(f"  [{en}] exit=0 UNEXPECTED SUCCESS — re-evaluate node support!")
            else:
                print(f"  [{en}] exit={res_e.exit_code} {msg}")

    print("\n--- 3. Coverage Matrix Summary ---")
    report = coverage.build_coverage_report(c, tpls, gaea_major=cfg.major)
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
