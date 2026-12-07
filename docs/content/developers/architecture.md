+++
title = "Architecture"
description = "Three-layer structure, state machines, 5-tier z-order, and Cairo shell."
weight = 1
+++

Fabric Island splits data providers, state logic, and GTK window rendering into three layers.

{% <mermaid> %}
flowchart LR
    S["Services (src/services/*)"] --> M["State Machines (src/state.py)"]
    M --> W["IslandModuleWindow (src/ui/shell.py)"]
    W --> B["WidgetModule (src/ui/module_base.py)"]
    W --> H["Cairo & Clip Helpers (src/ui/helpers.py)"]
    W --> E["UI Elements (src/ui/elements/*)"]
{% </mermaid> %}

## 1. Shell and Module Lifecycle

Each widget window is an `IslandModuleWindow` ([pydoc](/developers/api/shell/src-ui-shell/)) driven by a `WidgetModule` ([pydoc](/developers/api/shell/src-ui-module_base/)). Edge widgets inherit `EdgeWidgetModule` for standard three-state behavior.

A module implements:

- `build_preview(ctx)`: Return the widget for `PREVIEW` or `COMPACT` mode.
- `build_expanded(ctx)`: Return the widget for `EXPANDED` mode, or `None` when `expandable = False`.
- `build_transients(ctx)`: Return named views for temporary popups (`bar_only`, `notification`, `music`).
- `describe_snapshot(snapshot, prev_mode)`: Return a `ModePresentation` with stack child, padding, corner radius, click handling, keyboard mode, and 1-second tick flag.

`IslandModuleWindow` manages:

- Layer-shell anchoring on `top`, `bottom`, `left`, or `right` screen edges.
- Hover hit-area padding (`hover_padding`), enter/leave debounce timers, and input regions (`_update_input_shape`).
- 60 fps `ease_out_cubic` animation for shell padding, border width, corner radii, and clip bounds.
- Animation interaction locking so rapid transitions do not trigger accidental hover changes.
- Deferred header-click collapse (`_queue_header_collapse`) and pointer re-sync (`_resync_hover`).

## 2. State Machines and Coordination

[`src.state`](/developers/api/core/src-state/) runs pure-Python state logic without GTK dependencies:

- `IslandStateMachine`: Drives `center` across `BUMP`, `COMPACT`, `EXPANDED`, `BAR_ONLY`, `NOTIFICATION_POPUP`, and `MUSIC_POPUP`. When `BAR_ONLY` ends, it restores the saved prior mode.
- `EdgeTabStateMachine`: Drives edge tabs across `BUMP`, `PREVIEW`, and `EXPANDED` with hover delays and focus tracking.
- `TabCoordinator`: Enforces one expanded panel at a time (`notify_expanded`) and assigns 5-tier z-order priority.

| Priority Tier | State | Layer |
| --- | --- | --- |
| `5` (highest) | Hovered preview | `overlay` |
| `4` | Focused expanded | `overlay` |
| `3` | Hovered expanded | `overlay` |
| `2` | Regular expanded | `top` / `overlay` |
| `1` | Normal preview | `top` |
| `0` | Idle bump | `top` |

## 3. Cairo Chrome and Axis Clipping

[`src.ui.helpers`](/developers/api/shell/src-ui-helpers/) draws the outer shell and clips expanding panels:

- `IslandShellBox`: Draws translucent fill (`@shell_opacity@`), edge borders, convex outer corners (`bottom_radius`), and concave flares (`flare_radius`) against the screen edge.
- `SmoothAxisClip`: Gives children their natural cross-axis size while clipping reveal width or height to avoid label reflow flicker.

## 4. Services and D-Bus Entry Point

- [`src.main`](/developers/api/core/src-main/): Parses `fabricctl` commands, loads CSS overrides, registers `org.Fabric.fabric.fabric-island` on the session bus, and builds enabled windows.
- [`src.config`](/developers/api/core/src-config/): Parses JSON config into typed frozen dataclasses (`IslandConfig`, `EdgeTabConfig`, `CalendarConfig`, `RecordingConfig`).
- [`src.services`](/developers/api/services/src-services/): Tracks Niri IPC, PipeWire audio, sysfs backlight/battery, MPRIS, MPD, notifications, calendar `.ics` files, and network/VPN hosts.

See [API Reference (pydoc)](/developers/api/) for full module links.
