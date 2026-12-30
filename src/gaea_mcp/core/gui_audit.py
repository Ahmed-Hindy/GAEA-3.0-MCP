"""Read-only feasibility audit for live open-GUI Gaea 3 control (ROADMAP v3.0).

Inspects installed binaries and URL protocol registration (``gaea://``) on this machine
without launching Gaea, modifying files, or bypassing any licensing boundary.
"""

from __future__ import annotations

import sys
from typing import Any

from ..config import Config, gaea_version, get_config

INSPECTED_BINARIES = (
    "Gaea.exe",
    "Gaea.Protocol.exe",
    "Gaea.Protocol.dll",
    "Gaea.Swarm.exe",
    "Gaea.SwarmHost.exe",
)


def _read_url_protocol() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"gaea\shell\open\command") as key:
            val, _ = winreg.QueryValueEx(key, "")
            return str(val) if val else None
    except OSError:
        return None


def audit_gui_interfaces(
    cfg: Config | None = None,
    swarmhost_probe: str | None = None,
) -> dict[str, Any]:
    """Audit documented Gaea 3 GUI/CLI/protocol interfaces on this machine (read-only).

    Args:
        cfg: Optional config override (defaults to active config).
        swarmhost_probe: Optional live probe status string (e.g. ``"ok"`` or error text).
            When omitted, ``Gaea.SwarmHost.exe`` is reported as ``present_not_probed``
            instead of assuming another machine's license result.
    """
    cfg = cfg or get_config()
    binaries: dict[str, dict[str, Any]] = {}
    for bname in INSPECTED_BINARIES:
        p = cfg.gaea_path / bname
        exists = p.is_file()
        size = p.stat().st_size if exists else 0
        binaries[bname] = {"exists": exists, "bytes": size}

    missing = [name for name, info in binaries.items() if not info["exists"]]
    url_handler = _read_url_protocol()

    has_gui = binaries["Gaea.exe"]["exists"]
    has_proto = binaries["Gaea.Protocol.exe"]["exists"]
    has_swarm = binaries["Gaea.Swarm.exe"]["exists"]
    has_swarmhost = binaries["Gaea.SwarmHost.exe"]["exists"]

    if has_gui or has_proto:
        open_status = "supported_via_cli"
        parts = []
        if has_gui:
            parts.append("Gaea.exe <path> via files open_in_gaea")
        if has_proto:
            parts.append("gaea:// URI via Gaea.Protocol.exe")
        open_detail = "; ".join(parts)
    else:
        open_status = "missing_binary"
        open_detail = "Neither Gaea.exe nor Gaea.Protocol.exe found in gaea_path"

    if not has_swarmhost:
        sh_status = "missing_binary"
        sh_detail = "Gaea.SwarmHost.exe not found in gaea_path"
        sh_line = "SwarmHost: missing binary"
    elif swarmhost_probe is None:
        sh_status = "present_not_probed"
        sh_detail = "Gaea.SwarmHost.exe present; live license probe not run by read-only audit"
        sh_line = "SwarmHost: present (not probed)"
    elif swarmhost_probe.lower() in ("ok", "warm", "running"):
        sh_status = "supported_via_swarmhost"
        sh_detail = "SwarmHost live probe succeeded"
        sh_line = "SwarmHost: warm"
    else:
        sh_status = "license_gated"
        sh_detail = swarmhost_probe
        sh_line = f"SwarmHost: refused ({swarmhost_probe})"

    capabilities: dict[str, dict[str, str]] = {
        "open_terrain_in_gui": {
            "status": open_status,
            "detail": open_detail,
        },
        "read_active_document": {
            "status": "partial_window_title_only",
            "detail": (
                "files open_in_gaea reads open Gaea window titles; "
                "no public IPC/RPC found by static inspection (not tried in an open window)"
            ),
        },
        "selection_camera_sun_sync": {
            "status": "manual_only",
            "detail": "None found by static inspection; not tried in an open window",
        },
        "viewport_capture": {
            "status": "manual_only",
            "detail": (
                "None found by static inspection; use headless preview render3d "
                "(or optional Houdini/Blender export)"
            ),
        },
        "warm_swarmhost_worker": {
            "status": sh_status,
            "detail": sh_detail,
        },
        "headless_swarm_operations": {
            "status": "supported_via_swarm" if has_swarm else "missing_binary",
            "detail": (
                "Build, Statistics, Preflight, Profile, Compare; independent of GUI"
                if has_swarm
                else "Gaea.Swarm.exe not found in gaea_path"
            ),
        },
    }

    return {
        "gaea_version": gaea_version(cfg),
        "gaea_path": str(cfg.gaea_path),
        "binaries": binaries,
        "missing_binaries": missing,
        "url_protocol_handler": url_handler,
        "swarmhost_status": sh_line,
        "capabilities": capabilities,
        "recommendation": (
            "Keep file + headless Swarm as the primary independent architecture. "
            "Mark live active-document, selection/camera/sun sync, and GUI viewport capture as manual-only."
        ),
    }


def format_gui_audit(report: dict[str, Any]) -> list[str]:
    """Format a concise (<= 15 lines) text summary of ``audit_gui_interfaces``."""
    caps = report["capabilities"]
    missing = report.get("missing_binaries") or [
        name for name, info in report.get("binaries", {}).items() if not info.get("exists")
    ]
    bin_line = (
        f"binaries: missing {', '.join(missing)}"
        if missing
        else f"binaries: all {len(report.get('binaries', {}))} present"
    )
    lines = [
        f"v3.0 GUI feasibility audit (Gaea {report['gaea_version']}):",
        bin_line,
        f"protocol gaea://: {report['url_protocol_handler'] or 'not registered'}",
        report["swarmhost_status"],
        *[f"  - {name}: {info['status']} ({info['detail']})" for name, info in caps.items()],
        f"recommendation: {report['recommendation']}",
    ]
    return lines[:15]
