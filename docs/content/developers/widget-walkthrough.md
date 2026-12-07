+++
title = "Widget Walkthrough (Audio/Visual)"
description = "Build a complete edge widget step by step using audio-visual as the example."
weight = 2
+++

This guide explains how to build a Fabric Island widget. Every step points to the real implementation of the `audio-visual` widget in [`src.ui.audio_visual_tab`](/developers/api/widgets/src-ui-audio_visual_tab/).

## Step 1: Subclass `EdgeWidgetModule`

Create `src/ui/audio_visual_tab.py` and subclass `EdgeWidgetModule`:

```python
from .module_base import ModePresentation, ModuleContext
from .shell import EdgeWidgetModule

class AudioVisualModule(EdgeWidgetModule):
    module_id = "audio-visual"
    expandable = True
    expand_below_preview = True
```

- `module_id`: Matches the config key, CSS shell ID (`#audio-visual-shell`), and `fabricctl` target name.
- `expandable = True`: Enables the `EXPANDED` panel state.
- `expand_below_preview = True`: Opens the expanded panel below the preview header on any edge.

## Step 2: Build the Preview View

Implement `build_preview(ctx)` to return the top-most widget visible in both `PREVIEW` and `EXPANDED` modes.

In `audio-visual`, `AudioVisualPreviewView` shows:

1. `summary_row`: A `UIPill` count badge and a `UIText` label listing active audio streams.
2. `system_controls`: `SystemControlsView` with brightness and volume `UISlider` rows, hidden until `set_expanded(True)` runs.

```python
def build_preview(self, ctx: ModuleContext) -> Gtk.Widget:
    self._ctx = ctx
    self._ensure_system_controls()
    self.preview_view = AudioVisualPreviewView(
        max_width=ctx.tab_config.max_preview_width,
        system_controls=self.system_controls_view,
    )
    self.refresh_preview()
    return self.preview_view
```

## Step 3: Build the Expanded Body

Implement `build_expanded(ctx)` to return the panel revealed under the preview header.

`AudioVisualModule.build_expanded` creates three collapsible sections separated by `UIDivider` lines:

- `PlayControlsSectionView`: MPRIS and MPD track cards, controls, seek bar, and player volume.
- `AudioOutputsSectionView`: Scrollable list of per-app PipeWire output streams.
- `VisualDisplaySectionView`: Niri display output list and `wl-screenrec` recording cards.

Each section reads its initial open state from `ctx.config.audio_visual_sections` and calls `self._on_section_collapsed_changed` when toggled so the window resizes smoothly.

## Step 4: Customize `describe_snapshot`

Override `describe_snapshot(snapshot, prev_mode)` to update preview visibility, click capture, and 1-second timer polling:

```python
def describe_snapshot(self, snapshot: Any, prev_mode: str | None) -> ModePresentation:
    pres = super().describe_snapshot(snapshot, prev_mode)
    mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
    is_expanded = mode_val == "expanded"
    if self.preview_view is not None:
        self.preview_view.set_expanded(is_expanded)
    return ModePresentation(
        stack_child=pres.stack_child,
        expanded=pres.expanded,
        style_classes=pres.style_classes,
        bottom_radius=pres.bottom_radius,
        border_width=pres.border_width,
        padding=pres.padding,
        top_click_above_child=(not is_expanded),
        keyboard_mode=pres.keyboard_mode,
        enable_1s_tick=is_expanded,
        clear_focus=pres.clear_focus,
    )
```

- `top_click_above_child=(not is_expanded)`: In `PREVIEW`, a single click anywhere expands the panel. In `EXPANDED`, clicks reach sliders inside `SystemControlsView`, while blank-area clicks collapse back to `PREVIEW`.
- `enable_1s_tick=is_expanded`: Runs `on_tick_1s()` every second only while expanded, updating playback elapsed bars and active streams.

## Step 5: Implement Lifecycle Hooks

`IslandModuleWindow` invokes these optional hooks on `AudioVisualModule`:

- `on_before_preview()`: Calls `audio_outputs_service.refresh_active()` and `refresh_preview()`.
- `on_before_expand()`: Refreshes audio streams, Niri display outputs, and all expanded sections (`sync_sections()`).
- `on_tick_1s()`: Polls active playback positions and refreshes stream cards.
- `on_apply_constraints(safe_max_w, safe_max_h)`: Updates max widths on cards and scrollable lists when the active monitor changes.
- `on_dynamic_height(safe_available_h)`: Bounds `audio_outputs_view.scroll` height inside the monitor workarea.
- `on_focus_first()`: Moves keyboard focus to the first active play or record button.
- `shutdown()`: Cancels timers inside `visual_display_view` and `display_service`.

## Step 6: Wire Config, CLI, and Nix Options

To register a new widget across the repository:

1. **Defaults**: Add placement defaults in `nix/defaults.nix`.
2. **Nix Options**: Add `mkTabOptions` and section options in `nix/options.nix` and serialize them in `nix/fabric.nix`.
3. **Python Config**: Add default helper and field parsing in `src/config.py`.
4. **Main Window**: Add the widget ID to `VALID_TAB_TARGETS`, `EDGE_TAB_IDS`, and `EXPANDABLE_TAB_IDS` in `src/main.py`, construct `IslandModuleWindow(...)`, and add per-shell opacity CSS.
5. **Shell Completions**: Keep `src/completions.py` descriptions synchronized with `src/main.py`.
6. **Styling**: Add widget CSS rules to `src/style.css.in`.

## Step 7: Add Unit Tests

Add tests in `src/tests/test_ui.py` and `src/tests/test_config.py` covering:

- Config defaults and custom overrides.
- Preview-to-expanded transitions and header-click collapse.
- Dynamic width/height constraints and service callbacks.

Run the suite before committing:

```bash
nix develop -c python3 -m unittest discover -s src/tests -v
```
