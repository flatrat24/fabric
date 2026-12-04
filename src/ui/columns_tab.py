"""Top/edge Columns tab module and view built on the unified `UIWindowView` element."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Literal

from fabric.widgets.box import Box

from ..services.niri import ColumnsSnapshot, NiriState
from .elements import UIWindowView
from .module_base import ModuleContext
from .shell import EdgeWidgetModule

if TYPE_CHECKING:
    from ..services.screencopy import WindowPreviewService


class ColumnsPreviewView(Box):
    """Horizontal or vertical column bar (hover previews window; clicking focuses window)."""

    def __init__(
        self,
        *,
        orientation: Literal["h", "v"] = "h",
        edge: str = "top",
        on_focus_window: Callable[[int], None],
        on_layout_changed: Callable[[], None] | None = None,
        is_animating: Callable[[], bool] | None = None,
        preview_service: WindowPreviewService | None = None,
        reduced_motion: bool = False,
        transition_ms: int = 200,
    ):
        super().__init__(
            name="columns-preview-root",
            orientation="v",
            spacing=0,
            h_align="start",
            v_align="start",
        )
        self.bar = UIWindowView(
            orientation=orientation,
            edge=edge,
            bar_align="start",
            on_focus_window=on_focus_window,
            on_layout_changed=on_layout_changed,
            is_animating=is_animating,
            preview_service=preview_service,
            reduced_motion=reduced_motion,
            transition_ms=transition_ms,
            empty_text="no windows",
        )
        self.add(self.bar)

    def has_active_hover(self) -> bool:
        return self.bar._hovered_win_id is not None or self.bar.preview_revealer.get_visible()

    def clear_hover(self) -> None:
        self.bar.clear_hover_preview()

    def refresh(self, snap: ColumnsSnapshot) -> bool:
        return self.bar.refresh(snap)


class ColumnsModule(EdgeWidgetModule):
    """Modular Columns widget populating the shared IslandModuleWindow."""

    module_id = "columns"
    expandable = False

    def __init__(self, *, preview_service: WindowPreviewService | None = None):
        self.view: ColumnsPreviewView | None = None
        self._ctx: ModuleContext | None = None
        self._preview_service = preview_service

    def build_preview(self, ctx: ModuleContext) -> ColumnsPreviewView:
        self._ctx = ctx
        orientation: Literal["h", "v"] = (
            "v" if ctx.tab_config.edge in ("left", "right") else "h"
        )

        def _focus_col_win(window_id: int) -> None:
            ctx.niri.focus_window(window_id)
            if not ctx.is_hovered():
                ctx.dismiss_after_action()

        self.view = ColumnsPreviewView(
            orientation=orientation,
            edge=ctx.tab_config.edge,
            on_focus_window=_focus_col_win,
            on_layout_changed=ctx.schedule_size_sync,
            is_animating=ctx.is_animating,
            preview_service=self._preview_service,
            reduced_motion=ctx.reduced_motion,
            transition_ms=ctx.transition_ms,
        )
        return self.view

    def is_hover_preview_active(self) -> bool:
        return self.view is not None and self.view.has_active_hover()

    def on_collapse_to_bump(self) -> None:
        if self.view is not None:
            self.view.clear_hover()

    def refresh(self, nstate: NiriState) -> bool:
        if self.view is None:
            return False
        return self.view.refresh(nstate.columns_snapshot(nstate.active_output()))
