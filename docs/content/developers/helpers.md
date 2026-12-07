+++
title = "Helpers and Shell"
description = "Shell window host, module contract, Cairo helpers, state machines, config, and shared sections."
weight = 5
+++

This page documents the shared window host, module base classes, Cairo helpers, state machines, and configuration helpers.

## Window Host and Module Contract

### `src.ui.shell` ([API](/developers/api/shell/src-ui-shell/) • [pydoc](/pydoc/src.ui.shell.html))

- **`IslandModuleWindow`**: Unified 4-edge `WaylandWindow` host. Renders `WidgetModule` views inside `IslandShellBox` and `SmoothAxisClip`, runs 60 fps animations, manages keyboard focus and hover delays, and forwards input-region masks.
- **`EdgeWidgetModule`**: Convenience `WidgetModule` subclass that wires `EdgeTabStateMachine` into `TabCoordinator`.
- **`GLibTimerScheduler`**: `TimerScheduler` backed by `GLib.timeout_add`.

### `src.ui.module_base` ([API](/developers/api/shell/src-ui-module_base/) • [pydoc](/pydoc/src.ui.module_base.html))

- **`WidgetModule`**: Base class implemented by every widget (`build_preview`, `build_expanded`, `build_transients`, `describe_snapshot`, lifecycle hooks).
- **`ModuleContext`**: Passed to module builders (`config`, `tab_config`, `niri`, `schedule_size_sync()`, `is_animating()`, `is_hovered()`, `is_expanded()`).
- **`ModePresentation`**: Returned by `describe_snapshot` (`stack_child`, `expanded`, `style_classes`, `bottom_radius`, `border_width`, `padding`, `top_click_above_child`, `keyboard_mode`, `enable_1s_tick`, `clear_focus`).

## Cairo Chrome and Animation Helpers

### `src.ui.helpers` ([API](/developers/api/shell/src-ui-helpers/) • [pydoc](/pydoc/src.ui.helpers.html))

- **`IslandShellBox`**: Cairo-drawn shell container supporting `top`, `bottom`, `left`, and `right` attachment with concave flares and optional flyout arm cutouts (`arm_provider`).
- **`SmoothAxisClip`**: Smooth width/height clipping container preventing text reflow during open/close animations.
- **`ConstrainedBox`**: Width-clamping box container.
- Functions: `ease_out_cubic(progress)`, `ease_in_out(progress)`, `lerp(a, b, progress)`, `make_label(...)`, `load_app_icon(app_id, size)`, `clear_box(box)`.

## Shared Sections and Transient Views

### `src.ui.modules` ([API](/developers/api/shell/src-ui-modules/) • [pydoc](/pydoc/src.ui.modules.html))

- **`AudioCardView`**, **`PlayerSectionView`**, **`PlayControlsSectionView`**: Shared media player card and collapsible section.
- **`AudioOutputsSectionView`**: Collapsible PipeWire application stream list.
- **`NotificationsSectionView`** and **`build_notification_card(...)`**: Shared notification cards and list section.
- **`CollapsibleSection`**, **`CollapsibleCardListSection`**: Reusable dropdown section wrappers.

### `src.ui.transient` ([API](/developers/api/shell/src-ui-transient/) • [pydoc](/pydoc/src.ui.transient.html))

- **`BumpView`**: Minimal edge bump widget.
- **`BarOnlyView`**: `UIPopup` + `UILevelBar` for volume and brightness OSD.
- **`MultiNotificationPopupView`**: Stacked notification `UIPopup`.
- **`MusicPopupView`**: Shared MPD/MPRIS `UIPopup`.

### `src.ui.compact` ([API](/developers/api/shell/src-ui-compact/) • [pydoc](/pydoc/src.ui.compact.html))

- **`CompactPill`**: Time, date, and battery pill shown in `center`.

## State, Config, and Completions

- **`src.state`** ([API](/developers/api/core/src-state/) • [pydoc](/pydoc/src.state.html)): `IslandStateMachine`, `EdgeTabStateMachine`, `TabCoordinator`, `IslandMode`, `EdgeTabMode`.
- **`src.config`** ([API](/developers/api/core/src-config/) • [pydoc](/pydoc/src.config.html)): `load_config(path)` and frozen config dataclasses (`IslandConfig`, `EdgeTabConfig`, `CalendarConfig`, `RecordingConfig`).
- **`src.completions`** ([API](/developers/api/core/src-completions/) • [pydoc](/pydoc/src.completions.html)): Completion generators (`generate_completion`, `write_all_completions`) for bash, zsh, fish, and nushell.
