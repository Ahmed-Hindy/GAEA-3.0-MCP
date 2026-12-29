"""The Gaea 3 port: file layout, Gaea 2 rewrites, node classes, export formats, Swarm's report.

Like the other tests these need no Gaea install: a fake Gaea 3 folder is made where one is needed.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from gaea_mcp import config as config_module
from gaea_mcp import setup
from gaea_mcp.core import builddef as bd
from gaea_mcp.core import formats, g3compat, housekeeping, swarm
from gaea_mcp.core.catalog import Catalog
from gaea_mcp.core.graph import add_node, new_port
from gaea_mcp.core.skeleton import file_major, is_gaea3, new_terrain, nodes
from gaea_mcp.core.templates import NodeTemplate

DATA = Path(setup.__file__).resolve().parent / "data"


def make_fake_gaea3(folder: Path) -> Path:
    """Gaea 3's layout: Resources/Documentation/Help.json and Resources/Examples (subfolders)."""
    (folder / "Resources" / "Documentation").mkdir(parents=True)
    (folder / "Resources" / "Examples" / "Landscape").mkdir(parents=True)
    (folder / "Resources" / "Documentation" / "Help.json").write_text("[]", encoding="utf-8")
    (folder / "whatsnew.md").write_text("# Gaea 3.0.0.3000\n", encoding="utf-8")
    (folder / "Gaea.Swarm.exe").write_bytes(b"")
    shutil.copyfile(
        DATA / "empty_terrain_g3.json", folder / "Resources" / "Examples" / "Landscape" / "Empty.terrain"
    )
    return folder


@pytest.fixture
def g3_cfg(tmp_path: Path) -> config_module.Config:
    gaea = make_fake_gaea3(tmp_path / "Gaea 3")
    env = {"GAEA_PATH": str(gaea), "GAEA_MCP_HOME": str(tmp_path / "home")}
    return config_module.load_config(env, registry=lambda: [])


def template(
    name: str, ports=(("In", "PrimaryIn, Required"), ("Out", "PrimaryOut")), params=()
) -> NodeTemplate:
    return NodeTemplate(
        name=name,
        json_type=f"QuadSpinner.Gaea.Nodes.{name}, Gaea.Nodes",
        version=None,
        key_order=tuple(params),
        param_keys=tuple(params),
        ports=tuple(ports),
        instances=1,
    )


# -- install and file layout ---------------------------------------------------------------------------


def test_gaea3_install_is_detected(g3_cfg: config_module.Config) -> None:
    assert g3_cfg.major == 3
    assert g3_cfg.nodes_json.name == "Help.json"
    assert g3_cfg.examples_dir == g3_cfg.gaea_path / "Resources" / "Examples"
    assert config_module.swarm_args(g3_cfg) is config_module.SWARM_ARGS_G3


def test_new_gaea3_terrain_has_the_nested_build_definition(g3_cfg: config_module.Config) -> None:
    doc = new_terrain(g3_cfg)
    assert is_gaea3(doc) and file_major(doc) == 3
    build = bd.definition(doc)
    assert bd.nested(build)
    bd.put(build, Resolution=2048, NumberOfTiles=4, Destination="C:/out")
    assert build["Sizing"]["Resolution"] == 2048
    assert build["Tiles"]["CountPerAxis"] == 4
    assert build["Output"]["Destination"] == "C:/out"
    assert bd.resolution(doc) == 2048
    assert bd.flat(build)["NumberOfTiles"] == 4


def test_gaea2_build_definition_stays_flat(cfg) -> None:
    doc = new_terrain(cfg)
    build = bd.definition(doc)
    assert not bd.nested(build) and not is_gaea3(doc)
    bd.put(build, Resolution=1024)
    assert build["Resolution"] == 1024 and bd.get(build, "Resolution") == 1024


def test_gaea3_nodes_get_directives_and_port_display_names(g3_cfg: config_module.Config) -> None:
    doc = new_terrain(g3_cfg)
    node = add_node(doc, template("Thermal"))
    assert node["Directives"] == []
    port = new_port(node, "Deposits", "Out", display="Loose")
    assert port["DisplayName"] == "Loose"
    assert {p["Name"]: p["DisplayName"] for p in node["Ports"]["$values"]}["In"] == "In"
    assert str(node["Id"]) in nodes(doc)


# -- Gaea 2 node types in specs ------------------------------------------------------------------------


def color_library(folder: Path) -> Path:
    folder.mkdir()
    guide = {"Libraries": {"Rock": {"176": "guid-rock-176"}, "Green": {"18": "guid-green-18"}}}
    gradients = {"Gradients": [{"Id": "guid-other"}, {"Id": "guid-green-18"}, {"Id": "guid-rock-176"}]}
    (folder / g3compat.LEGACY_GUIDE).write_text(json.dumps(guide), encoding="utf-8")
    (folder / g3compat.GRADIENTS).write_text(json.dumps(gradients), encoding="utf-8")
    return folder


def test_retired_gaea2_nodes_are_rewritten(tmp_path: Path) -> None:
    colors = color_library(tmp_path / "Color")
    spec = {
        "nodes": [
            {"id": "a", "type": "Autolevel"},
            {"id": "s", "type": "SatMap", "params": {"Library": "Green", "LibraryItem": 18, "Reverse": True}},
            {"id": "r", "type": "SatMap", "params": {"LibraryItem": 176}},
            {"id": "f", "type": "File", "params": {"FileName": "C:/h.png", "Gamma": 2}},
            {"id": "d", "type": "DuneSea", "params": {"Height": 0.4, "DuneType": "B"}},
            {"id": "m", "type": "Mountain", "params": {"Style": "Old", "ReduceDetails": True}},
        ]
    }
    known = {"Mountain": template("Mountain", params=("Style", "Seed"))}
    out, notes = g3compat.rewrite_spec(spec, known, colors)
    by_id = {n["id"]: n for n in out["nodes"]}
    assert by_id["a"] == {"id": "a", "type": "Adjust", "params": {"Autolevel": True}}
    assert by_id["s"]["type"] == "Colorize"
    assert by_id["s"]["params"] == {
        "Mode": "SatMaps",
        "Reverse": True,
        "CLUT": "guid-green-18",
        "LibraryItem": 1,
    }
    assert by_id["r"]["params"]["CLUT"] == "guid-rock-176"  # Gaea 2's default library is Rock
    assert by_id["f"]["params"] == {"RelativePath": False, "Filename": "C:/h.png"}
    assert by_id["d"]["type"] == "Sand" and by_id["d"]["params"]["Height"] == 0.4
    assert by_id["m"]["params"] == {"Style": "Old"}
    assert any("dropped Gamma" in n for n in notes)
    assert any("DuneType" in n for n in notes) and any("ReduceDetails" in n for n in notes)
    assert spec["nodes"][0]["type"] == "Autolevel"  # the input is not changed


def test_a_type_the_templates_know_is_kept() -> None:
    spec = {"nodes": [{"id": "a", "type": "Autolevel"}]}
    out, notes = g3compat.rewrite_spec(spec, {"Autolevel": template("Autolevel")})
    assert out["nodes"][0]["type"] == "Autolevel" and notes == []


def test_satmap_without_colour_library_says_so() -> None:
    out, notes = g3compat.rewrite_spec(
        {"nodes": [{"id": "c", "type": "SatMap", "params": {"LibraryItem": 9}}]}, {}
    )
    assert "CLUT" not in out["nodes"][0]["params"]
    assert "no Gaea 3 gradient" in notes[0]
    assert g3compat.replacement("LinearGradient") == "Gradient"


# -- node classes (data/g3_node_schema.json) -----------------------------------------------------------


def catalog(**params: list[tuple[str, str]]) -> Catalog:
    made = {
        name: SimpleNamespace(params=[SimpleNamespace(name=gui, type=kind, enum=()) for gui, kind in items])
        for name, items in params.items()
    }
    return SimpleNamespace(nodes=made)


def test_shipped_schema_covers_gaea3() -> None:
    schema = setup.load_g3_schema()
    assert schema is not None and len(schema["nodes"]) >= 176
    dunes = schema["nodes"]["Dunes"]
    assert dunes["json_type"] == "QuadSpinner.Gaea.Nodes.Dunes, Gaea.Nodes"
    assert ["SandIn", "In", "SandIn"] in dunes["ports"]
    assert schema["nodes"]["Mountain"]["params"]["Style"]["enum"] == [
        "Basic",
        "Eroded",
        "Old",
        "Alpine",
        "Strata",
    ]


