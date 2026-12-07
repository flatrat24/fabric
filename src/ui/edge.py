"""Backwards-compatible EdgeTabWindow wrapper delegating to IslandModuleWindow."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from ..config import EdgeTabConfig, IslandConfig
from ..services.niri import NiriIntegration
from ..state import TabCoordinator, TimerScheduler
from .module_base import ModuleContext
from .shell import EdgeWidgetModule, IslandModuleWindow


class _CallbackEdgeModule(EdgeWidgetModule):
    """Internal `EdgeWidgetModule` adapter that forwards lifecycle hooks to callables."""
    def __init__(
        self,
        *,
        tab_id: str,
        preview_widget: Gtk.Widget,
        expanded_widget: Gtk.Widget | None,
        arm_provider: Callable[[], tuple[float, float, float] | None] | None,
        expandable: bool,
        scroll_widget: Gtk.ScrolledWindow | None,
        on_scroll_event: Callable[[Gtk.Widget, Gdk.EventScroll], bool] | None,
        on_dynamic_height: Callable[[int], None] | None,
        on_before_preview: Callable[[], None] | None,
        on_before_expand: Callable[[], None] | None,
        on_focus_first: Callable[[], None] | None,
        on_collapse_to_bump: Callable[[], None] | None,
    ):
        self.module_id = tab_id
        self.expandable = expandable and (expanded_widget is not None)
        self._preview_widget = preview_widget
        self._expanded_widget = expanded_widget
        self._arm_provider = arm_provider
        self._scroll_widget = scroll_widget
        self._on_scroll_event = on_scroll_event
        self._on_dynamic_height = on_dynamic_height
        self._on_before_preview = on_before_preview
        self._on_before_expand = on_before_expand
        self._on_focus_first = on_focus_first
        self._on_collapse_to_bump = on_collapse_to_bump

    def build_preview(self, _ctx: ModuleContext) -> Gtk.Widget:
        return self._preview_widget

    def build_expanded(self, _ctx: ModuleContext) -> Gtk.Widget | None:
        return self._expanded_widget

    def get_arm_bounds(self) -> tuple[float, float, float] | None:
        return self._arm_provider() if self._arm_provider is not None else None

    def get_scroll_widget(self) -> Gtk.ScrolledWindow | None:
        return self._scroll_widget

    def on_scroll_event(self, scroll_widget: Gtk.Widget, event: Gdk.EventScroll) -> bool:
        return self._on_scroll_event(scroll_widget, event) if self._on_scroll_event else False

    def on_before_preview(self) -> None:
        if self._on_before_preview is not None:
            self._on_before_preview()

    def on_before_expand(self) -> None:
        if self._on_before_expand is not None:
            self._on_before_expand()

    def on_collapse_to_bump(self) -> None:
        if self._on_collapse_to_bump is not None:
            self._on_collapse_to_bump()

    def on_focus_first(self) -> None:
        if self._on_focus_first is not None:
            self._on_focus_first()

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if self._on_dynamic_height is not None:
            self._on_dynamic_height(safe_available_h)


class EdgeTabWindow(IslandModuleWindow):
    """Compatibility subclass wrapping `IslandModuleWindow` for callback-style edge tabs."""

    def __init__(
        self,
        *,
        tab_id: str,
        config: IslandConfig,
        tab_config: EdgeTabConfig,
        niri: NiriIntegration,
        scheduler: TimerScheduler,
        coordinator: TabCoordinator,
        preview_widget: Gtk.Widget,
        expanded_widget: Gtk.Widget | None = None,
        arm_provider: Callable[[], tuple[float, float, float] | None] | None = None,
        expandable: bool = True,
        scroll_widget: Gtk.ScrolledWindow | None = None,
        on_scroll_event: Callable[[Gtk.Widget, Gdk.EventScroll], bool] | None = None,
        on_dynamic_height: Callable[[int], None] | None = None,
        on_before_preview: Callable[[], None] | None = None,
        on_before_expand: Callable[[], None] | None = None,
        on_focus_first: Callable[[], None] | None = None,
        on_collapse_to_bump: Callable[[], None] | None = None,
    ):
        mod = _CallbackEdgeModule(
            tab_id=tab_id,
            preview_widget=preview_widget,
            expanded_widget=expanded_widget,
            arm_provider=arm_provider,
            expandable=expandable,
            scroll_widget=scroll_widget,
            on_scroll_event=on_scroll_event,
            on_dynamic_height=on_dynamic_height,
            on_before_preview=on_before_preview,
            on_before_expand=on_before_expand,
            on_focus_first=on_focus_first,
            on_collapse_to_bump=on_collapse_to_bump,
        )
        super().__init__(
            module=mod,
            config=config,
            tab_config=tab_config,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
