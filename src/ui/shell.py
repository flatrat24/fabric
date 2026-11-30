"""Unified layer-shell window, animation engine, and module host for all Fabric widgets."""

from __future__ import annotations

from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox
from fabric.widgets.revealer import Revealer
from fabric.widgets.stack import Stack
from fabric.widgets.wayland import WaylandWindow

from ..config import EdgeTabConfig, IslandConfig
from ..services.niri import NiriIntegration
from ..state import (
    EdgeTabMode,
    EdgeTabStateMachine,
    IslandMode,
    TabCoordinator,
    TimerScheduler,
)
from .helpers import (
    ConstrainedBox,
    IslandShellBox,
    SmoothAxisClip,
    ease_out_cubic,
    lerp,
)
from .module_base import ModePresentation, ModuleContext, WidgetModule

ALL_SHELL_CLASSES = (
    "bump",
    "compact",
    "preview",
    "expanded",
    "bar-only",
    "temp-music",
    "temp-notification",
    "temp-notification-critical",
    "hovered",
)


class GLibTimerScheduler(TimerScheduler):
    """GLib main-loop backed one-shot timer scheduler."""

    def schedule(self, delay_seconds: float, callback: Callable[[], Any]) -> int:
        ms = max(50, int(round(delay_seconds * 1000)))
        return GLib.timeout_add(ms, lambda: (callback(), False)[1])

    def cancel(self, timer_id: int) -> None:
        try:
            GLib.source_remove(timer_id)
        except Exception:
            pass


def _anchor_tokens(anchor: str, edge: str) -> set[str]:
    tokens = {tok.strip().lower() for tok in (anchor or "").split() if tok.strip()}
    valid = {"top", "bottom", "left", "right"}
    filtered = tokens & valid
    if edge in valid and edge not in filtered:
        filtered.add(edge)
    return filtered or {edge}


def _edge_shell_orientation(edge: str) -> str:
    return "h" if edge in ("left", "right") else "v"


def _edge_revealer_transition(edge: str, reduced_motion: bool) -> str:
    if reduced_motion:
        return "none"
    return {
        "top": "slide-down",
        "bottom": "slide-up",
        "left": "slide-right",
        "right": "slide-left",
    }.get(edge, "slide-down")


def _edge_cross_axis(edge: str) -> str:
    return "height" if edge in ("left", "right") else "width"


def _edge_cross_align(edge: str, tokens: set[str]) -> str:
    if edge in ("left", "right"):
        if "top" in tokens and "bottom" not in tokens:
            return "start"
        if "bottom" in tokens and "top" not in tokens:
            return "end"
        return "center"
    if "left" in tokens and "right" not in tokens:
        return "start"
    if "right" in tokens and "left" not in tokens:
        return "end"
    return "center"


def _shell_alignments(edge: str, tokens: set[str]) -> tuple[str, str]:
    if edge == "left":
        v = "start" if ("top" in tokens and "bottom" not in tokens) else ("end" if ("bottom" in tokens and "top" not in tokens) else "center")
        return "start", v
    if edge == "right":
        v = "start" if ("top" in tokens and "bottom" not in tokens) else ("end" if ("bottom" in tokens and "top" not in tokens) else "center")
        return "end", v
    if edge == "bottom":
        h = "start" if ("left" in tokens and "right" not in tokens) else ("end" if ("right" in tokens and "left" not in tokens) else "center")
        return h, "end"
    h = "start" if ("left" in tokens and "right" not in tokens) else ("end" if ("right" in tokens and "left" not in tokens) else "center")
    return h, "start"


def _panel_cross_align(panel_orientation: str, tokens: set[str]) -> str:
    if panel_orientation == "h":
        if "top" in tokens and "bottom" not in tokens:
            return "start"
        if "bottom" in tokens and "top" not in tokens:
            return "end"
        return "center"
    if "left" in tokens and "right" not in tokens:
        return "start"
    if "right" in tokens and "left" not in tokens:
        return "end"
    return "center"