def test_schema_confirms_keys_trims_baseline_nodes_and_makes_templates() -> None:
    schema = {
        "gaea_version": "3.0.0.3000",
        "nodes": {
            "Mountain": {
                "json_type": "M",
                "params": {"Style": {"type": "MountainStyle", "enum": ["Old"]}, "Height": {"type": "Single"}},
                "ports": [["In", "PrimaryIn", "In"], ["Out", "PrimaryOut", "Out"]],
            },
            "Terraces": {
                "json_type": "T",
                "params": {"Spacing": {"type": "Single"}},
                "ports": [["In", "PrimaryIn, Required", "In"], ["Out", "PrimaryOut", "Out"]],
            },
            "Dunes": {
                "json_type": "D",
                "version": None,
                "params": {"Amount": {"type": "Single", "default": 0.01}, "Duration": {"type": "Single"}},
                "ports": [["In", "PrimaryIn, Required", "Base"], ["Out", "PrimaryOut", "Out"]],
            },
        },
    }
    data = {
        "nodes": {
            "Mountain": {"params": {"Height": {"json": "float", "gui": "Height"}}, "ports": []},
            "Terraces": {
                "params": {"Spacing": {"json": "float"}, "Modulation": {"json": "float"}},
                "ports": [["In", "PrimaryIn"], ["Out", "PrimaryOut"], ["Modulation", "In"]],
                "from": "baseline-g2",
            },
        },
        "meta": {},
    }
    unmapped = {"gui_without_key": {"Mountain": {"Style": "Style"}}, "coverage": {}}
    cat = catalog(
        Mountain=[("Style", "enum"), ("Height", "float")],
        Terraces=[("Spacing", "float")],
        Dunes=[("Sand Amount", "float"), ("Duration", "float")],
    )
    setup.apply_g3_schema(data, unmapped, schema, cat, make={"Dunes"})
    mountain = data["nodes"]["Mountain"]
    assert list(mountain["params"]) == ["Style", "Height"]  # the class order
    assert mountain["params"]["Style"]["proof"] == "schema"
    assert "Mountain" not in unmapped["gui_without_key"]
    terraces = data["nodes"]["Terraces"]
    assert "Modulation" not in terraces["params"]
    assert terraces["ports"] == [["In", "PrimaryIn, Required"], ["Out", "PrimaryOut"]]
    dunes = data["nodes"]["Dunes"]
    assert dunes["from"] == "schema" and dunes["type"] == "D"
    assert dunes["params"]["Amount"]["gui"] == "Sand Amount" and dunes["params"]["Amount"]["sample"] == 0.01
    assert dunes["port_display"] == {"In": "Base"}
    assert data["meta"]["schema"]["node_types_made"] == 1


# -- export formats ------------------------------------------------------------------------------------


def test_png_names_follow_gaea3(g3_cfg: config_module.Config, cfg) -> None:
    g3_doc, g2_doc = new_terrain(g3_cfg), new_terrain(cfg)
    assert formats.stored(g3_doc, "PNG16") == "PNG64"  # 16 bits per channel
    assert formats.stored(g3_doc, "PNG8") == "PNG16"  # 8-bit RGB, not a palette
    assert formats.stored(g3_doc, "EXR") == "EXR"
    assert formats.stored(g2_doc, "PNG16") == "PNG16"
    assert formats.name("PNG64", gaea3=True) == "PNG16"
    assert formats.name("PNG16", gaea3=False) == "PNG16"


# -- Swarm 3 --------------------------------------------------------------------------------------------


def test_report_and_console_are_read(tmp_path: Path) -> None:
    (tmp_path / swarm.REPORT_FILE).write_text(
        "Result: Success\nResolution: 512\n101: Mountain - 00:00:01.60\n102: Erosion2 - 00:00:02.10\n"
        "Node failure events: 0\nExport completion events: 2\n",
        encoding="utf-8",
    )
    report = swarm.read_report(tmp_path)
    assert report == {
        "nodes": {"101": "Mountain", "102": "Erosion2"},
        "node_ms": {"101": 1600.0, "102": 2100.0},
        "result": "Success",
        "node_failures": 0,
        "exports": 2,
    }
    console = "\n".join(
        [
            "Gaea Build Swarm 3.0.0.3000",
            "Building Mountain...",
            "Exporting Mountain - Height_Out.png...",
            "Build completed.",
        ]
    )
    parsed = swarm.parse_log(console)
    assert "Mountain" in parsed["nodes_built"]
    assert parsed["exports"][0]["file"] == "Height_Out.png"
    assert parsed["errors"] == []


def test_gaea3_build_writes_a_copy_that_points_at_the_build_folder(tmp_path: Path, g3_cfg) -> None:
    from gaea_mcp.core.serializer import dumps

    terrain = tmp_path / "t.terrain"
    terrain.write_text(dumps(new_terrain(g3_cfg)), encoding="utf-8")
    copy = swarm.build_copy(terrain, tmp_path / "build")
    written = json.loads(copy.read_text(encoding="utf-8"))
    assert bd.get(bd.definition(written), "Destination") == str(tmp_path / "build")
    assert copy.parent == tmp_path / "build"


def test_gaea3_tiled_settings_keep_one_bucket(cfg, g3_cfg, tmp_path: Path) -> None:
    from gaea_mcp.core import features as ft
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import read_terrain, write_terrain
    from gaea_mcp.tools.settings import edit_settings

    box = today_dir(cfg)
    src = write_terrain(new_terrain(g3_cfg), box / "canyon_tiled_g3_v001.terrain", cfg=cfg)
    out = edit_settings("set_build", str(src), resolution=16384, tiles=8, tiled=True)
    assert "16384 px, 8 tiles of 2048" in out and ", tiled" in out
    doc = read_terrain(box / "canyon_tiled_g3_v002.terrain")
    build = bd.definition(doc)
    assert build["Mode"] == {"Type": "Standard"}  # Hybrid repeats the terrain in every bucket
    assert build["Output"]["Type"] == "CroppedTiles"
    assert build["Sizing"]["BucketResolution"] == build["Sizing"]["Resolution"] == 16384
    with pytest.raises(GaeaError, match="32768"):
        ft.set_resolution(doc, 32768)

    # a file saved as Hybrid in Gaea is built as Standard; its own copy is not changed
    bd.put(build, Type="Hybrid", HybridSubdivision="Balanced", BucketResolution=2048)
    saved = write_terrain(doc, box / "hybrid_g3_v001.terrain", cfg=cfg)
    copied = bd.definition(read_terrain(swarm.build_copy(saved, tmp_path / "b", resolution=1024)))
    assert copied["Mode"]["Type"] == "Standard"
    assert copied["Sizing"]["BucketResolution"] == copied["Sizing"]["Resolution"] == 1024
    assert copied["Tiles"]["CountPerAxis"] == 4 and copied["Tiles"]["Resolution"] == 256
    assert bd.get(bd.definition(read_terrain(saved)), "Type") == "Hybrid"

    single = edit_settings("set_build", str(box / "canyon_tiled_g3_v002.terrain"), tiled=False)
    assert ", tiled" not in single


