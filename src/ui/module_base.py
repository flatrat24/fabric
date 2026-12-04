"""Shared module interface and context for unified edge-attached widgets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from ..config import EdgeTabConfig, IslandConfig
from ..services.niri import NiriIntegration
from ..state import EdgeTabStateMachine, IslandStateMachine


@dataclass(frozen=True)
class ModuleContext:
    """Capabilities exposed by the shared IslandModuleWindow to a widget module."""

    config: IslandConfig
    tab_config: EdgeTabConfig
    niri: NiriIntegration
    reduced_motion: bool
    transition_ms: int
    schedule_size_sync: Callable[[], None]
    get_shell_widget: Callable[[], Gtk.Widget]
    show_preview: Callable[[], None]
    open_expanded: Callable[[], None]
    hide_to_bump: Callable[[], None]
    dismiss_after_action: Callable[[], None]
    present_and_focus: Callable[[bool], None]
    is_animating: Callable[[], bool] = lambda: False
    is_hovered: Callable[[], bool] = lambda: False
    is_expanded: Callable[[], bool] = lambda: False


@dataclass(frozen=True)
class ModePresentation:
    """Visual shell parameters requested by a module for the current state snapshot."""

    stack_child: str = "preview"
    expanded: bool = False
    style_classes: tuple[str, ...] = ()
    bottom_radius: float = 14.0
    border_width: float | None = None
    padding: tuple[float, float, float, float] | None = None
    top_click_above_child: bool = False
    keyboard_mode: str | None = None
    enable_1s_tick: bool = False
    clear_focus: bool = False


class WidgetModule:
    """Base contract for any widget module hosted inside `IslandModuleWindow`.

    A module only has to populate its preview, optional expanded body, and
    optional transient views; `IslandModuleWindow` handles layer-shell placement,
    hover/focus hysteresis, animations, Cairo shell rendering, and coordination.
    """

    module_id: str = "widget"
    has_preview: bool = True
    expandable: bool = True
    expand_below_preview: bool = False
    handles_hover_delays: bool = True

    def create_state_machine(
        self,
        *,
        ctx: ModuleContext,
        scheduler: Any,
        coordinator: Any,
        on_change: Callable[[Any], None],
    ) -> IslandStateMachine | EdgeTabStateMachine:
        """Create and register the module's state machine."""
        raise NotImplementedError

    def build_preview(self, ctx: ModuleContext) -> Gtk.Widget | None:
        """Build and return the widget displayed in PREVIEW, or None if expanded-only."""
        if not self.has_preview:
            return None
        raise NotImplementedError

    def build_expanded(self, ctx: ModuleContext) -> Gtk.Widget | None:
        """Build and return the widget revealed in EXPANDED, or None if preview-only."""
        return None

    def build_transients(self, ctx: ModuleContext) -> dict[str, Gtk.Widget]:
        """Return optional named transient views added to `top_stack`."""
        return {}

    def describe_snapshot(
        self,
        snapshot: Any,
        prev_mode: str | None,
    ) -> ModePresentation:
        """Map a state machine snapshot to shell presentation directives."""
        mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
        if mode_val == "bump":
            return ModePresentation(
                stack_child="bump",
                expanded=False,
                style_classes=("bump",),
                bottom_radius=4.0,
                border_width=0.0,
                top_click_above_child=True,
                keyboard_mode="none",
                clear_focus=True,
            )
        if mode_val == "expanded":
            classes: list[str] = ["expanded"]
            if getattr(snapshot, "hovered", False):
                classes.append("hovered")
            if getattr(snapshot, "focused", False):
                classes.append("focused")
            return ModePresentation(
                stack_child="preview" if self.has_preview else "bump",
                expanded=True,
                style_classes=tuple(classes),
                bottom_radius=16.0,
                top_click_above_child=not self.has_preview,
                keyboard_mode="on-demand",
            )
        classes = ("preview", "hovered") if getattr(snapshot, "hovered", False) else ("preview",)
        return ModePresentation(
            stack_child="preview" if self.has_preview else "bump",
            expanded=False,
            style_classes=classes,
            bottom_radius=14.0,
            top_click_above_child=False,
            keyboard_mode="none",
            clear_focus=True,
        )

    def get_arm_bounds(self) -> tuple[float, float, float] | None:
        """Optional `(arm_depth, y_top, y_bot)` in shell coordinates for flyout cutout drawing."""
        return None

    def is_hover_preview_active(self) -> bool:
        """Return True while an internal hover flyout/card is active so shell position stays anchored."""
        return False

    def get_scroll_widget(self) -> Gtk.ScrolledWindow | None:
        """Optional ScrolledWindow forwarded scroll events when expanded."""
        return None

    def on_scroll_event(self, _scroll_widget: Gtk.Widget, _event: Gdk.EventScroll) -> bool:
        return False

    def on_before_preview(self) -> None:
        pass

    def on_before_expand(self) -> None:
        pass

    def on_collapse_to_bump(self) -> None:
        pass

    def on_focus_first(self) -> None:
        pass

    def on_dynamic_height(self, _safe_available_h: int) -> None:
        pass

    def on_apply_constraints(self, _safe_max_w: int, _safe_max_h: int) -> None:
        pass

    def on_tick_1s(self) -> None:
        pass

    def on_top_clicked(self, _event: Gdk.EventButton | None, _mode_value: str) -> bool:
        """Return True if the click was handled by the module."""
        return False

    def on_key_press(self, _event: Gdk.EventKey, _mode_value: str) -> bool:
        """Return True if the key press was handled by the module."""
        return False

    def shutdown(self) -> None:
        pass
