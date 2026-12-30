"""Native Gaea 3 ``.macro`` archive safety validation and metadata inspection.

Validates native ``.macro`` ZIP archives (zip-slip paths, member cap, ``metadata.json`` size
and schema, nonempty ``data.bin``, ``DependentMacros`` resolution against Gaea's
``Data\\Macros`` folder, and ``GaeaVersion`` compatibility against the installed Gaea build).
Native ``Macro`` node instantiation is intentionally kept out until verified against a real
Gaea-exported ``.macro`` and reference ``.terrain``.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

from ..config import Config, gaea_version, get_config

MAX_META_BYTES = 1_000_000
MAX_ARCHIVE_MEMBERS = 64

# Real fields declared by Gaea's MacroMetadata class (no speculative Ports/Variables).
MACRO_METADATA_FIELDS = (
    "id",
    "name",
    "author",
    "url",
    "version",
    "source",
    "gaeaversion",
    "description",
    "searchstring",
)


def _macro_dirs(cfg: Config) -> list[Path]:
    return [cfg.workspace / "macros", cfg.gaea_path / "Data" / "Macros"]


def _is_unsafe_zip_member(name: str) -> bool:
    clean = name.replace("\\", "/")
    if clean.startswith("/") or ":" in clean:
        return True
    return ".." in clean.split("/")


def _parse_version_tuple(raw: str | None) -> tuple[int, ...] | None:
    if not raw:
        return None
    parts = re.findall(r"\d+", str(raw))
    if not parts:
        return None
    return tuple(int(p) for p in parts[:4])


def _is_version_compatible(required: str | None, installed: str | None) -> bool | None:
    req = _parse_version_tuple(required)
    inst = _parse_version_tuple(installed)
    if req is None or inst is None:
        return None
    max_len = max(len(req), len(inst))
    req_pad = req + (0,) * (max_len - len(req))
    inst_pad = inst + (0,) * (max_len - len(inst))
    return req_pad <= inst_pad


def validate_native_macro(path: Path, cfg: Config | None = None) -> dict[str, Any]:
    """Validate a native Gaea ``.macro`` ZIP archive and check dependencies and GaeaVersion."""
    cfg = cfg or get_config()
    errors: list[str] = []
    warnings: list[str] = []
    info: dict[str, Any] = {
        "file": path.name,
        "path": str(path),
        "kind": "native",
        "size": path.stat().st_size if path.is_file() else 0,
        "dependencies": [],
        "missing_dependencies": [],
        "in_gaea_folder": False,
        "version_compatible": None,
        "warnings": warnings,
        "errors": errors,
        "valid": False,
    }
    if not path.is_file():
        errors.append(f"macro file not found: {path}")
        return info

    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > MAX_ARCHIVE_MEMBERS:
                errors.append(f"too many archive members ({len(members)} > {MAX_ARCHIVE_MEMBERS})")
                return info
            for entry in members:
                if _is_unsafe_zip_member(entry.filename):
                    errors.append(f"unsafe archive member path: {entry.filename!r}")
                    return info
            meta_entries = [m for m in members if m.filename.casefold() == "metadata.json"]
            bin_entries = [m for m in members if m.filename.casefold() == "data.bin"]
            if len(meta_entries) != 1 or meta_entries[0].file_size > MAX_META_BYTES:
                errors.append("expected one metadata.json up to 1 MB")
                return info
            if len(bin_entries) != 1 or bin_entries[0].file_size <= 0:
                errors.append("expected one nonempty data.bin")
            meta = json.loads(archive.read(meta_entries[0]).decode("utf-8-sig"))
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, KeyError, RecursionError) as exc:
        errors.append(f"not a valid zip with metadata.json ({exc})")
        return info

    if not isinstance(meta, dict):
        errors.append("metadata.json must be a JSON object")
        return info

    lower = {str(k).lower(): v for k, v in meta.items()}
    deps = lower.get("dependentmacros") or []
    if isinstance(deps, dict):
        deps = deps.get("$values", [])
    if isinstance(deps, list) and all(isinstance(d, str) for d in deps):
        info["dependencies"] = list(deps)
    else:
        errors.append("invalid DependentMacros")

    for key in MACRO_METADATA_FIELDS:
        if isinstance(lower.get(key), str | int | float):
            info[key] = lower[key]
    if "version" in info:
        info["version"] = str(info["version"])

    if not info.get("id") or not info.get("name"):
        errors.append("expected Id and Name in metadata.json")

    installed_ver = gaea_version(cfg)
    req_ver = str(info["gaeaversion"]) if "gaeaversion" in info else None
    compat = _is_version_compatible(req_ver, installed_ver)
    info["version_compatible"] = compat
    if compat is False:
        warnings.append(f"macro targets Gaea {req_ver}, newer than installed {installed_ver}")

    gaea_macro_dir = _macro_dirs(cfg)[1]
    info["in_gaea_folder"] = (
        gaea_macro_dir.is_dir() and path.resolve().parent == gaea_macro_dir.resolve()
    )
    installed_ids: set[str] = set()
    if gaea_macro_dir.is_dir():
        for item in gaea_macro_dir.glob("*.macro"):
            if item.resolve() == path.resolve():
                if info.get("id"):
                    installed_ids.add(str(info["id"]))
                continue
            try:
                with zipfile.ZipFile(item) as zf:
                    m_list = [e for e in zf.infolist() if e.filename.casefold() == "metadata.json"]
                    if len(m_list) == 1 and m_list[0].file_size <= MAX_META_BYTES:
                        m_obj = json.loads(zf.read(m_list[0]).decode("utf-8-sig"))
                        if not isinstance(m_obj, dict):
                            continue
                        mid = next((v for k, v in m_obj.items() if str(k).lower() == "id"), None)
                        if isinstance(mid, str) and mid:
                            installed_ids.add(mid)
            except (OSError, ValueError, zipfile.BadZipFile):
                continue

    missing_deps = [d for d in info["dependencies"] if d not in installed_ids]
    info["missing_dependencies"] = missing_deps
    info["valid"] = not errors
    if errors:
        info["note"] = "; ".join(errors)
    return info
