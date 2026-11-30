# Architecture Overview

Fabric Island separates compositor/desktop state, window chrome/animations, and widget UI into three clean layers so every widget behaves consistently while keeping module code small and focused.

```
services/*  ──▶  state.py (State Machines)  ──▶  ui/shell.py (IslandModuleWindow)
                                                        │
                     ┌──────────────────────────────────┴──────────────────────────────────┐
                     ▼                                                                     ▼
          ui/module_base.py                                                     ui/helpers.py
   (WidgetModule / ModePresentation)                                (IslandShellBox / SmoothAxisClip)
```

## 1. Shell & Module Lifecycle

Each widget window is an instance of [`IslandModuleWindow`](../src/ui/shell.py) parameterized by a [`WidgetModule`](../src/ui/module_base.py) implementation (or [`EdgeWidgetModule`](../src/ui/shell.py) convenience base).

A module only provides:
- `build_preview(ctx)`: widget rendered in `PREVIEW` (or `COMPACT`) mode.
- `build_expanded(ctx)`: optional widget rendered in `EXPANDED` mode (set `expandable = False` for preview-only widgets).
- `build_transients(ctx)`: optional named transient views (e.g., center OSD bar, multi-notification stack, music popup).
- `describe_snapshot(snapshot, prev_mode)`: returns a [`ModePresentation`](../src/ui/module_base.py) describing stack child, border radius, padding, click interception (`top_click_above_child`), keyboard grab mode, and 1-second timer requirements.

`IslandModuleWindow` handles:
- Layer-shell anchoring on any of the four screen edges (`top`, `bottom`, `left`, `right`) with optional vertical below-preview expansion (`expand_below_preview = True`).
- Hover hit-area padding (`hover_padding`), enter/leave debounce timers, and input-region updates (`_update_input_shape`).
- Animation interaction locking: while opening/closing transitions are active, accidental hover transitions inside expanded panels are blocked while bump/preview clicks remain responsive.
- Clicking the top preview area while `EXPANDED` sends expandable widgets (`center`, `services`, `calendar`) smoothly back to `PREVIEW`.
- Header-click collapse: the `EXPANDED` → `PREVIEW` transition is deferred out of the `button-press-event` handler (`_queue_header_collapse`), skips `on_before_preview()` because module data is already live, forces a layout/paint pass (`_flush_layout`), and re-syncs hover from the real pointer position after the animation (`_resync_hover`). Enter/leave events are not delivered for a stationary pointer when the shell resizes beneath it, so hover state must never be assumed to self-correct.
- Rebuilding constraints on monitor changes via `on_apply_constraints` and `on_dynamic_height`.

## 2. State Machines & Coordination

[`src/state.py`](../src/state.py) defines pure-Python state machines decoupled from GTK:

- [`IslandStateMachine`](../src/state.py): drives `center` through `BUMP`, `COMPACT`, `EXPANDED`, `BAR_ONLY`, `NOTIFICATION_POPUP`, and `MUSIC_POPUP`, preserving interruption return targets (e.g., volume OSD over compact returns to compact).
- [`EdgeTabStateMachine`](../src/state.py): drives edge widgets through `BUMP`, `PREVIEW`, and `EXPANDED` with pinned focus handling, outside-click/Escape dismissal, and hover hysteresis.
- [`TabCoordinator`](../src/state.py): enforces single-expanded mutual exclusion (`notify_expanded`) across all widgets and allows dismissing non-expanded previews without disturbing unrelated state.

## 3. Cairo Shell & Axis Animations

[`src/ui/helpers.py`](../src/ui/helpers.py) renders unified shell chrome cleanly across all four edges:

- [`IslandShellBox`](../src/ui/helpers.py): draws the translucent background (`@shell_opacity@`), edge border, convex outer corners (`bottom_radius`), and concave corner flares (`flare_radius`) where the panel meets the attached monitor edge (`_draw_top`, `_draw_bottom`, `_draw_left`, `_draw_right`), plus optional arm bounds (`arm_provider`) for the workspaces flyout.
- [`SmoothAxisClip`](../src/ui/helpers.py): allocates children their natural cross-axis size while smoothly clipping width or height during reveal/collapse, eliminating label reflow flicker during animations.
- Animations share `ease_out_cubic` timing curves across border width, shell padding, corner radii, revealer transitions, and stack crossfades.

## 4. Services Layer (`src/services/`)

- [`niri.py`](../src/services/niri.py): event stream client (`niri msg -j event-stream`) tracking outputs, workspaces, column grouping, floating windows, active window focus restoration, and workspace/window switching.
- [`calendar.py`](../src/services/calendar.py): `.ics` loader powered by `icalendar` and `recurring-ical-events`, `Gio.FileMonitor` watching, Monday-aligned multi-week grid bounds, upcoming event indexing, and `khal`-compatible category color resolution (`dark green`, `base02`, `#rrggbb`).
- [`services.py`](../src/services/services.py): hardware & network monitor (`NetworkManager`, `BlueZ`, `systemd-resolved`, Tailscale/WireGuard, and remote WireGuard ping checks with automatic `exclude_self_host` filtering).
- [`notifications.py`](../src/services/notifications.py): session-only D-Bus `org.freedesktop.Notifications` daemon/monitor with history limit, dismissal/restore ring, and desktop entry launch helpers.
- [`mpris.py`](../src/services/mpris.py), [`mpd.py`](../src/services/mpd.py), [`audio.py`](../src/services/audio.py), [`battery.py`](../src/services/battery.py), [`feedback.py`](../src/services/feedback.py): media playback, per-application PipeWire/PulseAudio output streams, power state, and the volume/brightness feedback watchers behind the level bar.

## 5. Module Map

- `src/main.py`: CLI parser, runtime CSS overrides, D-Bus control server (`org.Fabric.fabric`), single-instance guard, and widget instantiation.
- `src/config.py`: dataclasses, clamping validators, theme color parsing, and `load_config`.
- `src/ui/center_module.py` / `src/ui/island.py`: Center Dynamic Island module & collapsible Play Controls / Notifications / Audio Outputs sections.
- `src/ui/columns_tab.py` / `src/ui/window_bar.py`: Top-left columns overview bar.
- `src/ui/workspaces_tab.py`: Left-edge workspaces indicator and window flyout.
- `src/ui/services_tab.py`: Top-right system services strip and detail cards.
- `src/ui/calendar_tab.py`: Right-edge calendar preview header, Monday-start scrollable calendar grid, and event list.