def test_gaea3_build_copy_populates_region_scope_and_filters_artifacts(tmp_path: Path, g3_cfg) -> None:
    from gaea_mcp.core import features as ft
    from gaea_mcp.core.serializer import read_terrain, write_terrain

    doc = new_terrain(g3_cfg)
    ft.set_resolution(doc, 4096)
    ft.add_region(doc, "hero_n", (0.2, 0.5, 0.9), size=2048, width=0.25, x=0.375, y=0.75)
    src = write_terrain(doc, tmp_path / "reg.terrain", cfg=g3_cfg)

    bdir = tmp_path / "build"
    copy_path = swarm.build_copy(src, bdir, region="hero_n")
    copied = read_terrain(copy_path)
    bdef = bd.definition(copied)
    assert bdef["Mode"]["Type"] == "Region"
    assert bdef["Scope"]["Portion"]["Name"] == "hero_n"
    assert bdef["Scope"]["Position"] == {"X": 0.375, "Y": 0.75}
    assert bdef["Sizing"]["Resolution"] == 2048
    assert bdef["Sizing"]["BucketResolution"] == 2048

    (bdir / ".BuildArtifacts").mkdir(parents=True, exist_ok=True)
    (bdir / ".BuildArtifacts" / "101_Mountain_Out_y0_x0.graw").write_bytes(b"cache")
    tile_exr = bdir / "height_Out_y0_x0.exr"
    tile_exr.write_bytes(b"exr")
    assert swarm.list_outputs(bdir) == [tile_exr]
    assert housekeeping.build_files(bdir) == [tile_exr]
    assert swarm.clean_build_artifacts(bdir, preserve=True) == 0
    assert (bdir / ".BuildArtifacts").is_dir()
    assert swarm.clean_build_artifacts(bdir, preserve=False) == 5
    assert not (bdir / ".BuildArtifacts").exists()
    assert tile_exr.is_file()


