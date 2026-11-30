"""Top-left Columns tab module and view built on the shared WindowColumnsBar component."""

from __future__ import annotations

from typing import Callable

from fabric.widgets.box import Box

from ..services.niri import ColumnsSnapshot, NiriState
from .module_base import ModuleContext
from .shell import EdgeWidgetModule
from .window_bar import WindowColumnsBar


class ColumnsPreviewView(Box):
    """Horizontal column bar (hover previews window; clicking focuses window)."""

    def __init__(
        self,
        *,
        on_focus_window: Callable[[int], None],
        on_layout_changed: Callable[[], None] | None = None,
        is_animating: Callable[[], bool] | None = None,
        reduced_motion: bool = False,
        transition_ms: int = 200,
    ):
        super().__init__(name="columns-preview-root", orientation="v", spacing=0)
        self.bar = WindowColumnsBar(
            on_focus_window=on_focus_window,
            on_layout_changed=on_layout_changed,
            is_animating=is_animating,
            reduced_motion=reduced_motion,
            transition_ms=transition_ms,
            empty_text="No windows",
        )
        self.add(self.bar)

    def clear_hover(self) -> None:
        self.bar.clear_hover_preview()

    def refresh(self, snap: ColumnsSnapshot) -> bool:
        return self.bar.refresh(snap)


class ColumnsModule(EdgeWidgetModule):
    """Modular Columns widget populating the shared IslandModuleWindow."""

    module_id = "columns"
    expandable = False

    def __init__(self):
        self.view: ColumnsPreviewView | None = None
        self._ctx: ModuleContext | None = None

    def build_preview(self, ctx: ModuleContext) -> ColumnsPreviewView:
        self._ctx = ctx

        def _focus_col_win(window_id: int) -> None:
            ctx.niri.focus_window(window_id)
            if not ctx.is_hovered():
                ctx.dismiss_after_action()

        self.view = ColumnsPreviewView(
            on_focus_window=_focus_col_win,
            on_layout_changed=ctx.schedule_size_sync,
            is_animating=ctx.is_animating,
            reduced_motion=ctx.reduced_motion,
            transition_ms=ctx.transition_ms,
        )
        return self.view

    def on_collapse_to_bump(self) -> None:
        if self.view is not None:
            self.view.clear_hover()

    def refresh(self, nstate: NiriState) -> bool:
        if self.view is None:
            return False
        return self.view.refresh(nstate.columns_snapshot(nstate.active_output()))
