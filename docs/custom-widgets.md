# Building Custom Widgets

Every widget in Fabric Island implements [`WidgetModule`](../src/ui/module_base.py) (or subclasses [`EdgeWidgetModule`](../src/ui/shell.py)) and runs inside [`IslandModuleWindow`](../src/ui/shell.py). You only construct your GTK content widgets and return snapshot presentation metadata—placement, Cairo edge chrome, reveal animations, hover hysteresis, and focus management come built-in.

## Step 1: Create the Module Class

Create `src/ui/my_widget_tab.py`:

```python
from __future__ import annotations

from fabric.widgets.box import Box
from .helpers import make_label
from .module_base import ModuleContext
from .shell import EdgeWidgetModule


class MyWidgetModule(EdgeWidgetModule):
    module_id = "my_widget"
    expandable = True              # False if the widget only has a PREVIEW state
    expand_below_preview = False   # True to expand downward even on left/right edges

    def build_preview(self, ctx: ModuleContext):
        self._ctx = ctx
        self.preview_lbl = make_label("Ready", css_class="panel-title")
        return Box(orientation="h", spacing=6, children=[self.preview_lbl])

    def build_expanded(self, ctx: ModuleContext):
        self.details_lbl = make_label("Expanded details here", css_class="panel-muted")
        return Box(orientation="v", spacing=6, children=[self.details_lbl])

    def on_before_preview(self) -> None:
        # Refresh lightweight data right as preview opens
        pass

    def on_before_expand(self) -> None:
        # Refresh detailed data when user expands
        pass

    def shutdown(self) -> None:
        # Clean up timers, subprocesses, or DBus watchers
        pass
```

### Using `ModuleContext`

`ctx` passed into `build_preview` / `build_expanded` gives your module:
- `ctx.config`: full `IslandConfig`
- `ctx.tab_config`: this widget's `EdgeTabConfig` (`edge`, `anchor`, margins, bump sizes, max bounds, opacity)
- `ctx.niri`: shared `NiriIntegration` instance
- `ctx.schedule_size_sync()`: notify `IslandModuleWindow` after dynamic label or list updates
- `ctx.is_animating()`: `True` while an open/close transition is running (guard hover triggers on sub-elements with this!)
- `ctx.is_hovered()`: `True` while the pointer remains inside the shell (guard `ctx.dismiss_after_action()` with `if not ctx.is_hovered():` for bar widgets that stay open while clicked!)
- `ctx.open_expanded()`, `ctx.show_preview()`, `ctx.hide_to_bump()`: imperative transitions

## Step 2: Customize Snapshot Behavior (Optional)

Override `describe_snapshot(snapshot, prev_mode)` to return a custom `ModePresentation`:
- `top_click_above_child = True`: capture clicks anywhere over the preview content (useful when preview has no inner buttons, allowing one click to expand from preview and one click to collapse back from expanded).
- `enable_1s_tick = True`: receive `on_tick_1s()` callbacks whenever active (not in `BUMP`).
- `keyboard_mode = "on-demand"`: request focus when expanded so Escape / arrow shortcuts work cleanly.

## Step 3: Wire Configuration & Main Entry Point

1. Add default placement/bump settings in [`nix/defaults.nix`](../nix/defaults.nix) and Nix options in [`nix/options.nix`](../nix/options.nix) (`mkTabOptions`).
2. Add the corresponding `EdgeTabConfig` field and JSON parser call in [`src/config.py`](../src/config.py).
3. Register the widget ID and window instantiation inside `VALID_TAB_TARGETS`, `EDGE_TAB_IDS`, `_build_edge_tab`, and `per_shell_opacity_css` in [`src/main.py`](../src/main.py).
4. Add unit tests under [`src/tests/`](../src/tests/) testing bump -> preview -> expanded transitions and widget rendering.