def test_gaea3_job_cleans_build_artifacts_unless_preserved(
    tmp_path: Path, g3_cfg, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from gaea_mcp.core import features as ft
    from gaea_mcp.core.serializer import write_terrain

    for keep in (False, True):
        doc = new_terrain(g3_cfg)
        ft.set_tiled(doc, True)
        ft.set_resolution(doc, 2048)
        ft.set_tiles(doc, 2)
        bd.put(bd.definition(doc), PreserveTiledCache=keep)
        t_path = write_terrain(doc, tmp_path / f"t_{keep}.terrain", cfg=g3_cfg)
        bdir = tmp_path / f"out_{keep}"
        code = (
            f"from pathlib import Path; b = Path({str(bdir)!r}); "
            "(b / '.BuildArtifacts').mkdir(parents=True, exist_ok=True); "
            "(b / '.BuildArtifacts' / '101_Out_y0_x0.graw').write_bytes(b'1234567'); "
            "(b / 'height_Out_y0_x0.exr').write_bytes(b'exr'); "
            "(b / 'report.txt').write_text('Result: Success\\nNode failure events: 0\\n')"
        )
        monkeypatch.setattr(swarm, "swarm_command", lambda *a, _c=code, **k: [sys.executable, "-c", _c])
        mgr = swarm.JobManager(g3_cfg)
        job = swarm.Job(id=f"j-{keep}", terrain=str(t_path), buildpath=str(bdir), timeout_s=20)
        mgr.wait(mgr.submit(job), 20)
        assert job.state == "done", job.message
        assert (bdir / ".BuildArtifacts").exists() is keep
        assert [Path(p).name for p in job.outputs] == ["height_Out_y0_x0.exr"]


def test_schema_syncs_legacy_example_ports_without_clobbering_mixer() -> None:
    schema = {
        "gaea_version": "3.0.0.3000",
        "nodes": {
            "Thermal": {
                "json_type": "QuadSpinner.Gaea.Nodes.Thermal, Gaea.Nodes",
                "params": {},
                "ports": [
                    ["In", "PrimaryIn, Required", "In"],
                    ["Out", "PrimaryOut", "Out"],
                    ["Deposits", "Out", "Loose"],
                    ["DebrisHash", "Out", "DebrisHash"],
                ],
            },
            "Mixer": {
                "json_type": "QuadSpinner.Gaea.Nodes.Mixer, Gaea.Nodes",
                "params": {},
                "ports": [
                    ["In", "PrimaryIn, Required", "In"],
                    ["Out", "PrimaryOut", "Out"],
                    ["Layer1", "In", "Layer1"],
                    ["Mask1", "In", "Mask1"],
                ],
            },
        },
    }
    data = {
        "nodes": {
            "Thermal": {
                "params": {},
                "ports": [["In", "PrimaryIn, Required"], ["Out", "PrimaryOut"], ["Deposits", "Out"]],
            },
            "Mixer": {
                "params": {},
                "ports": [
                    ["In", "PrimaryIn, Required"],
                    ["Out", "PrimaryOut"],
                    ["Layer1", "In"],
                    ["Mask1", "In"],
                    ["Layer2", "In"],
                    ["Mask2", "In"],
                ],
            },
        },
        "meta": {},
    }
    unmapped = {"gui_without_key": {}, "coverage": {}}
    setup.apply_g3_schema(data, unmapped, schema, catalog())
    assert ["DebrisHash", "Out"] in data["nodes"]["Thermal"]["ports"]
    assert data["nodes"]["Thermal"]["port_display"] == {"Deposits": "Loose"}
    assert ["Layer2", "In"] in data["nodes"]["Mixer"]["ports"]


def test_tiled_preview_mosaic_single_tile_and_corridor_promote(tmp_path: Path, cfg, g3_cfg) -> None:
    import numpy as np
    from PIL import Image

    from gaea_mcp.core import features as ft
    from gaea_mcp.core import houdini, scale, tiles
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import write_terrain
    from gaea_mcp.tools.preview import make_preview

    box = today_dir(cfg)
    doc = new_terrain(g3_cfg)
    doc["Assets"]["$values"][0]["Terrain"].update(scale.dimensions(8000.0, 400.0))
    m = add_node(doc, template("Mountain"))
    ft.export_node(doc, m["Id"], filename="canyon_height", fmt="PNG16", ports="primary")
    t_path = write_terrain(doc, box / "tiled_prev_v001.terrain", cfg=cfg)

    bdir = box / "builds" / "tiled_prev_v001"
    (bdir / "Mountain").mkdir(parents=True, exist_ok=True)
    (bdir / "report.txt").write_text(f"Result: Success\nProject: {t_path}\n", encoding="utf-8")
    for ty in range(2):
        for tx in range(2):
            val = int((0.2 + 0.2 * tx + 0.3 * ty) * 65535)
            arr = np.full((64, 64), val, dtype=np.uint16)
            Image.fromarray(arr).save(bdir / "Mountain" / f"canyon_height_Out_y{ty}_x{tx}.png")

    stats_json = json.loads(make_preview("stats", file=str(bdir), detail=True))
    assert stats_json["tiles"] == [2, 2]
    assert stats_json["width"] == 128 and stats_json["height"] == 128
    assert stats_json["scale"]["width_m"] == 8000.0

    tile_stats = json.loads(make_preview("stats", file=str(bdir), detail=True, tile=[1, 0]))
    assert tile_stats["width"] == 64 and tile_stats["scale"]["width_m"] == 4000.0

    all_files = tiles.discover_image_files(bdir)
    kept = tiles.filter_files_by_tiles(all_files, tiles_x=[1])
    assert [p.name for p in kept] == [
        "canyon_height_Out_y0_x1.png",
        "canyon_height_Out_y1_x1.png",
    ]

    entries, wscale, grid, tpx = houdini._classify_build_outputs(bdir, tiles_x=[1])
    assert grid == (2, 2) and tpx == (64, 64) and wscale.width_m == 8000.0
    assert [(e["x"], e["y"], e["center_x_m"], e["center_z_m"]) for e in entries] == [
        (1, 0, 2000.0, -2000.0),
        (1, 1, 2000.0, 2000.0),
    ]


def test_gaea3_reuses_verified_gui_bakes_and_falls_back_when_missing(
    tmp_path: Path, g3_cfg, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from gaea_mcp.core import bake
    from gaea_mcp.core.serializer import write_terrain

    doc = new_terrain(g3_cfg)
    doc["Id"] = "abcd1234"
    n = add_node(doc, template("Mountain"))
    n["StateOverride"] = "Baked"
    t_path = write_terrain(doc, tmp_path / "baked_v001.terrain", cfg=g3_cfg)

    # Without Cache/Bakes files on disk, valid_bake_dir is None -> keeps --IgnoreCache
    assert bake.valid_bake_dir(doc, t_path) is None

    bake_folder = tmp_path / "Cache" / "Bakes" / "baked_v001_abcd1234"
    bake_folder.mkdir(parents=True)
    (bake_folder / f"{n['Id']}_Out.bin").write_bytes(b"\x00" * 16)
    (bake_folder / f"{n['Id']}_Out.meta").write_text('{"Resolution":"512"}', encoding="utf-8")
    assert bake.valid_bake_dir(doc, t_path) == bake_folder

    seen_args: list[list[str]] = []
    real_cmd = swarm.swarm_command

    def fake_cmd(*args, **kwargs):
        built_cmd = real_cmd(*args, **kwargs)
        seen_args.append(built_cmd)
        b_path = args[2]
        code = (
            f"from pathlib import Path; b = Path({str(b_path)!r}); "
            "(b / 'out.exr').write_bytes(b'exr'); "
            "(b / 'report.txt').write_text('Result: Success\\nNode failure events: 0\\n')"
        )
        return [sys.executable, "-c", code]

    monkeypatch.setattr(swarm, "swarm_command", fake_cmd)
    mgr = swarm.JobManager(g3_cfg)

    j1 = swarm.Job(id="j-cache", terrain=str(t_path), buildpath=str(tmp_path / "b1"), use_cache=True)
    mgr.wait(mgr.submit(j1), 20)
    assert j1.state == "done"
    assert "--IgnoreCache" not in seen_args[-1]
    assert Path(seen_args[-1][2]).name == "baked_v001.terrain"
    assert not (tmp_path / "b1" / swarm.BAKE_RUN_DIR).exists()

    j2 = swarm.Job(id="j-nocache", terrain=str(t_path), buildpath=str(tmp_path / "b2"), use_cache=False)
    mgr.wait(mgr.submit(j2), 20)
    assert j2.state == "done"
    assert "--IgnoreCache" in seen_args[-1]


def test_swarmhost_probe_skips_empty_fake_and_caches_license_fallback(
    tmp_path: Path, g3_cfg, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    from gaea_mcp.core import swarmhost

    swarmhost.clear_cache()
    exe = g3_cfg.swarmhost_exe
    exe.write_bytes(b"")
    assert swarmhost.ensure_warm(g3_cfg).mode == "empty"

    # Non-empty binary returning license error -> fallback cached (only 1 Popen call)
    exe.write_bytes(b"fake-exe-bytes")
    calls: list[list[str]] = []

    class FakeProc:
        pid = 999991

        def __init__(self, lines: list[str]) -> None:
            self.stdout = io.StringIO("\n".join(lines) + "\n")
            self._rc: int | None = None

        def poll(self) -> int | None:
            return self._rc

    monkeypatch.setattr(swarmhost, "_find_existing", lambda _exe: None)
    monkeypatch.setattr(swarmhost, "_kill_pid", lambda _pid: None)

    def fake_popen_bad(cmd, **_kw):
        calls.append(list(cmd))
        return FakeProc(
            ["Initializing environment.", "ERROR! Failed to initialize SwarmHost: License is not valid."]
        )

    monkeypatch.setattr(swarmhost.subprocess, "Popen", fake_popen_bad)
    s1 = swarmhost.ensure_warm(g3_cfg, timeout_s=2.0)
    s2 = swarmhost.ensure_warm(g3_cfg, timeout_s=2.0)
    assert not s1.available and s1.mode == "fallback_swarm"
    assert "License is not valid" in s1.reason
    assert s2 == s1 and len(calls) == 1
    assert "fallback" in swarmhost.status_line(g3_cfg)

    # Clear cache and verify ready marker caches warm_spawned
    swarmhost.clear_cache()
    monkeypatch.setattr(swarmhost.psutil, "pid_exists", lambda _pid: True)
    monkeypatch.setattr(
        swarmhost.subprocess,
        "Popen",
        lambda cmd, **_kw: FakeProc(["Initializing environment.", "Primary instance running."]),
    )
    s3 = swarmhost.ensure_warm(g3_cfg, timeout_s=2.0)
    assert s3.available and s3.mode == "warm_spawned"
    swarmhost._spawned_pid = None
    swarmhost.clear_cache()


def test_insert_lookdev_gates_adds_macro_and_erosion_gates(g3_cfg) -> None:
    from gaea_mcp.core import gates
    from gaea_mcp.core import graph as g
    from gaea_mcp.core.skeleton import nodes
    from gaea_mcp.core.templates import get_templates

    doc = new_terrain(g3_cfg)
    tpls = get_templates()
    mtn = add_node(doc, template("Mountain"))
    ero = add_node(doc, template("Erosion2"))
    thm = add_node(doc, template("Thermal"))
    col = add_node(doc, template("Colorize"))
    msk = add_node(doc, template("Slope"))
    g.connect(doc, mtn["Id"], ero["Id"], "Out", "In")
    g.connect(doc, ero["Id"], thm["Id"], "Out", "In")
    g.connect(doc, thm["Id"], col["Id"], "Out", "In")
    g.connect(doc, thm["Id"], msk["Id"], "Out", "In")

    actions, _warnings = gates.insert_lookdev_gates(doc, tpls)
    assert any("inserted MacroGate" in a for a in actions)
    assert any("inserted ErosionGate" in a for a in actions)
    all_nodes = nodes(doc).values()
    macro = next(n for n in all_nodes if n.get("Name") == "MacroGate")
    egate = next(n for n in all_nodes if n.get("Name") == "ErosionGate")
    assert macro["Ports"]["$values"][0]["Record"]["From"] == mtn["Id"]
    assert ero["Ports"]["$values"][0]["Record"]["From"] == macro["Id"]
    assert col["Ports"]["$values"][0]["Record"]["From"] == egate["Id"]
    assert msk["Ports"]["$values"][0]["Record"]["From"] == egate["Id"]

    # Running a second time is idempotent
    actions2, _ = gates.insert_lookdev_gates(doc, tpls)
    assert all("already present" in a for a in actions2)

    # Custom-named downstream Gate is also recognized without inserting a duplicate ErosionGate
    doc_c = new_terrain(g3_cfg)
    m2 = add_node(doc_c, template("Mountain"))
    e2 = add_node(doc_c, template("Erosion2"))
    cg = add_node(doc_c, template("Gate"), name="MyCustomGate")
    s2 = add_node(doc_c, template("Slope"))
    g.connect(doc_c, m2["Id"], e2["Id"], "Out", "In")
    g.connect(doc_c, e2["Id"], cg["Id"], "Out", "In")
    g.connect(doc_c, cg["Id"], s2["Id"], "Out", "In")
    actions_c, _ = gates.insert_lookdev_gates(doc_c, tpls)
    assert any("already present" in a and "MyCustomGate" in a for a in actions_c)
    assert not any(n.get("Name") == "ErosionGate" for n in nodes(doc_c).values())


def test_lookdev_pure_python_override_usda_and_contact_sheet_stitch(tmp_path: Path) -> None:
    from PIL import Image

    from gaea_mcp.core import lookdev

    usda = tmp_path / "lookdev_overrides.usda"
    lookdev.write_overrides_usda_fast(
        usda,
        ["/World/Looks/canyon_y0_x1_mtl"],
        {"cliff_tint": [1.1, 0.85, 0.65], "strata_strength": 0.65},
    )
    text = usda.read_text(encoding="utf-8")
    assert 'over "canyon_y0_x1_mtl"' in text
    assert "color3f inputs:value = (1.1, 0.85, 0.65)" in text
    assert "float inputs:value = 0.65" in text

    panels: list[Path] = []
    for i, rgb in enumerate(((180, 90, 60), (90, 140, 180), (120, 160, 90), (200, 170, 100)), start=1):
        p = tmp_path / f"p{i}.png"
        Image.new("RGB", (160, 90), rgb).save(p)
        panels.append(p)
    sheet = tmp_path / "sheet.jpg"
    lookdev.stitch_contact_sheet(
        panels,
        ["1. Aerial", "2. Eye", "3. Grazing", "4. Rim"],
        sheet,
        "test footer",
        panel_size=(160, 90),
    )
    assert sheet.is_file()
    with Image.open(sheet) as im:
        assert im.size == (320, 214)

    from gaea_mcp.core.errors import GaeaError

    for bad in (
        {"cliff_tint": [1.0, 0.5]},
        {"cliff_tint": 0.5},
        {"strata_strength": float("nan")},
        {"strata_strength": "high"},
    ):
        with pytest.raises(GaeaError) as exc_info:
            lookdev.write_overrides_usda_fast(tmp_path / "bad.usda", ["/World/Looks/m"], bad)
        assert exc_info.value.code == "bad_lookdev_param"


def _g3_phase3_templates():
    from gaea_mcp.core.catalog import norm
    from gaea_mcp.core.templates import NodeTemplate, Templates, get_templates

    orig = get_templates()
    base = dict(orig.nodes)

    def _mk(
        name: str,
        jtype: str,
        ports: tuple[tuple[str, str], ...],
        params: dict[str, dict[str, object]],
    ) -> NodeTemplate:
        pkeys = tuple(params)
        lookup: dict[str, str] = {}
        for k, facts in params.items():
            lookup[norm(k)] = k
            gui = facts.get("gui")
            if isinstance(gui, str):
                lookup[norm(gui)] = k
        return NodeTemplate(
            name=name,
            json_type=jtype,
            version=None,
            key_order=(*pkeys, *orig.node_tail),
            param_keys=pkeys,
            ports=ports,
            instances=0,
            params=params,
            lookup=lookup,
            port_names=frozenset(p[0] for p in ports),
        )

    base["Vector"] = _mk(
        "Vector",
        "QuadSpinner.Gaea.Nodes.VX.Vector, Gaea.Nodes",
        (("In", "PrimaryIn"), ("Out", "PrimaryOut")),
        {
            "Spline": {"json": "object", "type": "object", "gui": "Spline", "n": 0, "proof": "schema"},
            "Mode": {"json": "str", "type": "enum", "gui": "Mode", "enum": ["Filled", "Outline"], "n": 0},
            "OutlineThickness": {
                "json": "float",
                "type": "float",
                "gui": "Outline Thickness",
                "range": [0.0, 1.0],
                "n": 0,
            },
            "Height": {"json": "float", "type": "float", "gui": "Height", "range": [0.0, 1.0], "n": 0},
        },
    )
    base["SRivers"] = _mk(
        "SRivers",
        "QuadSpinner.Gaea.Nodes.SRivers, Gaea.Nodes",
        (("In", "PrimaryIn, Required"), ("Out", "PrimaryOut"), ("Channels", "Out")),
        {
            "RiverNodes": {"json": "list", "type": "list", "gui": "River Nodes", "n": 0, "proof": "schema"},
        },
    )
    base["Road"] = _mk(
        "Road",
        "QuadSpinner.Gaea.Nodes.Road, Gaea.Nodes",
        (("In", "PrimaryIn, Required"), ("Out", "PrimaryOut")),
        {
            "RoadWidth": {
                "json": "float",
                "type": "float",
                "gui": "Road Width",
                "range": [1.0, 1000.0],
                "n": 0,
            },
            "RoadNodes": {"json": "list", "type": "list", "gui": "Road Nodes", "n": 0, "proof": "schema"},
        },
    )
    base["Construction"] = _mk(
        "Construction",
        "QuadSpinner.Gaea.Nodes.Construction, Gaea.Nodes",
        (("In", "PrimaryIn, Required"), ("Out", "PrimaryOut"), ("Terrain1", "In")),
        {
            "PortCount": {"json": "int", "type": "int", "gui": "PortCount", "n": 0, "proof": "schema"},
            "ConstructionLayers": {
                "json": "int",
                "type": "byte",
                "gui": "Construction Layers",
                "n": 0,
                "proof": "schema",
            },
            "Placements": {"json": "list", "type": "list", "gui": "Placements", "n": 0, "proof": "schema"},
        },
    )
    return Templates(
        nodes=base,
        modifiers=orig.modifiers,
        node_tail=orig.node_tail,
        port_keys=orig.port_keys,
        meta={**orig.meta, "gaea_version": "3.0.0.3000"},
    )


def test_vector_srivers_road_spline_authoring_and_spec_roundtrip(tmp_path: Path, g3_cfg) -> None:
    from gaea_mcp.core import catalog as cat
    from gaea_mcp.core import graph as g
    from gaea_mcp.core import splines, validator
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.serializer import dumps, loads_raw, resolve
    from gaea_mcp.tools.catalog import _node_json

    doc = new_terrain(g3_cfg)
    tpls = _g3_phase3_templates()
    vtpl = g.lookup_template(tpls, "Vector")
    stpl = g.lookup_template(tpls, "SRivers")
    rtpl = g.lookup_template(tpls, "Road")

    # Vector with Bezier auto-handles
    vec, w_vec = g.create_node(
        doc,
        vtpl,
        {
            "Mode": "Outline",
            "OutlineThickness": 0.06,
            "Spline": {
                "points": [[0.15, 0.2], [0.5, 0.5], [0.85, 0.8]],
                "closed": False,
                "interpolation": "Bezier",
            },
        },
        name="HeroPath",
    )
    assert not w_vec
    sp_pts = vec["Spline"]["Points"]["$values"]
    assert len(sp_pts) == 3 and vec["Spline"]["Interpolation"] == "Bezier"
    assert sp_pts[1]["OutHandle"]["X"] > sp_pts[1]["Position"]["X"]

    mtn = add_node(doc, template("Mountain"))
    sr, _ = g.create_node(
        doc,
        stpl,
        {"RiverNodes": [[0.2, 0.1], [0.45, 0.4], [0.8, 0.9]]},
        name="CanyonRiver",
    )
    rd, _ = g.create_node(
        doc,
        rtpl,
        {"RoadWidth": 25.0, "points": [[0.1, 0.5], [0.5, 0.45], [0.9, 0.55]]},
        name="CanyonRoad",
    )
    g.connect(doc, mtn["Id"], sr["Id"], "Out", "In")
    g.connect(doc, mtn["Id"], rd["Id"], "Out", "In")
    g.mark_export(doc, vec["Id"], vtpl, "vec", "EXR")

    issues = validator.validate(doc, g3_cfg, tpls, for_build=True)
    assert not [i for i in issues if i.level == "error"], issues

    # Serialize + reload
    reloaded = resolve(loads_raw(dumps(doc)))
    re_nodes = reloaded["Assets"]["$values"][0]["Terrain"]["Nodes"].values()
    re_vec = next(n for n in re_nodes if n["Name"] == "HeroPath")
    assert len(re_vec["Spline"]["Points"]["$values"]) == 3

    # to_spec -> from_spec round-trip preserves spline and paths
    spec_warnings: list[str] = []
    spec = g.to_spec(doc, tpls, "phase3_splines", spec_warnings)
    rebuilt = g.from_spec(spec, tpls, g3_cfg)
    r_nodes = {n["Name"]: n for n in rebuilt["Assets"]["$values"][0]["Terrain"]["Nodes"].values()}
    assert len(r_nodes["HeroPath"]["Spline"]["Points"]["$values"]) == 3
    assert len(r_nodes["CanyonRiver"]["RiverNodes"]["$values"]) == 3
    assert len(r_nodes["CanyonRoad"]["RoadNodes"]["$values"]) == 3

    # Invalid input raises cleanly
    with pytest.raises(GaeaError):
        splines.coerce_vector2_list([[0.5, 0.5]], "SRivers.RiverNodes")
    with pytest.raises(GaeaError):
        splines.coerce_spline2d({"points": [[0.1, 0.1], [0.9, 0.9]], "interpolation": "Bogus"})
    with pytest.raises(GaeaError) as exc_info:
        splines.coerce_spline2d({"points": [[0.1, 0.2], [0.9, 0.8]], "clsoed": True})
    assert exc_info.value.code == "unknown_param"

    # Catalog detail metadata
    nodes_cat = cat.get_catalog().nodes
    if "Vector" in nodes_cat:
        assert "spline" in _node_json(nodes_cat["Vector"])
    if "SRivers" in nodes_cat:
        assert "path" in _node_json(nodes_cat["SRivers"])
    if "Road" in nodes_cat:
        assert "path" in _node_json(nodes_cat["Road"])


def test_construction_dynamic_ports_placements_and_spec_roundtrip(g3_cfg) -> None:
    from gaea_mcp.core import catalog as cat
    from gaea_mcp.core import constructor, validator
    from gaea_mcp.core import graph as g
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.tools.catalog import _node_json

    doc = new_terrain(g3_cfg)
    tpls = _g3_phase3_templates()
    ctpl = g.lookup_template(tpls, "Construction")
    base = add_node(doc, template("Constant"))
    mtn = add_node(doc, template("Mountain"))
    vol = add_node(doc, template("Volcano"))
    hil = add_node(doc, template("Mountain"))

    cn, _ = g.create_node(
        doc,
        ctpl,
        {
            "Placements": [
                {"source": 0, "x": 0.25, "y": 0.5, "scale": 0.35, "blend": "Glue2", "mask": "Round"},
                {
                    "SourceIndex": 1,
                    "Transform": {"X": 0.75, "Y": 0.5, "HeightScale": 1.2},
                    "Composition": {"BlendMode": "Max", "Operation": "Union", "MaskBias": 0.3},
                },
                {"source": 2, "x": 0.5, "y": 0.2, "scale_x": 0.4, "scale_y": 0.25, "grounding": "Adaptive"},
            ]
        },
        name="Landforms",
    )
    assert cn["PortCount"] == 3
    assert cn["ConstructionLayers"] == 3
    # Color must fit signed 32-bit Int32 for Newtonsoft.Json deserialization in Gaea 3 Swarm
    for pl in cn["Placements"]["$values"]:
        assert -(2**31) <= pl["Color"] <= 2**31 - 1

    g.connect(doc, base["Id"], cn["Id"], "Out", "In")
    g.connect(doc, mtn["Id"], cn["Id"], "Out", "Terrain1")
    g.connect(doc, vol["Id"], cn["Id"], "Out", "Terrain2")
    g.connect(doc, hil["Id"], cn["Id"], "Out", "Terrain3")
    g.mark_export(doc, cn["Id"], ctpl, "const", "EXR")

    issues = validator.validate(doc, g3_cfg, tpls, for_build=False)
    assert not [i for i in issues if i.level == "error"], issues
    assert not [i for i in issues if i.code in ("unknown_port", "unconnected_placement")], issues

    spec = g.to_spec(doc, tpls, "phase3_const")
    rebuilt = g.from_spec(spec, tpls, g3_cfg)
    r_vals = rebuilt["Assets"]["$values"][0]["Terrain"]["Nodes"].values()
    r_cn = next(n for n in r_vals if n["Name"] == "Landforms")
    assert r_cn["PortCount"] == 3
    assert len(r_cn["Placements"]["$values"]) == 3
    assert r_cn["Placements"]["$values"][0]["Composition"]["BlendMode"] == "Glue2"
    assert r_cn["Placements"]["$values"][2]["Transform"]["Grounding"] == "Adaptive"

    with pytest.raises(GaeaError):
        constructor.coerce_placements([{"source": 0, "bogus_key": 1}])
    nodes_cat = cat.get_catalog().nodes
    if "Construction" in nodes_cat:
        assert "placements" in _node_json(nodes_cat["Construction"])


def test_unreal_exporter_single_and_tiled_world_partition_checks(tmp_path: Path, cfg, g3_cfg) -> None:
    import numpy as np
    from PIL import Image

    from gaea_mcp.core import features as ft
    from gaea_mcp.core import scale, unreal
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import write_terrain

    box = today_dir(cfg)
    doc = new_terrain(g3_cfg)
    doc["Assets"]["$values"][0]["Terrain"].update(scale.dimensions(8000.0, 512.0))
    m = add_node(doc, template("Mountain"))
    ft.export_node(doc, m["Id"], filename="canyon_height", fmt="PNG16", ports="primary")
    t_path = write_terrain(doc, box / "ue_test_v001.terrain", cfg=cfg)

    bdir = box / "builds" / "ue_test_v001"
    (bdir / "Mountain").mkdir(parents=True, exist_ok=True)
    (bdir / "report.txt").write_text(f"Result: Success\nProject: {t_path}\n", encoding="utf-8")

    # Continuous 2x2 height ramp so adjacent tile seams match
    ys = np.linspace(0.1, 0.9, 128, dtype=np.float32)
    xs = np.linspace(0.1, 0.9, 128, dtype=np.float32)
    gx, gy = np.meshgrid(xs, ys)
    full_h = 0.5 * gx + 0.5 * gy
    for ty in range(2):
        for tx in range(2):
            sub_h = full_h[ty * 64 : (ty + 1) * 64, tx * 64 : (tx + 1) * 64]
            # Repeat shared border edge so seam delta is 0
            u16 = np.round(sub_h * 65535.0).astype(np.uint16)
            Image.fromarray(u16).save(bdir / "Mountain" / f"canyon_height_Out_y{ty}_x{tx}.png")
            flow_u8 = np.clip(np.round((sub_h * 0.8) * 255.0), 0, 255).astype(np.uint8)
            Image.fromarray(flow_u8).save(bdir / "Mountain" / f"canyon_flow_Out_y{ty}_x{tx}.png")

    # Non-square subset rejected in single mode
    with pytest.raises(GaeaError) as exc_info:
        unreal.export_unreal(bdir, tmp_path / "ue_bad", "canyon", tiles_x=[0], ue_tiled=False, cfg=cfg)
    assert exc_info.value.code == "non_square_tiles"

    # Unpacked masks reported when > 8 layers are present
    ten_masks = {f"m{i:02d}": np.full((16, 16), i / 10.0, dtype=np.float32) for i in range(10)}
    packed10 = unreal._pack_masks(ten_masks, tmp_path / "ue_10m", "t10")
    assert len(packed10["unpacked_masks"]) == 2
    assert packed10["unpacked_masks"] == ["m08", "m09"]

    # Non-contiguous square subset rejected in single mode
    bdir3 = box / "builds" / "ue_3x3_v001"
    (bdir3 / "Mountain").mkdir(parents=True, exist_ok=True)
    (bdir3 / "report.txt").write_text(f"Result: Success\nProject: {t_path}\n", encoding="utf-8")
    for ty in range(3):
        for tx in range(3):
            u16 = np.full((32, 32), int((0.2 + 0.1 * tx + 0.1 * ty) * 65535), dtype=np.uint16)
            Image.fromarray(u16).save(bdir3 / "Mountain" / f"canyon_height_Out_y{ty}_x{tx}.png")
    with pytest.raises(GaeaError) as nc_exc:
        unreal.export_unreal(
            bdir3, tmp_path / "ue_nc", "canyon", tiles_x=[0, 2], tiles_y=[0, 2], ue_tiled=False, cfg=cfg
        )
    assert nc_exc.value.code == "non_contiguous_tiles"

    # Single stitched mode (2x2 -> 127)
    res_single = unreal.export_unreal(
        bdir, tmp_path / "ue_single", "canyon", ue_size=127, ue_tiled=False, cfg=cfg
    )
    assert res_single["mode"] == "single"
    assert res_single["ue_size"] == 127
    assert Path(res_single["meta_file"]).is_file()
    assert Path(res_single["r16"]).is_file()
    assert Path(res_single["png"]).is_file()
    assert Path(res_single["macro_normal"]).is_file()
    assert "MasksA" in res_single["masks"]["packed"]
    assert all(res_single["checks"].values()), res_single["checks"]

    # World Partition tiled mode
    res_wp = unreal.export_unreal(
        bdir, tmp_path / "ue_wp", "canyon", ue_size=127, ue_tiled=True, cfg=cfg
    )
    assert res_wp["mode"] == "world_partition_tiled"
    assert res_wp["exported_tiles"] == 4
    assert res_wp["checks"]["png_eq_r16"] is True
    assert res_wp["checks"]["height_delta_ok"] is True


def test_horizon_skirt_auto_and_external_file_seam_under_5m(tmp_path: Path) -> None:
    import numpy as np
    from PIL import Image

    from gaea_mcp.core import horizon

    ys = np.linspace(0.2, 0.8, 128, dtype=np.float32)
    xs = np.linspace(0.2, 0.8, 128, dtype=np.float32)
    gx, gy = np.meshgrid(xs, ys)
    hero = 0.5 + 0.25 * np.sin(gx * np.pi) * np.cos(gy * np.pi)
    hero = hero.astype(np.float32)

    # Auto mode
    auto_info = horizon.prepare_horizon(
        hero,
        (-1000.0, 1000.0, -1000.0, 1000.0),
        400.0,
        100.0,
        tmp_path / "hor_auto",
        "canyon",
        horizon_source="auto",
        horizon_res=128,
    )
    assert auto_info["mode"] == "auto"
    assert auto_info["size_m"] == 6000.0
    assert Path(auto_info["height_file"]).is_file()
    assert auto_info["seam_under_5m"] is True
    assert auto_info["seam_median_m"] < 5.0

    # External file mode (intentionally offset raw outer heightfield)
    ext_arr = np.full((128, 128), 0.15, dtype=np.float32)
    ext_path = tmp_path / "outer.png"
    Image.fromarray(np.round(ext_arr * 65535.0).astype(np.uint16)).save(ext_path)

    ext_info = horizon.prepare_horizon(
        hero,
        (-1000.0, 1000.0, -1000.0, 1000.0),
        400.0,
        100.0,
        tmp_path / "hor_ext",
        "canyon",
        horizon_source=str(ext_path),
        horizon_res=128,
    )
    assert ext_info["mode"] == "external"
    assert ext_info["raw_seam_median_m"] > 20.0
    assert ext_info["seam_under_5m"] is True
    assert ext_info["seam_median_m"] < 5.0


def test_blender_strips_ocio_and_houdini_rejects_non_contiguous_horizon(
    tmp_path: Path, cfg, g3_cfg, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    import numpy as np
    from PIL import Image

    from gaea_mcp.core import blender, houdini, scale
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import write_terrain

    seen_env: dict[str, str] = {}

    def fake_run(_cmd, **kwargs):
        seen_env.update(kwargs.get("env") or {})
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setenv("OCIO", r"C:\fake\aces_config.ocio")
    monkeypatch.setattr(blender.subprocess, "run", fake_run)
    blender._run(tmp_path / "blender.exe", [], tmp_path / "b.log")
    assert all(k.upper() != "OCIO" for k in seen_env)

    # Houdini rejects non-contiguous tiles when horizon_file is enabled
    box = today_dir(cfg)
    doc = new_terrain(g3_cfg)
    doc["Assets"]["$values"][0]["Terrain"].update(scale.dimensions(9000.0, 500.0))
    t_path = write_terrain(doc, box / "hnc_v001.terrain", cfg=cfg)
    bdir = box / "builds" / "hnc_v001"
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / "report.txt").write_text(f"Result: Success\nProject: {t_path}\n", encoding="utf-8")
    for ty in range(3):
        for tx in range(3):
            arr = np.full((32, 32), 20000, dtype=np.uint16)
            Image.fromarray(arr).save(bdir / f"Height_Out_y{ty}_x{tx}.png")

    monkeypatch.setattr(houdini, "find_hython", lambda *_a, **_kw: tmp_path / "hython.exe")
    with pytest.raises(GaeaError) as exc_info:
        houdini.make_scene(
            bdir,
            tmp_path / "hou_nc",
            "hnc",
            tiles_x=[0, 2],
            tiles_y=[0, 2],
            horizon_file="auto",
            cfg=cfg,
        )
    assert exc_info.value.code == "non_contiguous_tiles"


def test_horizon_diffuses_border_ridge_and_houdini_prefers_final_color(
    tmp_path: Path, cfg, g3_cfg
) -> None:
    import numpy as np
    from PIL import Image

    from gaea_mcp.core import horizon, houdini, imaging, scale
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import write_terrain

    # Sharp ridge touching the hero border should diffuse smoothly across the auto skirt
    hero = np.full((128, 128), 0.1, dtype=np.float32)
    hero[56:72, :] = 0.9
    info = horizon.prepare_horizon(
        hero,
        (-1000.0, 1000.0, -1000.0, 1000.0),
        400.0,
        0.0,
        tmp_path / "hor_ridge",
        "ridge",
        horizon_source="auto",
        horizon_res=192,
    )
    assert info["seam_under_5m"] is True and info["seam_median_m"] == 0.0
    out_arr = imaging.load_image(info["height_file"]).data
    border_ptp = float(np.ptp(out_arr[:, 64]))  # along hero west edge column
    far_ptp = float(np.ptp(out_arr[:, 4]))  # far west skirt column
    assert far_ptp < border_ptp * 0.75, f"expected diffused skirt ({far_ptp}) < border ({border_ptp})"

    # _classify_build_outputs prefers mesa_color_Out over mesa_basecolor_Out
    box = today_dir(cfg)
    doc = new_terrain(g3_cfg)
    doc["Assets"]["$values"][0]["Terrain"].update(scale.dimensions(4000.0, 500.0))
    t_path = write_terrain(doc, box / "col_pick_v001.terrain", cfg=cfg)
    bdir = box / "builds" / "col_pick_v001"
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / "report.txt").write_text(f"Result: Success\nProject: {t_path}\n", encoding="utf-8")
    Image.fromarray(np.full((32, 32), 20000, dtype=np.uint16)).save(bdir / "mesa_height_Out.png")
    Image.fromarray(np.full((32, 32, 3), [180, 90, 50], dtype=np.uint8)).save(bdir / "mesa_basecolor_Out.png")
    Image.fromarray(np.full((32, 32, 3), [50, 120, 180], dtype=np.uint8)).save(bdir / "mesa_color_Out.png")
    entries, _, _, _ = houdini._classify_build_outputs(bdir)
    assert Path(entries[0]["color"]).name == "mesa_color_Out.png"


def test_mixer_combine_alternative_and_effect_verifier(tmp_path: Path, g3_cfg) -> None:
    import numpy as np
    from PIL import Image

    from gaea_mcp.core import catalog as cat
    from gaea_mcp.core import graph as g
    from gaea_mcp.core import mixer, validator
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.templates import get_templates
    from gaea_mcp.tools.catalog import _node_json

    tpls = get_templates()
    # Non-destructive Combine chain (1 layer and multi-layer)
    with pytest.raises(GaeaError):
        mixer.combine_color_chain("c1", [])
    with pytest.raises(GaeaError):
        mixer.combine_color_chain("c1", [{"mask_id": "m"}])
    for bad_layer in (
        {"layer_id": "c2", "mode": "NotAMode"},
        {"layer_id": "c2", "blending": float("nan")},
        {"layer_id": "c2", "blending": "half"},
        {"layer_id": "c2", "blending": 1.5},
        {"layer_id": "c2", "blending": True},
    ):
        with pytest.raises(GaeaError) as exc_info:
            mixer.combine_color_chain("c1", [bad_layer])
        assert exc_info.value.code == "bad_mixer_layers"

    chain = mixer.combine_color_chain(
        "c1",
        [
            {"layer_id": "c2", "mask_id": "m", "blending": 0.8},
            {"layer_id": "c3", "blending": 0.5, "mode": "Multiply"},
        ],
    )
    assert len(chain["nodes"]) == 2
    assert chain["output_node"] == "color_blend_2"

    src_type = "Colorize" if "Colorize" in tpls.nodes else "SatMap"
    spec = {
        "name": "combine_chain_test",
        "nodes": [
            {"id": "m", "type": "Mountain", "params": {"Seed": 1}},
            {"id": "c1", "type": src_type},
            {"id": "c2", "type": src_type},
            {"id": "c3", "type": src_type},
            *chain["nodes"],
        ],
        "edges": [
            {"from": "m", "to": "c1"},
            {"from": "m", "to": "c2"},
            {"from": "m", "to": "c3"},
            *chain["edges"],
        ],
        "exports": [{"node": chain["output_node"], "filename": "Out", "format": "PNG8"}],
    }
    doc = g.from_spec(spec, tpls, g3_cfg)
    issues = validator.validate(doc, g3_cfg, tpls, for_build=True)
    assert not [i for i in issues if i.level == "error"], issues

    # Verify pixel-diff helper on identical vs changed RGB images
    base_p = tmp_path / "base.png"
    same_p = tmp_path / "same.png"
    diff_p = tmp_path / "diff.png"
    Image.fromarray(np.full((32, 32, 3), [220, 40, 40], dtype=np.uint8)).save(base_p)
    Image.fromarray(np.full((32, 32, 3), [220, 40, 40], dtype=np.uint8)).save(same_p)
    Image.fromarray(np.full((32, 32, 3), [40, 40, 220], dtype=np.uint8)).save(diff_p)

    same_res = mixer.verify_mixer_effect(base_p, same_p)
    diff_res = mixer.verify_mixer_effect(base_p, diff_p)
    assert same_res["effective"] is False and same_res["changed_pct"] == 0.0
    assert diff_res["effective"] is True and diff_res["changed_pct"] == 100.0

    # Validator emits mixer_swarm recommending Combine
    mx_doc = new_terrain(g3_cfg)
    mx = add_node(mx_doc, template("Mixer"))
    g.mark_export(mx_doc, mx["Id"], template("Mixer"), "mx", "PNG8")
    mx_issues = [i for i in validator.validate(mx_doc, g3_cfg, tpls) if i.code == "mixer_swarm"]
    assert mx_issues and "Combine" in mx_issues[0].fix

    nodes_cat = cat.get_catalog().nodes
    if "Mixer" in nodes_cat:
        assert "swarm_note" in _node_json(nodes_cat["Mixer"])


def test_catalog_verifiable_coverage_matrix_and_unmapped_qualification() -> None:
    from gaea_mcp.core import catalog as cat
    from gaea_mcp.core import coverage
    from gaea_mcp.core.templates import get_templates
    from gaea_mcp.tools.catalog import _coverage

    assert coverage.qualify_unmapped_param("Mesher", "Create UVs")["category"] == "legacy_doc_label"
    assert coverage.qualify_unmapped_param("Mesher", "Create UVs")["replaced_by"] == "UVMode"
    assert coverage.qualify_unmapped_param("MathX", "Open Editor")["category"] == "ui_command"
    assert coverage.qualify_unmapped_param("Trees", "Preview Info")["category"] == "ui_readonly"
    assert coverage.qualify_unmapped_param("Mountain", "NonExistent")["category"] == "unknown"

    c = cat.get_catalog()
    tpls = get_templates()
    report = coverage.build_coverage_report(c, tpls, gaea_major=3)
    by_name = {e["name"]: e for e in report["nodes"]}
    if "Mixer" in by_name:
        assert by_name["Mixer"]["measured_effect"] == "known_swarm_noop"
    for en in ("CutNoise", "FileSequence", "Pond", "SpectralEmbedder"):
        if en in by_name and not by_name[en]["has_template"]:
            assert by_name[en]["build_status"] == "unregistered_in_swarm"
            assert by_name[en]["measured_effect"] == "unavailable"

    # Deterministic synthetic catalog tests all 3 coverage fixes even without a live Nodes.json.
    from gaea_mcp.core.catalog import Catalog, Node
    from gaea_mcp.core.templates import NodeTemplate, Templates

    def _syn_tpl(name: str, instances: int) -> NodeTemplate:
        return NodeTemplate(
            name=name,
            json_type=f"QuadSpinner.Gaea.Nodes.{name}, Gaea.Nodes",
            version=None,
            key_order=(),
            param_keys=(),
            ports=(("Out", "PrimaryOut"),),
            instances=instances,
            params={},
            lookup={},
            port_names=frozenset({"Out"}),
        )

    syn_cat = Catalog(
        nodes={
            n: Node(name=n, description="", params=())
            for n in ("Mountain", "Slope", "Mixer", "CutNoise")
        },
        examples_dir=Path("."),
    )
    syn_tpls = Templates(
        nodes={
            "Mountain": _syn_tpl("Mountain", 3),
            "Slope": _syn_tpl("Slope", 2),
            "Mixer": _syn_tpl("Mixer", 1),
        },
        modifiers={},
        node_tail=(),
        port_keys=(),
        meta={},
    )

    synthetic = coverage.build_coverage_report(
        syn_cat, syn_tpls, g3_check={"nodes": {"Mountain": "ok"}, "schema_nodes": {}}, gaea_major=3
    )
    syn_by_name = {e["name"]: e for e in synthetic["nodes"]}
    assert synthetic["summary"]["build_verified"] == 1
    assert synthetic["summary"]["seen_in_example"] == 2
    assert syn_by_name["Mountain"]["build_status"] == "ok"
    assert syn_by_name["Mountain"]["measured_effect"] == "untested"
    assert syn_by_name["Slope"]["build_status"] == "seen_in_example"
    assert syn_by_name["Slope"]["measured_effect"] == "untested"
    assert syn_by_name["Mixer"]["build_status"] == "seen_in_example"
    assert syn_by_name["Mixer"]["measured_effect"] == "known_swarm_noop"
    assert syn_by_name["CutNoise"]["build_status"] == "unregistered_in_swarm"
    assert syn_by_name["CutNoise"]["measured_effect"] == "unavailable"

    # g3_baseline_check.json must only apply on Gaea 3+.
    g2_report = coverage.build_coverage_report(
        syn_cat, syn_tpls, g3_check={"nodes": {"Mountain": "ok"}, "schema_nodes": {}}, gaea_major=2
    )
    g2_by_name = {e["name"]: e for e in g2_report["nodes"]}
    assert g2_report["summary"]["build_verified"] == 0
    assert g2_report["summary"]["seen_in_example"] == 3
    assert g2_by_name["Mountain"]["build_status"] == "seen_in_example"
    assert g2_by_name["Mixer"]["measured_effect"] == "untested"
    assert g2_by_name["CutNoise"]["build_status"] == "missing_template"
    assert g2_by_name["CutNoise"]["measured_effect"] == "untested"

    lines = _coverage(c, tpls, None, None, detail=False)
    assert 1 <= len(lines) <= 15
    assert "coverage:" in lines[0] and "seen-in-example" in lines[0] and "params:" in lines[1]

    raw_json = _coverage(c, tpls, "Mixer", None, detail=True)
    parsed = json.loads(raw_json[0])
    assert "summary" in parsed and "nodes" in parsed


def test_graph_combine_colors_action(cfg, g3_cfg) -> None:
    from gaea_mcp.core import graph as g
    from gaea_mcp.core import validator
    from gaea_mcp.core.errors import GaeaError
    from gaea_mcp.core.sandbox import today_dir
    from gaea_mcp.core.serializer import read_terrain, write_terrain
    from gaea_mcp.core.templates import get_templates
    from gaea_mcp.tools.graph import edit_graph

    tpls = get_templates()
    src_type = "Colorize" if "Colorize" in tpls.nodes else "SatMap"
    doc = g.from_spec(
        {
            "name": "combine_tool_test",
            "nodes": [
                {"id": "m", "type": "Mountain", "params": {"Seed": 7}},
                {"id": "c1", "type": src_type, "name": "BaseCol"},
                {"id": "c2", "type": src_type, "name": "LayerCol"},
                {"id": "c3", "type": src_type, "name": "TopCol"},
                {"id": "mask", "type": "Slope", "name": "SlopeMask"},
                {"id": "out", "type": "Adjust", "name": "FinalOut"},
            ],
            "edges": [
                {"from": "m", "to": "c1"},
                {"from": "m", "to": "c2"},
                {"from": "m", "to": "c3"},
                {"from": "m", "to": "mask"},
            ],
            "exports": [{"node": "out", "filename": "Final", "format": "PNG8"}],
        },
        tpls,
        g3_cfg,
    )
    box = today_dir(cfg)
    src = write_terrain(doc, box / "combine_tool_v001.terrain", cfg=cfg)

    with pytest.raises(GaeaError) as exc_missing:
        edit_graph("combine_colors", str(src), node="BaseCol", params={})
    assert exc_missing.value.code == "bad_mixer_layers"

    with pytest.raises(GaeaError) as exc_unknown:
        edit_graph(
            "combine_colors",
            str(src),
            node="BaseCol",
            params={"layers": [{"layer_id": "NoSuchNode"}]},
        )
    assert exc_unknown.value.code == "unknown_node_ref"

    # Original file remains untouched on error.
    assert len(nodes(read_terrain(src))) == 6

    out = edit_graph(
        "combine_colors",
        str(src),
        node="BaseCol",
        to="FinalOut",
        name="RockBlend",
        params={
            "layers": [
                {"layer_id": "LayerCol", "mask_id": "SlopeMask", "blending": 0.75},
                {"layer_id": "TopCol", "blending": 0.4, "mode": "Multiply"},
            ]
        },
    )
    assert "chained 2 Combine node(s): " in out and "RockBlend_1" in out and "RockBlend_2" in out
    assert "->" in out

    v2_path = box / "combine_tool_v002.terrain"
    v2 = read_terrain(v2_path)
    issues = validator.validate(v2, g3_cfg, tpls, for_build=True)
    assert not [i for i in issues if i.level == "error"], issues
    combines = [n for n in nodes(v2).values() if n.get("Name", "").startswith("RockBlend_")]
    assert len(combines) == 2