class IslandModuleWindow(WaylandWindow):
    """Shared 4-edge layer-shell window and animation host for all modular widgets."""

    def __init__(
        self,
        *,
        module: WidgetModule,
        config: IslandConfig,
        tab_config: EdgeTabConfig,
        niri: NiriIntegration | None = None,
        scheduler: TimerScheduler | None = None,
        coordinator: TabCoordinator | None = None,
    ):
        self.module = module
        self.tab_id = module.module_id
        self.config = config
        self.tab_config = tab_config
        self._edge = tab_config.edge if tab_config.edge in ("top", "bottom", "left", "right") else "top"
        self._anchor_tokens = _anchor_tokens(tab_config.anchor, self._edge)
        self._expand_below_preview = bool(getattr(module, "expand_below_preview", False))
        self._panel_orientation = (
            "v" if (self._expand_below_preview or self._edge in ("top", "bottom")) else "h"
        )
        self._reduced_motion = self._resolve_reduced_motion(config)
        self._transition_ms = 0 if self._reduced_motion else config.transition_ms

        self._owns_niri = niri is None
        self.niri = niri or NiriIntegration()
        self.scheduler = scheduler or GLibTimerScheduler()
        self.coordinator = coordinator or TabCoordinator()

        super().__init__(
            name=f"fabric-{self.tab_id}-window",
            layer="top",
            anchor=" ".join(sorted(self._anchor_tokens)),
            exclusivity="none",
            keyboard_mode="none",
            margin=self._format_margin(hp=tab_config.hover_padding),
            visible=False,
            all_visible=False,
        )
        self.get_style_context().add_class("fabric-widget-window")

        self._hover_timer_id: int | None = None
        self._leave_timer_id: int | None = None
        self._leave_verify_id: int | None = None
        self._header_collapse_id: int | None = None
        self._hover_resync_id: int | None = None
        self._tick_cb_id: int | None = None
        self._anim_fallback_id: int | None = None
        self._last_tick_us: int = 0
        self._size_idle_id: int | None = None
        self._style_start_us: int = 0
        self._style_end_us: int = 0
        self._size_end_us: int = 0
        self._hard_cap_us: int = 0
        self._applied_border: float = 0.0
        self._anim_from_border: float = 0.0
        self._anim_to_border: float = 0.0
        self._applied_padding: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._anim_from_padding: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._anim_to_padding: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._applied_radii: tuple[float, float] = (6.0, 4.0)
        self._anim_from_radii: tuple[float, float] = self._applied_radii
        self._anim_to_radii: tuple[float, float] = self._applied_radii
        self._applied_hp: float = float(tab_config.hover_padding)
        self._anim_from_hp: float = self._applied_hp
        self._anim_to_hp: float = self._applied_hp
        self._applied_hp_int: int = -1
        self._anim_from_expand_cross: float | None = None
        self._anim_to_expand_cross: float | None = None
        self._applied_expand_cross: int | None = None
        self._last_window_size: tuple[int, int] = (0, 0)
        self._last_mode: str | None = None
        self._tick_1s_id: int | None = None
        self._current_monitor: Gdk.Monitor | None = None
        self._surface_hovered: bool = False
        self._safe_max_w: int = tab_config.max_expanded_width
        self._safe_max_h: int = tab_config.max_expanded_height
        self._anim_interaction_locked: bool = False
        self._desired_top_above_child: bool = True

        self._ctx = ModuleContext(
            config=config,
            tab_config=tab_config,
            niri=self.niri,
            reduced_motion=self._reduced_motion,
            transition_ms=self._transition_ms,
            schedule_size_sync=self.schedule_size_sync,
            get_shell_widget=lambda: self.shell,
            show_preview=self.show_preview_from_action,
            open_expanded=self.open_expanded_from_action,
            hide_to_bump=self.hide_to_bump,
            dismiss_after_action=self.dismiss_after_action,
            present_and_focus=self._present_and_focus,
            is_animating=lambda: self._anim_interaction_locked,
            is_hovered=lambda: bool(getattr(self.state, "hovered", False)),
        )

        self.state = self.module.create_state_machine(
            ctx=self._ctx,
            scheduler=self.scheduler,
            coordinator=self.coordinator,
            on_change=self._render_snapshot,
        )

        # Build module-supplied widgets
        self.preview_widget = self.module.build_preview(self._ctx)
        self.expanded_widget = self.module.build_expanded(self._ctx) if self.module.expandable else None
        self._expandable = bool(self.module.expandable and self.expanded_widget is not None)
        self.transient_widgets = self.module.build_transients(self._ctx)

        # Bump view (sized by tab_config)
        self.bump_view = Gtk.Box()
        self.bump_view.set_name(f"{self.tab_id}-bump-view")
        self.bump_view.get_style_context().add_class("widget-bump-view")
        self.bump_view.set_size_request(tab_config.bump_width, tab_config.bump_height)

        preview_max_w = (
            tab_config.max_expanded_width if not self._expandable else tab_config.max_preview_width
        )
        self.preview_box = ConstrainedBox(
            name=f"{self.tab_id}-preview",
            orientation="v",
            max_width=preview_max_w,
            children=[self.preview_widget],
        )

        self.top_stack = Stack(
            transition_type="none" if self._reduced_motion else "crossfade",
            transition_duration=self._transition_ms,
            interpolate_size=not self._reduced_motion,
        )
        self.top_stack.set_hhomogeneous(False)
        self.top_stack.set_vhomogeneous(False)
        self.top_stack.add_named(self.bump_view, "bump")
        self.top_stack.add_named(self.preview_box, "preview")
        for tname, twidget in self.transient_widgets.items():
            self.top_stack.add_named(twidget, tname)
        self.top_stack.set_visible_child_name("bump")

        self.top_click_box = EventBox(
            events=["enter-notify", "leave-notify", "button-press"],
            child=self.top_stack,
        )
        self.top_click_box.set_visible_window(False)
        self.top_click_box.set_above_child(True)
        self.top_click_box.connect("enter-notify-event", self._on_enter)
        self.top_click_box.connect("leave-notify-event", self._on_leave)
        self.top_click_box.connect("button-press-event", self._on_top_click)

        shell_orientation = self._panel_orientation
        shell_children: list[Gtk.Widget] = [self.top_click_box]
        self.expanded_box: ConstrainedBox | None = None
        self.expanded_revealer: Revealer | None = None
        self.expanded_clip: SmoothAxisClip | None = None
        self.expanded_shield: EventBox | None = None

        if self._expandable and self.expanded_widget is not None:
            exp_max_w = (
                config.expanded_content_width(tab_config.max_expanded_width)
                if self.tab_id == "center"
                else tab_config.max_expanded_width
            )
            divider_edge = (
                "top"
                if (self._expand_below_preview and self._edge in ("left", "right"))
                else self._edge
            )
            revealer_edge = divider_edge
            cross_axis = "height" if shell_orientation == "h" else "width"
            cross_align = _panel_cross_align(shell_orientation, self._anchor_tokens)

            self.expanded_box = ConstrainedBox(
                name=f"{self.tab_id}-expanded",
                orientation="v",
                spacing=6 if self.tab_id == "center" else 0,
                max_width=exp_max_w,
                children=[self.expanded_widget],
            )
            self.expanded_box.get_style_context().add_class("widget-expanded-panel")
            self.expanded_box.get_style_context().add_class(f"edge-{divider_edge}")
            self.expanded_box.set_no_show_all(True)

            self.expanded_revealer = Revealer(
                transition_type=_edge_revealer_transition(revealer_edge, self._reduced_motion),
                transition_duration=self._transition_ms,
                child_revealed=False,
                child=self.expanded_box,
            )
            self.expanded_revealer.set_no_show_all(True)
            self.expanded_revealer.connect("notify::child-revealed", self._on_revealer_settled)

            self.expanded_clip = SmoothAxisClip(
                self.expanded_revealer,
                axis=cross_axis,
                align=cross_align,
            )
            self.expanded_clip.set_no_show_all(True)

            self.expanded_shield = EventBox(
                events=["enter-notify", "leave-notify", "button-press"],
                child=self.expanded_clip,
            )
            self.expanded_shield.set_visible_window(False)
            self.expanded_shield.set_above_child(False)
            self.expanded_shield.set_no_show_all(True)

            if self._edge == "bottom" or (self._edge == "right" and shell_orientation == "h"):
                shell_children = [self.expanded_shield, self.top_click_box]
            else:
                shell_children = [self.top_click_box, self.expanded_shield]

        self.shell_body = Box(
            orientation=shell_orientation,
            spacing=0,
            children=shell_children,
        )
        h_align, v_align = _shell_alignments(self._edge, self._anchor_tokens)
        shell_name = "island-shell" if self.tab_id == "center" else f"{self.tab_id}-shell"
        self.shell = IslandShellBox(
            name=shell_name,
            attached_edge=self._edge,
            orientation=shell_orientation,
            max_width=tab_config.max_expanded_width,
            flare_radius=6,
            bottom_radius=4,
            border_width=0.0,
            arm_provider=self.module.get_arm_bounds,
            h_align=h_align,
            v_align=v_align,
            children=[self.shell_body],
        )
        self.shell.set_inset_child(self.shell_body)
        self.shell.get_style_context().add_class("island-shell")
        if self.tab_id != "center":
            self.shell.get_style_context().add_class("edge-tab-shell")
        self.shell.get_style_context().add_class(f"edge-{self._edge}")
        self.shell.set_border_width(0.0)
        self.shell.set_radii(flare=6.0, bottom=4.0)
        if self._reduced_motion:
            self.shell.get_style_context().add_class("reduced-motion")

        eb_events = ["enter-notify", "leave-notify", "button-press", "focus-change"]
        if self.module.get_scroll_widget() is not None:
            eb_events.extend(["scroll", "smooth-scroll"])
        self.event_box = EventBox(events=eb_events, child=self.shell)
        self.event_box.set_visible_window(False)
        self.event_box.set_can_focus(True)
        self.event_box.connect("enter-notify-event", self._on_enter)
        self.event_box.connect("leave-notify-event", self._on_leave)
        self.event_box.connect("button-press-event", self._on_shell_click)
        if self.module.get_scroll_widget() is not None:
            self.event_box.connect("scroll-event", self._on_window_scroll)

        self.add(self.event_box)
        win_mask = (
            Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.BUTTON_PRESS_MASK
        )
        if self.module.get_scroll_widget() is not None:
            win_mask |= Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK
        self.add_events(win_mask)
        self.connect("enter-notify-event", self._on_surface_enter)
        self.connect("leave-notify-event", self._on_surface_leave)
        if self.module.get_scroll_widget() is not None:
            self.connect("scroll-event", self._on_window_scroll)
        self.connect("key-press-event", self._on_key_press)
        self.connect("notify::has-toplevel-focus", self._on_toplevel_focus_changed)
        self.connect("notify::is-active", self._on_active_changed)

        self.event_box.show_all()
        if (
            self.expanded_box is not None
            and self.expanded_revealer is not None
            and self.expanded_clip is not None
            and self.expanded_shield is not None
        ):
            self.expanded_box.hide()
            self.expanded_revealer.hide()
            self.expanded_clip.hide()
            self.expanded_shield.hide()
        self._apply_hover_padding(float(tab_config.hover_padding))
        self._render_snapshot(self.state.snapshot())
        self.show()

    @staticmethod
    def _resolve_reduced_motion(config: IslandConfig) -> bool:
        if config.reduced_motion is not None:
            return config.reduced_motion
        settings = Gtk.Settings.get_default()
        if settings is not None:
            try:
                return not bool(settings.get_property("gtk-enable-animations"))
            except Exception:
                pass
        return False

    def _margin_tuple_for_hp(self, hp: int) -> tuple[int, int, int, int]:
        tc = self.tab_config
        tok = self._anchor_tokens
        mt = tc.margin_top if self._edge == "top" or "top" not in tok else max(0, tc.margin_top - hp)
        mr = tc.margin_right if self._edge == "right" or "right" not in tok else max(0, tc.margin_right - hp)
        mb = tc.margin_bottom if self._edge == "bottom" or "bottom" not in tok else max(0, tc.margin_bottom - hp)
        ml = tc.margin_left if self._edge == "left" or "left" not in tok else max(0, tc.margin_left - hp)
        return (mt, mr, mb, ml)

    def _format_margin(self, *, hp: int) -> str:
        mt, mr, mb, ml = self._margin_tuple_for_hp(hp)
        return f"{mt}px {mr}px {mb}px {ml}px"

    def _apply_hover_padding(self, hp_val: float) -> None:
        hp_i = max(0, int(round(hp_val)))
        if hp_i == self._applied_hp_int:
            return
        self._applied_hp_int = hp_i
        self.shell.set_margin_top(0 if self._edge == "top" else hp_i)
        self.shell.set_margin_right(0 if self._edge == "right" else hp_i)
        self.shell.set_margin_bottom(0 if self._edge == "bottom" else hp_i)
        self.shell.set_margin_left(0 if self._edge == "left" else hp_i)
        self.margin = self._margin_tuple_for_hp(hp_i)

    def _default_active_padding(self) -> tuple[float, float, float, float]:
        cfg = self.config
        if self._edge == "left":
            py = float(cfg.flare_radius + cfg.expanded_padding)
            px = float(cfg.expanded_padding)
            return (py, px, py, float(cfg.expanded_bottom_padding))
        if self._edge == "right":
            py = float(cfg.flare_radius + cfg.expanded_padding)
            px = float(cfg.expanded_padding)
            return (py, float(cfg.expanded_bottom_padding), py, px)
        if self._edge == "bottom":
            return (
                float(cfg.expanded_bottom_padding),
                float(cfg.expanded_shell_padding_x),
                float(cfg.expanded_padding),
                float(cfg.expanded_shell_padding_x),
            )
        return (
            float(cfg.expanded_padding),
            float(cfg.expanded_shell_padding_x),
            float(cfg.expanded_bottom_padding),
            float(cfg.expanded_shell_padding_x),
        )

    def sync_monitor(self) -> None:
        """Follow the active niri output and update workarea constraints."""
        mon = self.niri.resolve_active_gdk_monitor()
        if mon is not None and mon is not self._current_monitor:
            self.monitor = mon
            self._apply_monitor_constraints(mon)

    def _apply_monitor_constraints(self, mon: Gdk.Monitor | None) -> None:
        self._current_monitor = mon
        workarea = self.niri.get_monitor_workarea_size(mon)
        if workarea is None:
            return
        wa_w, wa_h = workarea
        tc = self.tab_config
        horiz_margin = tc.margin_left + tc.margin_right
        vert_margin = tc.margin_top + tc.margin_bottom
        safe_max_w = min(tc.max_expanded_width, max(240, wa_w - max(24, horiz_margin + 24)))
        safe_max_h = min(tc.max_expanded_height, max(160, wa_h - max(24, vert_margin + 48)))
        self._safe_max_w = safe_max_w
        self._safe_max_h = safe_max_h

        self.shell.set_max_width(safe_max_w)
        if self.expanded_box is not None:
            exp_w = (
                self.config.expanded_content_width(safe_max_w)
                if self.tab_id == "center"
                else min(tc.max_expanded_width, safe_max_w)
            )
            self.expanded_box.set_max_width(exp_w)
        self.preview_box.set_max_width(
            safe_max_w if not self._expandable else min(tc.max_preview_width, safe_max_w)
        )
        self.module.on_apply_constraints(safe_max_w, safe_max_h)
        if self._mode_is_expanded() and self._anim_to_expand_cross is None:
            self._apply_expand_cross_cap(max(1, int(round(self._expanded_target_cross()))))
        self._schedule_size_sync()

    def _mode_is_expanded(self) -> bool:
        mode = getattr(self.state, "mode", None)
        return mode == IslandMode.EXPANDED or mode == EdgeTabMode.EXPANDED

    def _mode_value(self) -> str:
        mode = getattr(self.state, "mode", None)
        return getattr(mode, "value", "bump")

    def _present_and_focus(self, focus_first: bool = True) -> None:
        self.keyboard_mode = "on-demand"
        self.present()
        if focus_first:
            GLib.idle_add(self._focus_after_expand)
        else:
            self.set_focus(None)

    def _focus_after_expand(self) -> bool:
        if self._mode_is_expanded():
            self.module.on_focus_first()
        return False

    def open_expanded_from_action(self) -> None:
        self.sync_monitor()
        if self._expandable:
            if not self._mode_is_expanded():
                self.module.on_before_expand()
            if hasattr(self.state, "open_expanded"):
                self.state.open_expanded()
            if self._mode_is_expanded():
                self._present_and_focus(True)
        else:
            self.show_preview_from_action()

    def show_preview_from_action(self) -> None:
        self.sync_monitor()
        # While expanded the module's data is already live, so refreshing it here
        # only stalls the collapse (the calendar re-parses its files on the UI thread).
        if not self._mode_is_expanded():
            self.module.on_before_preview()
        if hasattr(self.state, "show_preview"):
            self.state.show_preview()
        elif hasattr(self.state, "show_compact"):
            self.state.show_compact(capture_focus=True)
            if self._mode_value() == "compact":
                self._present_and_focus(False)

    def hide_to_bump(self) -> None:
        self.state.hide_to_bump()

    def dismiss_after_action(self) -> None:
        if hasattr(self.state, "dismiss_after_action"):
            self.state.dismiss_after_action()
        else:
            self.state.hide_to_bump()

    def toggle_from_action(self) -> None:
        self.sync_monitor()
        if self._expandable and not self._mode_is_expanded():
            self.module.on_before_expand()
        if hasattr(self.state, "toggle_expand") and self.tab_id == "center":
            self.state.toggle_expand()
        else:
            self.state.toggle()
        if self._mode_is_expanded():
            self._present_and_focus(True)

    # ------------------------------------------------------------------
    # Pointer, keyboard, and focus handling
    # ------------------------------------------------------------------
    def _is_pointer_inside(self) -> bool:
        if not self._surface_hovered:
            return False
        try:
            alloc = self.event_box.get_allocation()
            x, y = self.event_box.get_pointer()
            return 0 <= x < alloc.width and 0 <= y < alloc.height
        except Exception:
            return False

    def _cancel_hover_timer(self) -> None:
        if self._hover_timer_id is not None:
            GLib.source_remove(self._hover_timer_id)
            self._hover_timer_id = None

    def _cancel_leave_timer(self) -> None:
        if self._leave_timer_id is not None:
            GLib.source_remove(self._leave_timer_id)
            self._leave_timer_id = None

    def _cancel_leave_verify(self) -> None:
        if self._leave_verify_id is not None:
            GLib.source_remove(self._leave_verify_id)
            self._leave_verify_id = None

    def _on_surface_enter(self, _widget, event) -> bool:
        if event.window == self.get_window() and event.detail != Gdk.NotifyType.INFERIOR:
            self._surface_hovered = True
            self._on_enter()
        return False

    def _on_surface_leave(self, _widget, event) -> bool:
        if event.window == self.get_window() and event.detail != Gdk.NotifyType.INFERIOR:
            self._surface_hovered = False
            self._schedule_leave()
        return False

    def _on_enter(self, *_args) -> bool:
        self._surface_hovered = True
        self._cancel_leave_verify()
        self._cancel_leave_timer()
        self.sync_monitor()
        if self.module.handles_hover_delays:
            self.state.set_hovered(True)
        else:
            if self._mode_value() == "bump" and self.tab_config.hover_delay_ms > 0:
                self._cancel_hover_timer()
                self._hover_timer_id = GLib.timeout_add(
                    self.tab_config.hover_delay_ms, self._commit_external_enter
                )
            else:
                self.state.set_hovered(True)
        return False

    def _commit_external_enter(self) -> bool:
        self._hover_timer_id = None
        if self._is_pointer_inside():
            self.state.set_hovered(True)
        return False

    def _schedule_leave(self) -> None:
        if self.module.handles_hover_delays:
            self._cancel_leave_verify()
            self._leave_verify_id = GLib.timeout_add(45, self._verify_leave)
        else:
            self._cancel_leave_timer()
            self._leave_timer_id = GLib.timeout_add(
                max(50, self.tab_config.leave_delay_ms), self._commit_external_leave
            )

    def _on_leave(self, _widget, event) -> bool:
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self._schedule_leave()
        return False

    def _verify_leave(self) -> bool:
        self._leave_verify_id = None
        if not self._is_pointer_inside():
            self.state.set_hovered(False)
        return False

    def _commit_external_leave(self) -> bool:
        self._leave_timer_id = None
        if not self._is_pointer_inside():
            self._cancel_hover_timer()
            self.state.set_hovered(False)
        return False

    def _on_top_click(self, _widget, event) -> bool:
        if getattr(event, "button", 1) != 1:
            return False
        mode_val = self._mode_value()
        if self._anim_interaction_locked and mode_val == "expanded":
            return True
        if self.module.on_top_clicked(event, mode_val):
            return True
        if mode_val == "expanded" and self._expandable:
            self._queue_header_collapse()
            return True
        return self._on_shell_click(_widget, event)

    def _queue_header_collapse(self) -> None:
        """Collapse EXPANDED -> PREVIEW once GTK has finished dispatching the click.

        The transition rebuilds header rows, flips ``above_child`` and changes the
        keyboard mode. Doing that inside ``button-press-event`` leaves the layout and
        hover state stale until the next pointer event, so it is deferred to idle.
        """
        if self._header_collapse_id is None:
            self._header_collapse_id = GLib.idle_add(self._run_header_collapse)

    def _run_header_collapse(self) -> bool:
        self._header_collapse_id = None
        if not self._mode_is_expanded():
            return False
        self.show_preview_from_action()
        self._flush_layout()
        self._schedule_hover_resync()
        return False

    def _flush_layout(self) -> None:
        """Request a layout + paint pass without waiting for an input event."""
        self._schedule_size_sync()
        self.queue_resize()
        self.shell.queue_draw()
        try:
            clock = self.get_frame_clock()
            if clock is not None:
                clock.request_phase(Gdk.FrameClockPhase.LAYOUT)
        except Exception:
            pass

    def _pointer_in_shell(self) -> bool:
        try:
            alloc = self.event_box.get_allocation()
            x, y = self.event_box.get_pointer()
        except Exception:
            return False
        return 0 <= x < alloc.width and 0 <= y < alloc.height

    def _schedule_hover_resync(self) -> None:
        if self._hover_resync_id is not None:
            GLib.source_remove(self._hover_resync_id)
        delay = max(0, self._transition_ms) + 120
        self._hover_resync_id = GLib.timeout_add(delay, self._resync_hover)

    def _resync_hover(self) -> bool:
        """Re-derive hover from the real pointer position after the layout settles.

        Enter/leave events are not delivered for a stationary pointer when the shell
        resizes beneath it, so the tracked hover flag can disagree with reality.
        """
        self._hover_resync_id = None
        if self._mode_is_expanded() or self._mode_value() == "bump":
            return False
        inside = self._pointer_in_shell()
        if inside != bool(getattr(self.state, "hovered", False)):
            self._surface_hovered = inside
            if inside:
                self._cancel_leave_verify()
                self._cancel_leave_timer()
            self.state.set_hovered(inside)
        return False

    def _on_shell_click(self, _widget, event) -> bool:
        if getattr(event, "button", 1) != 1:
            return False
        mode_val = self._mode_value()
        if self._anim_interaction_locked and mode_val == "expanded":
            return True
        if mode_val in ("bump", "preview"):
            if self.module.on_top_clicked(event, mode_val):
                return True
            self.sync_monitor()
            if self._expandable:
                self.module.on_before_expand()
                if hasattr(self.state, "click_bump_or_preview"):
                    self.state.click_bump_or_preview()
                if self._mode_is_expanded():
                    self._present_and_focus(True)
            elif not self._anim_interaction_locked and hasattr(self.state, "click_bump_or_preview"):
                self.state.click_bump_or_preview()
            return True
        return False

    def _on_window_scroll(self, _widget, event) -> bool:
        scroll_w = self.module.get_scroll_widget()
        if (
            not self._mode_is_expanded()
            or scroll_w is None
            or not scroll_w.get_visible()
        ):
            return False
        try:
            alloc = scroll_w.get_allocation()
            x, y = scroll_w.get_pointer()
            if 0 <= x <= alloc.width and 0 <= y <= alloc.height:
                return self.module.on_scroll_event(scroll_w, event)
        except Exception:
            pass
        return False

    def _on_toplevel_focus_changed(self, *_args) -> None:
        has_focus = bool(self.get_property("has-toplevel-focus"))
        if has_focus:
            if self._mode_value() in ("compact", "preview", "expanded"):
                self.state.set_focused(True)
        else:
            GLib.idle_add(self._check_focus_left)

    def _on_active_changed(self, *_args) -> None:
        if not self.is_active():
            GLib.idle_add(self._check_click_outside)

    def _check_focus_left(self) -> bool:
        if not self.get_property("has-toplevel-focus"):
            self.state.set_focused(False)
        return False

    def _check_click_outside(self) -> bool:
        if not self.is_active() and not self._is_pointer_inside():
            self.state.click_outside()
        return False

    def _on_key_press(self, _widget, event) -> bool:
        mode_val = self._mode_value()
        if self.module.on_key_press(event, mode_val):
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.state.press_escape()
            return True
        return False

    # ------------------------------------------------------------------
    # Unified 60fps geometry + style animation engine
    # ------------------------------------------------------------------
    def _on_revealer_settled(self, *_args) -> None:
        if (
            self.expanded_box is not None
            and self.expanded_revealer is not None
            and self.expanded_clip is not None
            and not self._mode_is_expanded()
            and not self.expanded_revealer.get_child_revealed()
        ):
            self.expanded_box.hide()
            self.expanded_revealer.hide()
            self.expanded_clip.hide()
            if self.expanded_shield is not None:
                self.expanded_shield.hide()
            self._apply_expand_cross_cap(None)
        self._schedule_size_sync()

    def _cancel_anim_ticks(self) -> None:
        if self._size_idle_id is not None:
            try:
                GLib.source_remove(self._size_idle_id)
            except Exception:
                pass
            self._size_idle_id = None
        if self._tick_cb_id is not None:
            try:
                self.remove_tick_callback(self._tick_cb_id)
            except Exception:
                pass
            self._tick_cb_id = None
        if self._anim_fallback_id is not None:
            try:
                GLib.source_remove(self._anim_fallback_id)
            except Exception:
                pass
            self._anim_fallback_id = None

    def _expanded_target_cross(self) -> float:
        if self._panel_orientation == "h":
            exp_h = self.expanded_box.get_preferred_height()[1] if self.expanded_box is not None else 200
            return float(max(120, min(self._safe_max_h, exp_h)))
        if self.tab_id == "center":
            return float(max(280, self.config.expanded_content_width(self.shell._max_width)))
        exp_w = self.expanded_box.get_preferred_width()[1] if self.expanded_box is not None else 260
        return float(max(200, min(self._safe_max_w, exp_w)))

    def _current_cross_hint(self) -> float:
        if self._applied_expand_cross is not None:
            return float(self._applied_expand_cross)
        if self._panel_orientation == "h":
            if self.expanded_clip is not None and self.expanded_clip.get_visible():
                ah = self.expanded_clip.get_allocation().height
                if ah > 10:
                    return float(ah)
            top_h = self.top_stack.get_allocated_height()
            if top_h > 10:
                return float(top_h)
            return float(max(self.tab_config.bump_height, self.top_stack.get_preferred_height()[1]))
        if self.expanded_clip is not None and self.expanded_clip.get_visible():
            aw = self.expanded_clip.get_allocation().width
            if aw > 10:
                return float(aw)
        top_w = self.top_stack.get_allocated_width()
        if top_w > 10:
            return float(top_w)
        return float(max(self.tab_config.bump_width, self.top_stack.get_preferred_width()[1]))

    def _bump_cross_hint(self) -> float:
        return float(self.tab_config.bump_height if self._panel_orientation == "h" else self.tab_config.bump_width)

    def _preview_cross_hint(self) -> float:
        if self._panel_orientation == "h":
            return float(max(self.tab_config.bump_height, self.preview_box.get_preferred_height()[1]))
        return float(max(self.tab_config.bump_width, self.preview_box.get_preferred_width()[1]))

    def _apply_expand_cross_cap(self, cap: int | None) -> None:
        if self.expanded_clip is None or cap == self._applied_expand_cross:
            return
        self._applied_expand_cross = cap
        self.expanded_clip.set_size_cap(cap)

    def _target_shell_style(
        self,
        *,
        padding: tuple[float, float, float, float],
        border: float,
        radii: tuple[float, float],
        hover_padding: float,
        expand_from_cross: float | None = None,
        expand_to_cross: float | None = None,
    ) -> None:
        self._anim_from_border, self._anim_to_border = self._applied_border, float(border)
        self._anim_from_padding, self._anim_to_padding = self._applied_padding, padding
        self._anim_from_radii, self._anim_to_radii = self._applied_radii, radii
        self._anim_from_hp, self._anim_to_hp = self._applied_hp, float(hover_padding)
        self._anim_from_expand_cross = expand_from_cross
        self._anim_to_expand_cross = expand_to_cross

        if self.expanded_clip is not None:
            if expand_from_cross is not None and expand_to_cross is not None and self._transition_ms > 0:
                self._apply_expand_cross_cap(max(1, int(round(expand_from_cross))))
            elif self._mode_is_expanded():
                cap = expand_to_cross if expand_to_cross is not None else self._expanded_target_cross()
                self._apply_expand_cross_cap(max(1, int(round(cap))))
            elif expand_to_cross is None:
                self._apply_expand_cross_cap(None)

        now = GLib.get_monotonic_time()
        self._style_start_us = now
        self._style_end_us = now + self._transition_ms * 1000
        if self._transition_ms <= 0:
            self._apply_style_frame(now, final=True)

    def _apply_style_frame(self, now: int, *, final: bool = False) -> None:
        if self._transition_ms <= 0 or final or self._style_end_us <= self._style_start_us:
            progress = 1.0
        else:
            progress = min(
                1.0,
                max(0.0, (now - self._style_start_us) / (self._style_end_us - self._style_start_us)),
            )
        eased = ease_out_cubic(progress)

        border = lerp(self._anim_from_border, self._anim_to_border, eased)
        self._applied_border = border
        self.shell.set_border_width(border)

        padding = tuple(
            lerp(a, b, eased) for a, b in zip(self._anim_from_padding, self._anim_to_padding)
        )
        self._applied_padding = padding
        self.shell.set_shell_padding(*padding)

        radii = (
            lerp(self._anim_from_radii[0], self._anim_to_radii[0], eased),
            lerp(self._anim_from_radii[1], self._anim_to_radii[1], eased),
        )
        self._applied_radii = radii
        self.shell.set_radii(flare=radii[0], bottom=radii[1])

        hp = lerp(self._anim_from_hp, self._anim_to_hp, eased)
        self._applied_hp = hp
        self._apply_hover_padding(hp)

        if self._anim_from_expand_cross is not None and self._anim_to_expand_cross is not None:
            if progress >= 1.0 and self._mode_is_expanded():
                self._apply_expand_cross_cap(max(1, int(round(self._expanded_target_cross()))))
                self._anim_from_expand_cross = None
                self._anim_to_expand_cross = None
            else:
                cur_cross = lerp(self._anim_from_expand_cross, self._anim_to_expand_cross, eased)
                self._apply_expand_cross_cap(max(1, int(round(cur_cross))))

    def _step_animation(self) -> bool:
        now = GLib.get_monotonic_time()
        self._last_tick_us = now
        self._apply_style_frame(now)
        self._sync_window_size()
        self.shell.queue_draw()

        stack_running = False
        try:
            stack_running = bool(self.top_stack.get_transition_running())
        except Exception:
            pass
        keep_going = (now < self._style_end_us or now < self._size_end_us or stack_running) and (
            now < self._hard_cap_us
        )
        if keep_going:
            return True

        self._cancel_anim_ticks()
        self._apply_style_frame(now, final=True)
        self._unlock_anim_interaction()
        if (
            self.expanded_box is not None
            and self.expanded_revealer is not None
            and self.expanded_clip is not None
            and not self._mode_is_expanded()
            and not self.expanded_revealer.get_reveal_child()
        ):
            self.expanded_box.hide()
            self.expanded_revealer.hide()
            self.expanded_clip.hide()
            if self.expanded_shield is not None:
                self.expanded_shield.hide()
            self._apply_expand_cross_cap(None)
        self._sync_window_size()
        self.shell.queue_draw()
        return False

    def _lock_anim_interaction(self) -> None:
        self._anim_interaction_locked = True
        self.top_click_box.set_above_child(True)
        if self.expanded_shield is not None:
            self.expanded_shield.set_above_child(True)

    def _unlock_anim_interaction(self) -> None:
        self._anim_interaction_locked = False
        self.top_click_box.set_above_child(self._desired_top_above_child)
        if self.expanded_shield is not None:
            self.expanded_shield.set_above_child(False)

    def _on_anim_tick(self, _widget, _frame_clock) -> bool:
        return self._step_animation()

    def _on_anim_fallback(self) -> bool:
        now = GLib.get_monotonic_time()
        if now - self._last_tick_us < 14000:
            return True
        if not self._step_animation():
            self._anim_fallback_id = None
            return False
        return True

    def schedule_size_sync(self) -> None:
        """Queue a non-blocking size recalculation when child content changes."""
        self._schedule_size_sync()

    def _on_idle_size_sync(self) -> bool:
        self._size_idle_id = None
        self._sync_window_size()
        return False

    def _schedule_size_sync(self) -> None:
        if self._size_idle_id is None:
            self._size_idle_id = GLib.idle_add(self._on_idle_size_sync)
        if self._transition_ms > 0:
            now = GLib.get_monotonic_time()
            self._size_end_us = max(self._size_end_us, now + (self._transition_ms + 70) * 1000)
            self._hard_cap_us = now + (self._transition_ms + 350) * 1000
            if self._tick_cb_id is None:
                self._tick_cb_id = self.add_tick_callback(self._on_anim_tick)
            if self._anim_fallback_id is None:
                self._anim_fallback_id = GLib.timeout_add(16, self._on_anim_fallback)

    def _update_input_shape(self) -> None:
        gw = self.get_window()
        if gw is None:
            return
        arm = self.module.get_arm_bounds() if self._mode_value() != "bump" else None
        if arm is None:
            try:
                gw.input_shape_combine_region(None, 0, 0)
            except Exception:
                pass
            return

        sh = self.shell.get_allocation()
        bw = self.config.border_width
        x_mid = max(1, int(round(arm[0])))
        y_top = max(0, int(arm[1]) - bw)
        y_bot = min(max(1, sh.height), int(arm[2]) + bw)
        if self._edge == "right":
            x_split = max(1, sh.width - x_mid)
            region = cairo.Region(
                cairo.RectangleInt(
                    max(0, sh.x + x_split - bw),
                    max(0, sh.y),
                    min(max(1, sh.width), x_mid + bw),
                    max(1, sh.height),
                )
            )
            arm_w = max(1, x_split + bw)
            arm_h = max(1, y_bot - y_top)
            region.union(cairo.RectangleInt(max(0, sh.x), max(0, sh.y + y_top), arm_w, arm_h))
        else:
            region = cairo.Region(
                cairo.RectangleInt(
                    max(0, sh.x),
                    max(0, sh.y),
                    min(max(1, sh.width), x_mid + bw),
                    max(1, sh.height),
                )
            )
            arm_w = max(1, sh.width - max(0, x_mid - bw))
            arm_h = max(1, y_bot - y_top)
            region.union(cairo.RectangleInt(max(0, sh.x + x_mid - bw), max(0, sh.y + y_top), arm_w, arm_h))
        try:
            gw.input_shape_combine_region(region, 0, 0)
        except Exception:
            pass

    def _sync_window_size(self) -> None:
        if self._mode_is_expanded():
            workarea = self.niri.get_monitor_workarea_size(self._current_monitor)
            wa_h = workarea[1] if workarea is not None else 900
            _min_t, nat_top = self.top_stack.get_preferred_height()
            used = self.tab_config.margin_top + self.tab_config.margin_bottom + (nat_top if self._edge in ("top", "bottom") else 0) + 64
            self.module.on_dynamic_height(max(120, wa_h - used))

        _min_w, nat_w = self.event_box.get_preferred_width()
        _min_h, nat_h = self.event_box.get_preferred_height()
        target = (max(1, nat_w), max(1, nat_h))
        if target != self._last_window_size:
            self._last_window_size = target
            self.resize(target[0], target[1])
            self.shell.queue_draw()
        self._update_input_shape()

    # ------------------------------------------------------------------
    # Visible 1s timer
    # ------------------------------------------------------------------
    def _start_visible_timers(self) -> None:
        if self._tick_1s_id is None:
            self._tick_1s_id = GLib.timeout_add_seconds(1, self._on_tick_1s)

    def _stop_visible_timers(self) -> None:
        if self._tick_1s_id is not None:
            GLib.source_remove(self._tick_1s_id)
            self._tick_1s_id = None

    def _on_tick_1s(self) -> bool:
        self.module.on_tick_1s()
        return True

    # ------------------------------------------------------------------
    # Snapshot rendering
    # ------------------------------------------------------------------
    def _render_snapshot(self, snap: Any) -> None:
        if self._current_monitor is None:
            self.sync_monitor()

        prev_mode = self._last_mode
        mode_val = getattr(getattr(snap, "mode", None), "value", "bump")
        self._last_mode = mode_val

        if prev_mode == "bump" and mode_val in ("preview", "compact"):
            self.module.on_before_preview()

        pres: ModePresentation = self.module.describe_snapshot(snap, prev_mode)

        if pres.keyboard_mode is not None:
            self.keyboard_mode = pres.keyboard_mode
        else:
            self.keyboard_mode = "on-demand" if pres.expanded else "none"

        self._desired_top_above_child = pres.top_click_above_child
        if prev_mode != mode_val and self._transition_ms > 0 and mode_val != "bump":
            self._lock_anim_interaction()
        else:
            self._unlock_anim_interaction()

        ctx = self.shell.get_style_context()
        for cls in ALL_SHELL_CLASSES:
            ctx.remove_class(cls)
        for cls in pres.style_classes:
            ctx.add_class(cls)

        if pres.enable_1s_tick:
            self._start_visible_timers()
        else:
            self._stop_visible_timers()

        expand_from_cross: float | None = None
        expand_to_cross: float | None = None

        def _collapse_expanded() -> None:
            nonlocal expand_from_cross, expand_to_cross
            if prev_mode == "expanded" and self._transition_ms > 0 and self.expanded_clip is not None:
                expand_from_cross = self._current_cross_hint()
                if mode_val == "bump":
                    expand_to_cross = self._bump_cross_hint()
                elif mode_val in ("preview", "compact"):
                    expand_to_cross = self._preview_cross_hint()
                else:
                    expand_to_cross = float(
                        max(
                            self._bump_cross_hint(),
                            self.top_stack.get_preferred_height()[1]
                            if self._panel_orientation == "h"
                            else self.top_stack.get_preferred_width()[1],
                        )
                    )
            if self.expanded_box is not None and self.expanded_revealer is not None and self.expanded_clip is not None:
                self.expanded_box.set_sensitive(False)
                self.expanded_revealer.set_reveal_child(False)
                if self._reduced_motion:
                    self.expanded_box.hide()
                    self.expanded_revealer.hide()
                    self.expanded_clip.hide()
                    if self.expanded_shield is not None:
                        self.expanded_shield.hide()
                    self._apply_expand_cross_cap(None)

        if mode_val == "bump":
            self._cancel_hover_timer()
            self._cancel_leave_timer()
            self.module.on_collapse_to_bump()
            self.top_stack.set_visible_child_name(pres.stack_child)
            _collapse_expanded()
            if prev_mode is None or prev_mode != "bump":
                self._target_shell_style(
                    padding=(0.0, 0.0, 0.0, 0.0),
                    border=0.0,
                    radii=(6.0, pres.bottom_radius),
                    hover_padding=float(self.tab_config.hover_padding),
                    expand_from_cross=expand_from_cross,
                    expand_to_cross=expand_to_cross,
                )
            if pres.clear_focus:
                self.set_focus(None)
            self._schedule_size_sync()
            return

        self.top_stack.set_visible_child_name(pres.stack_child)
        if pres.expanded and self.expanded_box is not None and self.expanded_revealer is not None and self.expanded_clip is not None:
            pre_cross = self._current_cross_hint()
            self.expanded_box.show()
            self.expanded_revealer.show()
            self.expanded_clip.show()
            if self.expanded_shield is not None:
                self.expanded_shield.show()
            self._sync_window_size()
            target_exp = float(max(pre_cross, self._expanded_target_cross()))
            if prev_mode is not None and prev_mode != "expanded" and self._transition_ms > 0:
                expand_from_cross = pre_cross
                expand_to_cross = target_exp
            else:
                self._apply_expand_cross_cap(max(1, int(round(target_exp))))
            self.expanded_box.set_sensitive(True)
            self.expanded_revealer.set_reveal_child(True)
        else:
            _collapse_expanded()
            if pres.clear_focus:
                self.set_focus(None)

        if prev_mode != mode_val:
            padding = pres.padding if pres.padding is not None else self._default_active_padding()
            border = float(self.config.border_width if pres.border_width is None else pres.border_width)
            flare = float(self.config.flare_radius)
            self._target_shell_style(
                padding=padding,
                border=border,
                radii=(flare, float(pres.bottom_radius)),
                hover_padding=0.0,
                expand_from_cross=expand_from_cross,
                expand_to_cross=expand_to_cross,
            )

        self._schedule_size_sync()

    def shutdown(self) -> None:
        """Clean up timers, signals, module resources, and D-Bus subscriptions."""
        self._stop_visible_timers()
        self._cancel_hover_timer()
        self._cancel_leave_timer()
        self._cancel_leave_verify()
        for attr in ("_header_collapse_id", "_hover_resync_id"):
            source_id = getattr(self, attr)
            if source_id is not None:
                GLib.source_remove(source_id)
                setattr(self, attr, None)
        self._cancel_anim_ticks()
        self.state.shutdown()
        self.module.shutdown()
        if self._owns_niri:
            self.niri.shutdown()


class EdgeWidgetModule(WidgetModule):
    """Convenient base for standard 3-state (BUMP -> PREVIEW -> EXPANDED) edge widget modules."""

    handles_hover_delays = True

    def create_state_machine(
        self,
        *,
        ctx: ModuleContext,
        scheduler: TimerScheduler,
        coordinator: TabCoordinator,
        on_change: Callable[[Any], None],
    ) -> EdgeTabStateMachine:
        sm = EdgeTabStateMachine(
            tab_id=self.module_id,
            scheduler=scheduler,
            hover_delay_ms=ctx.tab_config.hover_delay_ms,
            leave_delay_ms=ctx.tab_config.leave_delay_ms,
            expandable=self.expandable,
            on_change=on_change,
            on_expanded=coordinator.notify_expanded,
            on_capture_focus=ctx.niri.capture_focused_window,
            on_restore_focus=ctx.niri.restore_focused_window,
        )
        coordinator.register(self.module_id, sm)
        return sm
