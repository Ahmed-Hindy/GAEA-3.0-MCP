"""Headless Houdini (``hython``) script: build a true-metre SOP HeightField + Solaris USD scene, or verify it.

Invoked by ``gaea_mcp.core.houdini`` in two separate processes:
1. ``hython houdini_scene.py build <spec.json> <result.json>`` — builds ``/obj/<name>`` (multi-tile or
   single-image HeightField volumes with named masks, ``OUT_HEIGHTFIELD``, ``convertheightfield`` polygon
   mesh with planar UVs and MaterialX colour shader, ``OUT_TERRAIN_MESH``) and ``/stage`` Solaris USD
   export (``/World/Terrain``), then saves the ``.hip``/``.hiplc``/``.hipnc`` and ``.usdc``.
2. ``hython houdini_scene.py verify <spec.json> <result.json>`` — reopens the saved scene (and USD stage)
   in a fresh ``hython`` session and measures world-space metre bounds, elevation range, and layer names.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import hou  # type: ignore[import-not-found]


def _hip_extension() -> str:
    cat = hou.licenseCategory()
    if cat == hou.licenseCategoryType.Indie:
        return ".hiplc"
    if cat in (hou.licenseCategoryType.Apprentice, hou.licenseCategoryType.ApprenticeHD):
        return ".hipnc"
    return ".hip"


def _build_material(matnet: Any, name: str, color_tex: str | None) -> Any:
    """Create a Karma/USD-compatible MaterialX surface (or Principled fallback) in ``matnet``."""
    try:
        sub = matnet.createNode("subnet", f"{name}_mtl")
        sub.setMaterialFlag(True)
        surf = sub.createNode("mtlxstandard_surface", "surface")
        surf.parm("specular_roughness").set(0.85)
        surf.parm("specular").set(0.15)
        if color_tex:
            img = sub.createNode("mtlximage", "albedo_tex")
            img.parm("file").set(color_tex)
            surf.setNamedInput("base_color", img, "out")
        else:
            surf.parmTuple("base_color").set((0.62, 0.44, 0.31))
        out = sub.createNode(" suboutput" if False else "subnetconnector", "surface_output")
        out.parm("connectorkind").set("output")
        out.parm("parmname").set("surface")
        out.parm("parmlabel").set("Surface")
        out.parm("parmtype").set("surface")
        out.setInput(0, surf)
        sub.layoutChildren()
        return sub
    except Exception:  # noqa: BLE001
        princ = matnet.createNode("principledshader::2.0", f"{name}_mtl")
        princ.parm("rough").set(0.85)
        if color_tex:
            princ.parm("basecolor_useTexture").set(1)
            princ.parm("basecolor_texture").set(color_tex)
        return princ


def build_scene(spec: dict[str, Any]) -> dict[str, Any]:
    hou.hipFile.clear(suppress_save_prompt=True)
    name = spec["name"]
    tile_w = float(spec["tile_width_m"])
    relief_m = float(spec["relief_m"])
    base_m = float(spec.get("base_altitude_m") or 0.0)
    lod = float(spec["mesh_lod"])
    tiles: list[dict[str, Any]] = spec["tiles"]

    obj = hou.node("/obj")
    geo = obj.createNode("geo", name)
    for child in list(geo.children()):
        child.destroy()

    matnet = obj.createNode("matnet", f"{name}_materials")
    first_color = next((t.get("color") for t in tiles if t.get("color")), None)
    mtl = _build_material(matnet, name, first_color)

    merge_hf = geo.createNode("merge", "merge_heightfield_tiles")
    merge_mesh = geo.createNode("merge", "merge_mesh_tiles")

    for entry in tiles:
        tx_i, ty_i = int(entry["x"]), int(entry["y"])
        cx, cz = float(entry["center_x_m"]), float(entry["center_z_m"])
        tag = f"y{ty_i}_x{tx_i}"

        hf = geo.createNode("heightfield_file", f"hf_{tag}")
        hf.parm("filename").set(entry["height"])
        hf.parm("layer").set("height")
        hf.parm("size").set(tile_w)
        hf.parm("heightscale").set(relief_m)
        hf.parm("sampling").set(1)  # Corner sampling -> seamless tile borders
        hf.parm("rotate").set(90.0)  # North (row 0) -> -Z, East (col W-1) -> +X
        chain = hf

        for mask_name, mask_path in sorted((entry.get("masks") or {}).items()):
            mf = geo.createNode("heightfield_file", f"mask_{mask_name}_{tag}")
            mf.setInput(0, chain)
            mf.parm("filename").set(mask_path)
            mf.parm("layer").set(mask_name)
            mf.parm("size").set(tile_w)
            mf.parm("heightscale").set(1.0)
            mf.parm("sampling").set(1)
            mf.parm("rotate").set(90.0)
            chain = mf

        xf = geo.createNode("xform", f"place_{tag}")
        xf.setInput(0, chain)
        xf.parm("tx").set(cx)
        xf.parm("tz").set(cz)
        merge_hf.setNextInput(xf)

        # Convert each tile to polygon mesh with local [0..1] planar UVs so per-tile colour maps align
        conv = geo.createNode("convertheightfield", f"mesh_{tag}")
        conv.setInput(0, xf)
        conv.parm("lod").set(lod)

        uv = geo.createNode("attribwrangle", f"uv_{tag}")
        uv.setInput(0, conv)
        uv.parm("snippet").set(
            f"float u = (@P.x - ({cx!r})) / ({tile_w!r}) + 0.5;\n"
            f"float v = 0.5 - (@P.z - ({cz!r})) / ({tile_w!r});\n"
            "v@uv = set(clamp(u, 0.0, 1.0), clamp(v, 0.0, 1.0), 0.0);"
        )

        tile_color = entry.get("color")
        tile_mtl = (
            _build_material(matnet, f"{name}_{tag}", tile_color) if len(tiles) > 1 and tile_color else mtl
        )
        mat_sop = geo.createNode("material", f"mat_{tag}")
        mat_sop.setInput(0, uv)
        mat_sop.parm("shop_materialpath1").set(tile_mtl.path())
        merge_mesh.setNextInput(mat_sop)

    out_hf = geo.createNode("null", "OUT_HEIGHTFIELD")
    out_hf.setInput(0, merge_hf)

    xf_alt = geo.createNode("xform", "apply_base_altitude")
    xf_alt.setInput(0, merge_mesh)
    xf_alt.parm("ty").set(base_m)

    nml = geo.createNode("normal", "normals")
    nml.setInput(0, xf_alt)

    out_mesh = geo.createNode("null", "OUT_TERRAIN_MESH")
    out_mesh.setInput(0, nml)
    out_mesh.setDisplayFlag(True)
    out_mesh.setRenderFlag(True)
    geo.layoutChildren()
    matnet.layoutChildren()

    usd_path: str | None = None
    if spec.get("write_usd", True):
        stage = hou.node("/stage")
        si = stage.createNode("sopimport", "import_terrain")
        si.parm("soppath").set(out_mesh.path())
        si.parm("enable_pathprefix").set(1)
        si.parm("pathprefix").set("/World/Terrain")
        si.parm("copycontents").set(1)
        si.parm("bindmaterials").set("createbind")

        cfg_layer = stage.createNode("configurelayer", "stage_meters")
        cfg_layer.setInput(0, si)
        cfg_layer.parm("setmetersperunit").set(1)
        cfg_layer.parm("metersperunit").set(1.0)
        cfg_layer.parm("setupaxis").set(1)
        for axis_token in ("Y", "y"):
            try:
                cfg_layer.parm("upaxis").set(axis_token)
                break
            except Exception:  # noqa: BLE001
                continue

        rop = stage.createNode("usd_rop", "export_terrain_usd")
        rop.setInput(0, cfg_layer)
        rop.parm("savestyle").set("flattenalllayers")
        usd_path = str(Path(spec["output_dir"]) / f"{name}.usdc")
        rop.parm("lopoutput").set(usd_path)
        rop.parm("execute").pressButton()
        stage.layoutChildren()

    ext = _hip_extension()
    hip_path = str(Path(spec["output_dir"]) / f"{name}{ext}")
    hou.hipFile.save(hip_path)
    return {
        "hip_file": hip_path,
        "usd_file": usd_path,
        "houdini_version": hou.applicationVersionString(),
        "license": str(hou.licenseCategory()),
    }


def verify_scene(spec: dict[str, Any]) -> dict[str, Any]:
    hip_path = spec["hip_file"]
    hou.hipFile.load(hip_path, suppress_save_prompt=True, ignore_load_warnings=True)
    name = spec["name"]
    out_hf = hou.node(f"/obj/{name}/OUT_HEIGHTFIELD")
    out_mesh = hou.node(f"/obj/{name}/OUT_TERRAIN_MESH")
    if out_hf is None or out_mesh is None:
        raise RuntimeError(f"Missing OUT_HEIGHTFIELD or OUT_TERRAIN_MESH in {hip_path}")

    hf_geo = out_hf.geometry()
    layer_names = sorted({str(p.attribValue("name")) for p in hf_geo.prims()})
    hf_bbox = hf_geo.boundingBox()

    mesh_geo = out_mesh.geometry()
    mb = mesh_geo.boundingBox()
    mesh_bounds = {
        "x_min_m": round(float(mb.minvec()[0]), 3),
        "x_max_m": round(float(mb.maxvec()[0]), 3),
        "y_min_m": round(float(mb.minvec()[1]), 3),
        "y_max_m": round(float(mb.maxvec()[1]), 3),
        "z_min_m": round(float(mb.minvec()[2]), 3),
        "z_max_m": round(float(mb.maxvec()[2]), 3),
        "span_x_m": round(float(mb.sizevec()[0]), 3),
        "span_y_m": round(float(mb.sizevec()[1]), 3),
        "span_z_m": round(float(mb.sizevec()[2]), 3),
        "points": int(mesh_geo.intrinsicValue("pointcount")),
        "prims": int(mesh_geo.intrinsicValue("primitivecount")),
    }

    usd_info: dict[str, Any] | None = None
    usd_path = spec.get("usd_file")
    if usd_path and Path(usd_path).is_file():
        from pxr import Usd, UsdGeom  # type: ignore[import-not-found]

        st = Usd.Stage.Open(usd_path)
        bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
        root_prim = st.GetPrimAtPath("/World/Terrain")
        if not root_prim.IsValid():
            root_prim = st.GetPseudoRoot()
        rng = bc.ComputeWorldBound(root_prim).ComputeAlignedRange()
        mn, mx = rng.GetMin(), rng.GetMax()
        usd_info = {
            "span_x_m": round(float(mx[0] - mn[0]), 3),
            "span_y_m": round(float(mx[1] - mn[1]), 3),
            "span_z_m": round(float(mx[2] - mn[2]), 3),
            "y_min_m": round(float(mn[1]), 3),
            "y_max_m": round(float(mx[1]), 3),
            "meters_per_unit": float(UsdGeom.GetStageMetersPerUnit(st)),
            "up_axis": str(UsdGeom.GetStageUpAxis(st)),
            "bytes": Path(usd_path).stat().st_size,
        }

    return {
        "layers": layer_names,
        "hf_span_x_m": round(float(hf_bbox.sizevec()[0]), 3),
        "hf_span_z_m": round(float(hf_bbox.sizevec()[2]), 3),
        "mesh": mesh_bounds,
        "usd": usd_info,
    }


def main() -> None:
    mode, spec_file, out_file = sys.argv[1], sys.argv[2], sys.argv[3]
    spec = json.loads(Path(spec_file).read_text(encoding="utf-8"))
    result = build_scene(spec) if mode == "build" else verify_scene(spec)
    Path(out_file).write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
