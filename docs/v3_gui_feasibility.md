# Gaea 3.0 Open-GUI Control — Feasibility Audit

Static binary and protocol inspection against **QuadSpinner Gaea 3.0.0.3000** on Windows 11.
Live open-window trials (active document, selection, camera, sun, and GUI viewport capture on a
throwaway scene) have **not yet been run** and are noted explicitly below.

## Interfaces Inspected (Read-Only)

1. **`Gaea.Protocol.exe` / `Gaea.Protocol.dll`** (`HKCR\gaea\shell\open\command`)
   - Contains `QuadSpinner.Gaea.Protocol.Program` (5 methods: `Main`, `IsValidUri`, `WriteRequest`,
     `IsGaeaRunning`, `EnsureGaeaRunning`) and `ProtocolConstants`.
   - Acts strictly as a URL-scheme forwarder (`gaea://`) that ensures `Gaea.exe` is running and writes
     a URI request. No query/response RPC, active-document reader, camera/sun setter, or viewport
     capture endpoint was found by static inspection.
2. **`Gaea.SwarmHost.exe`**
   - Official hosted daemon protocol prints `"Primary instance running."` on stdout when licensed.
   - License behavior varies by edition:
     - **Gaea 3.0.0.3000 Professional:** starts normally (`"Primary instance running."`, ~2.1 s).
     - **Gaea 3.0.0.3000 Enterprise Floating (`G3F`):** exits immediately with
       `ERROR! Failed to initialize SwarmHost: License is not valid.`.
   - The read-only audit reports `present_not_probed` unless a live probe result is supplied.
3. **`Gaea.Swarm.exe`**
   - Supports headless `--Operation`: `Build`, `Statistics`, `Preflight`, `Profile`, and `Compare`.
   - Completely independent of the Gaea GUI window.
4. **Window-title check (`files open_in_gaea`)**
   - Reads open Gaea window titles to detect whether a specific terrain is already open. That provides
     a partial check of the active document name, though not live graph/node state.

## Capability Matrix

| Capability | Status | Evidence / Recommended Path |
|---|---|---|
| `open_terrain_in_gui` | `supported_via_cli` (when binary present) | `Gaea.exe <path>` via `files open_in_gaea`, plus `gaea://` URI via `Gaea.Protocol.exe` |
| `read_active_document` | `partial_window_title_only` | `files open_in_gaea` reads window titles; no public IPC/RPC found by static inspection (not tried in an open window) |
| `selection_camera_sun_sync` | `manual_only` | None found by static inspection; not tried in an open window |
| `viewport_capture` | `manual_only` | None found by static inspection; use headless `preview render3d` (or optional Houdini/Blender export; Karma XPU `lookdev` requires Houdini) |
| `warm_swarmhost_worker` | `present_not_probed` (edition-dependent) | Works on Professional; rejects `G3F` floating license |
| `headless_swarm_operations` | `supported_via_swarm` (when binary present) | `Build`, `Statistics`, `Preflight`, `Profile`, `Compare` |

## Recommendation

Keep the **file + headless Swarm** architecture primary and independent of the open GUI window.
Surface live active-document editing, `selection_camera_sun_sync`, and GUI `viewport_capture` clearly
as `manual_only` until a documented live-session API is available and verified in an open window.
