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
from .elements import BumpElement, ExpandedContainer, PreviewContainer, UIDropdownList
from .helpers import (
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
    "temp-notification",
    "temp-notification-critical",
    "temp-music",
    "floating",
    "hovered",
    "focused",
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


def _is_edge_centered(edge: str, tokens: set[str]) -> bool:
    if edge in ("left", "right"):
        return not ({"top", "bottom"} & tokens)
    return not ({"left", "right"} & tokens)


def _layer_anchor_tokens(edge: str, tokens: set[str]) -> set[str]:
    """Use start-edge anchoring on offset widgets so dynamic centering controls exact offset."""
    if _is_edge_centered(edge, tokens):
        return {edge}
    return {edge, "top"} if edge in ("left", "right") else {edge, "left"}


def _shell_alignments(edge: str, tokens: set[str]) -> tuple[str, str]:
    if edge == "left":
        return "start", "center"
    if edge == "right":
        return "end", "center"
    if edge == "bottom":
        return "center", "end"
    return "center", "start"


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
        self._edge_centered = (
            tab_config.bump_position is None and _is_edge_centered(self._edge, self._anchor_tokens)
        )
        self._layer_anchor = (
            ({self._edge, "top"} if self._edge in ("left", "right") else {self._edge, "left"})
            if tab_config.bump_position is not None
            else _layer_anchor_tokens(self._edge, self._anchor_tokens)
        )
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

        self._current_monitor: Gdk.Monitor | None = None
        self._last_window_size: tuple[int, int] = (0, 0)
        self._applied_hp_int: int = -1
        self._applied_margin_tuple: tuple[int, int, int, int] = (-1, -1, -1, -1)
        init_margins = self._margin_tuple_for_hp(tab_config.hover_padding)
        super().__init__(
            name=f"fabric-{self.tab_id}-window",
            layer="top",
            anchor=" ".join(sorted(self._layer_anchor)),
            exclusivity="none",
            keyboard_mode="none",
            margin=f"{init_margins[0]}px {init_margins[1]}px {init_margins[2]}px {init_margins[3]}px",
            visible=False,
            all_visible=False,
        )
        self._applied_margin_tuple = init_margins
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
        self._applied_edge_gap: float = 0.0
        self._anim_from_edge_gap: float = 0.0
        self._anim_to_edge_gap: float = 0.0
        self._applied_edge_gap_int: int = -1
        self._anim_from_expand_cross: float | None = None
        self._anim_to_expand_cross: float | None = None
        self._applied_expand_cross: int | None = None
        self._anim_from_expand_alt: float | None = None
        self._anim_to_expand_alt: float | None = None
        self._applied_expand_alt: int | None = None
        self._last_settled_expand_alt: int | None = None
        self._last_window_size: tuple[int, int] = (0, 0)
        self._last_mode: str | None = None
        self._tick_1s_id: int | None = None
        self._current_monitor: Gdk.Monitor | None = None
        self._surface_hovered: bool = False
        self._safe_max_w: int = tab_config.max_expanded_width
        self._safe_max_h: int = tab_config.max_expanded_height
        self._anim_interaction_locked: bool = False
        self._desired_top_above_child: bool = True
        self._desired_keyboard_mode: str = "none"
        self._focus_grace_until_us: int = 0
        self._collapse_grace_until_us: int = 0
        self._last_click_sig: tuple[int, int, int, int] | None = None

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
            is_expanded=self._mode_is_expanded,
        )

        self.state = self.module.create_state_machine(
            ctx=self._ctx,
            scheduler=self.scheduler,
            coordinator=self.coordinator,
            on_change=self._render_snapshot,
        )
        self.coordinator.register_layer_callback(self.tab_id, self._set_on_top_layer)

        # Build module-supplied widgets
        self.preview_widget = (
            self.module.build_preview(self._ctx)
            if getattr(self.module, "has_preview", True)
            else None
        )
        self._has_preview = bool(
            getattr(self.module, "has_preview", True) and self.preview_widget is not None
        )
        self.expanded_widget = self.module.build_expanded(self._ctx) if self.module.expandable else None
        self._expandable = bool(self.module.expandable and self.expanded_widget is not None)
        self.transient_widgets = self.module.build_transients(self._ctx)

        # Bump view (sized by tab_config bumpWidth / bumpDepth and edge orientation)
        self.bump_view = BumpElement(
            name=f"{self.tab_id}-bump-view",
            width_px=tab_config.bump_width,
            depth_px=tab_config.bump_depth,
            edge=self._edge,
        )

        preview_max_w = (
            tab_config.max_expanded_width if not self._expandable else tab_config.max_preview_width
        )
        self.preview_click_box: EventBox | None = None
        if self._has_preview and self.preview_widget is not None:
            if self._expandable:
                self.preview_click_box = EventBox(
                    events=["button-press"],
                    child=self.preview_widget,
                )
                self.preview_click_box.set_visible_window(False)
                self.preview_click_box.set_above_child(False)
                self.preview_click_box.connect("button-press-event", self._on_top_click)
                preview_child: Gtk.Widget = self.preview_click_box
            else:
                preview_child = self.preview_widget
            self.preview_box = PreviewContainer(
                name=f"{self.tab_id}-preview",
                orientation="v",
                max_width=preview_max_w,
                children=[preview_child],
            )
        else:
            self.preview_box = None

        self.top_stack = Stack(
            transition_type="none" if self._reduced_motion else "crossfade",
            transition_duration=self._transition_ms,
            interpolate_size=not self._reduced_motion,
        )
        self.top_stack.set_hhomogeneous(False)
        self.top_stack.set_vhomogeneous(False)
        self.top_stack.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.top_stack.connect("button-press-event", self._on_top_click)
        self.top_stack.add_named(self.bump_view, "bump")
        if self.preview_box is not None:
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
        self.expanded_box: ExpandedContainer | None = None
        self.expanded_revealer: Revealer | None = None
        self.expanded_clip: SmoothAxisClip | None = None
        self.expanded_shield: EventBox | None = None

        if self._expandable and self.expanded_widget is not None:
            exp_max_w = self._expanded_content_cap(tab_config.max_expanded_width)
            divider_edge = (
                "top"
                if (self._expand_below_preview and self._edge in ("left", "right"))
                else self._edge
            )
            revealer_edge = divider_edge
            cross_axis = "height" if shell_orientation == "h" else "width"
            cross_align = _panel_cross_align(shell_orientation, self._anchor_tokens)

            self.expanded_box = ExpandedContainer(
                name=f"{self.tab_id}-expanded",
                orientation="v",
                spacing=6 if self.tab_id == "center" else 0,
                max_width=exp_max_w,
                style_classes=[f"edge-{divider_edge}"],
                children=[self.expanded_widget],
            )
            self.expanded_box.set_no_show_all(True)
            self._sync_dropdown_transitions(self.expanded_box)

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
            self.expanded_shield.connect("button-press-event", self._on_expanded_body_click)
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
            floating=False,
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

    def _effective_edge_margin(self) -> int:
        if self.tab_config.edge_margin is not None:
            return max(0, int(self.tab_config.edge_margin))
        return max(0, int(self.config.edge_margin))

    def _get_monitor_size(self) -> tuple[int, int] | None:
        mon = self._current_monitor or self.niri.resolve_active_gdk_monitor()
        if mon is None:
            return None
        try:
            geom = mon.get_geometry()
            if geom.width > 0 and geom.height > 0:
                return int(geom.width), int(geom.height)
        except Exception:
            pass
        return self.niri.get_monitor_workarea_size(mon)

    def _calculated_bump_center(self, mon_w: int, mon_h: int) -> float | None:
        pos = self.tab_config.bump_position
        if pos is None:
            return None
        pos_tokens = {tok.strip().lower() for tok in (pos.anchor or "").split() if tok.strip()}
        frac = max(0.0, min(100.0, float(pos.percent))) / 100.0
        direction = pos.direction.strip().lower()
        if self._edge in ("top", "bottom"):
            if "left" in pos_tokens and "right" not in pos_tokens:
                anchor_coord = 0.0
            elif "right" in pos_tokens and "left" not in pos_tokens:
                anchor_coord = float(mon_w)
            else:
                anchor_coord = float(mon_w) * 0.5
            if direction == "right":
                return anchor_coord + frac * float(mon_w)
            if direction == "left":
                return anchor_coord - frac * float(mon_w)
            return anchor_coord
        if "top" in pos_tokens and "bottom" not in pos_tokens:
            anchor_coord = 0.0
        elif "bottom" in pos_tokens and "top" not in pos_tokens:
            anchor_coord = float(mon_h)
        else:
            anchor_coord = float(mon_h) * 0.5
        if direction == "down":
            return anchor_coord + frac * float(mon_h)
        if direction == "up":
            return anchor_coord - frac * float(mon_h)
        return anchor_coord

    def _margin_tuple_for_hp(
        self,
        hp: int,
        *,
        size: tuple[int, int] | None = None,
    ) -> tuple[int, int, int, int]:
        tc = self.tab_config
        tok = self._anchor_tokens
        mt = tc.margin_top if self._edge == "top" or "top" not in tok else max(0, tc.margin_top - hp)
        mr = tc.margin_right if self._edge == "right" or "right" not in tok else max(0, tc.margin_right - hp)
        mb = tc.margin_bottom if self._edge == "bottom" or "bottom" not in tok else max(0, tc.margin_bottom - hp)
        ml = tc.margin_left if self._edge == "left" or "left" not in tok else max(0, tc.margin_left - hp)

        if self._edge_centered:
            return (mt, mr, mb, ml)

        mon_size = self._get_monitor_size()
        if mon_size is None:
            return (mt, mr, mb, ml)

        mon_w, mon_h = mon_size
        clr = self._effective_edge_margin()
        win_w, win_h = size if size is not None else self._last_window_size
        preserve_pos = (
            self._last_window_size != (0, 0)
            and self._applied_margin_tuple[0] >= 0
            and self.module.is_hover_preview_active()
        )
        calc_center = self._calculated_bump_center(mon_w, mon_h)
        if self._edge in ("top", "bottom"):
            vis_w = max(1, (win_w if win_w > 0 else tc.bump_width + 2 * hp) - 2 * hp)
            if calc_center is not None:
                center_x = max(tc.bump_width * 0.5, min(float(mon_w) - tc.bump_width * 0.5, calc_center))
                orig_start = max(0, min(max(0, mon_w - tc.bump_width), int(round(center_x - tc.bump_width * 0.5))))
            else:
                if "left" in tok and "right" not in tok:
                    orig_start = tc.margin_left
                else:
                    orig_start = max(0, mon_w - tc.margin_right - tc.bump_width)
                center_x = orig_start + tc.bump_width * 0.5
            min_left = clr if (vis_w > tc.bump_width or (orig_start >= clr and calc_center is None)) else min(clr, orig_start)
            max_left = max(min_left, (mon_w - vis_w) if (vis_w <= tc.bump_width and calc_center is not None) else (mon_w - clr - vis_w))
            desired_x = (
                self._applied_margin_tuple[3] + hp
                if preserve_pos
                else int(round(center_x - vis_w * 0.5))
            )
            shell_x = max(min_left, min(max_left, desired_x))
            ml = max(0, shell_x - hp)
            mr = 0
        else:
            vis_h = max(1, (win_h if win_h > 0 else tc.bump_width + 2 * hp) - 2 * hp)
            if calc_center is not None:
                center_y = max(tc.bump_width * 0.5, min(float(mon_h) - tc.bump_width * 0.5, calc_center))
                orig_start = max(0, min(max(0, mon_h - tc.bump_width), int(round(center_y - tc.bump_width * 0.5))))
            else:
                if "top" in tok and "bottom" not in tok:
                    orig_start = tc.margin_top
                else:
                    orig_start = max(0, mon_h - tc.margin_bottom - tc.bump_width)
                center_y = orig_start + tc.bump_width * 0.5
            min_top = clr if (vis_h > tc.bump_width or (orig_start >= clr and calc_center is None)) else min(clr, orig_start)
            max_top = max(min_top, (mon_h - vis_h) if (vis_h <= tc.bump_width and calc_center is not None) else (mon_h - clr - vis_h))
            desired_y = (
                self._applied_margin_tuple[0] + hp
                if preserve_pos
                else int(round(center_y - vis_h * 0.5))
            )
            shell_y = max(min_top, min(max_top, desired_y))
            mt = max(0, shell_y - hp)
            mb = 0
        return (mt, mr, mb, ml)

    def _apply_window_margins(
        self,
        *,
        hp: int | None = None,
        size: tuple[int, int] | None = None,
    ) -> None:
        eff_hp = self._applied_hp_int if hp is None else hp
        if eff_hp < 0:
            eff_hp = max(0, int(round(self._applied_hp)))
        margins = self._margin_tuple_for_hp(eff_hp, size=size)
        if margins != self._applied_margin_tuple:
            self._applied_margin_tuple = margins
            self.margin = margins

    def _is_floating_enabled(self) -> bool:
        return self.tab_config.is_floating(self.config)

    def _effective_floating_gap(self) -> int:
        return self.tab_config.effective_floating_gap(self.config) if self._is_floating_enabled() else 0

    def _apply_hover_padding(self, hp_val: float, edge_gap_val: float | None = None) -> None:
        hp_i = max(0, int(round(hp_val)))
        gap_i = (
            max(0, int(round(self._applied_edge_gap)))
            if edge_gap_val is None
            else max(0, int(round(edge_gap_val)))
        )
        if hp_i == self._applied_hp_int and gap_i == self._applied_edge_gap_int:
            return
        self._applied_hp_int = hp_i
        self._applied_edge_gap_int = gap_i
        self.shell.set_margin_top(gap_i if self._edge == "top" else hp_i)
        self.shell.set_margin_right(gap_i if self._edge == "right" else hp_i)
        self.shell.set_margin_bottom(gap_i if self._edge == "bottom" else hp_i)
        self.shell.set_margin_left(gap_i if self._edge == "left" else hp_i)
        self._apply_window_margins(hp=hp_i)

    def _default_active_padding(self) -> tuple[float, float, float, float]:
        cfg = self.config
        if self._is_floating_enabled():
            pad = float(cfg.expanded_padding)
            return (pad, pad, pad, pad)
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

    def _expanded_content_cap(self, outer_max_w: int) -> int:
        if self.tab_id == "center" or self._edge in ("top", "bottom"):
            return self.config.expanded_content_width(outer_max_w)
        return max(240, int(outer_max_w) - 2 * (self.config.expanded_padding + self.config.border_width))

    def _apply_monitor_constraints(self, mon: Gdk.Monitor | None) -> None:
        self._current_monitor = mon
        workarea = self.niri.get_monitor_workarea_size(mon)
        if workarea is None:
            return
        wa_w, wa_h = workarea
        tc = self.tab_config
        clr = self._effective_edge_margin()
        safe_max_w = min(tc.max_expanded_width, max(240, wa_w - 2 * clr))
        safe_max_h = min(tc.max_expanded_height, max(160, wa_h - 2 * clr))
        self._safe_max_w = safe_max_w
        self._safe_max_h = safe_max_h

        self.shell.set_max_width(safe_max_w)
        if self.expanded_box is not None:
            self.expanded_box.set_max_width(self._expanded_content_cap(safe_max_w))
        if self.preview_box is not None:
            self.preview_box.set_max_width(
                safe_max_w if not self._expandable else min(tc.max_preview_width, safe_max_w)
            )
        self.module.on_apply_constraints(safe_max_w, safe_max_h)
        if self._mode_is_expanded() and self._anim_to_expand_cross is None:
            self._apply_expand_cross_cap(max(1, int(round(self._expanded_target_cross()))))
        self._apply_window_margins()
        self._schedule_size_sync()

    def _mode_is_expanded(self) -> bool:
        mode = getattr(self.state, "mode", None)
        return mode == IslandMode.EXPANDED or mode == EdgeTabMode.EXPANDED

    def _mode_value(self) -> str:
        mode = getattr(self.state, "mode", None)
        return getattr(mode, "value", "bump")

    def _set_on_top_layer(self, on_top: bool) -> None:
        target = "overlay" if on_top else "top"
        try:
            cur = getattr(self.layer, "name", str(self.layer)).lower()
            if cur != target:
                self.layer = target
        except Exception:
            pass

    def _present_and_focus(self, focus_first: bool = True) -> None:
        self._desired_keyboard_mode = "on-demand"
        self.keyboard_mode = "on-demand"
        self._focus_grace_until_us = GLib.get_monotonic_time() + 500_000
        self.coordinator.notify_focused(self.tab_id)
        if focus_first and hasattr(self.state, "set_focused"):
            self.state.set_focused(True)
        self.present()
        if focus_first:
            GLib.idle_add(self._focus_after_expand)
        else:
            self.set_focus(None)

    def _focus_after_expand(self) -> bool:
        if self._mode_is_expanded():
            self._desired_keyboard_mode = "on-demand"
            self.keyboard_mode = "on-demand"
            self.present()
            self.module.on_focus_first()
            if self.get_focus() is None:
                self.event_box.grab_focus()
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
            self.show_preview_from_action(from_user_action=True)

    def show_preview_from_action(self, *, from_user_action: bool = True) -> None:
        self.sync_monitor()
        # While expanded the module's data is already live, so refreshing it here
        # only stalls the collapse (the calendar re-parses its files on the UI thread).
        if not self._mode_is_expanded():
            self.module.on_before_preview()
        if hasattr(self.state, "show_preview"):
            try:
                self.state.show_preview(from_user_action=from_user_action)
            except TypeError:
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

    def _on_enter(self, _widget=None, event=None) -> bool:
        if event is not None and getattr(event, "detail", None) == Gdk.NotifyType.INFERIOR:
            return False
        self._surface_hovered = True
        self._cancel_leave_verify()
        self._cancel_leave_timer()
        if self._anim_interaction_locked and self._mode_value() == "bump":
            return False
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

    def _is_duplicate_click(self, event) -> bool:
        t = getattr(event, "time", None)
        btn = getattr(event, "button", None)
        xr = getattr(event, "x_root", None)
        yr = getattr(event, "y_root", None)
        if t is None or btn is None or xr is None or yr is None:
            return False
        sig = (int(t), int(btn), int(round(xr)), int(round(yr)))
        if sig == self._last_click_sig:
            return True
        self._last_click_sig = sig
        return False

    def _on_expanded_body_click(self, _widget, event) -> bool:
        if self._anim_interaction_locked:
            return True
        if getattr(event, "button", 1) != 1:
            return False
        # Clicking blank area inside expanded panel keeps it open and ensures focus stays here.
        if self._mode_is_expanded():
            self.coordinator.notify_focused(self.tab_id)
            if hasattr(self.state, "set_focused"):
                self.state.set_focused(True)
            self._focus_grace_until_us = GLib.get_monotonic_time() + 250_000
            self.present()
        return True

    def _handle_surface_click(self, event) -> bool:
        mode_val = self._mode_value()
        if self.module.on_top_clicked(event, mode_val):
            return True
        if mode_val == "expanded" and self._expandable:
            self._queue_header_collapse()
            return True
        if mode_val in ("bump", "preview"):
            self.sync_monitor()
            if self._expandable:
                self.module.on_before_expand()
                if hasattr(self.state, "click_bump_or_preview"):
                    self.state.click_bump_or_preview()
                if self._mode_is_expanded():
                    self._present_and_focus(True)
            elif hasattr(self.state, "click_bump_or_preview"):
                self.state.click_bump_or_preview()
            return True
        return False

    def _on_top_click(self, _widget, event) -> bool:
        if self._anim_interaction_locked:
            return True
        if getattr(event, "button", 1) != 1:
            return False
        if self._is_duplicate_click(event):
            return True
        return self._handle_surface_click(event)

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
        self._collapse_grace_until_us = GLib.get_monotonic_time() + 250_000
        self.show_preview_from_action(from_user_action=False)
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
        if not self._surface_hovered:
            return False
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
        if self._anim_interaction_locked:
            return True
        if getattr(event, "button", 1) != 1:
            return False
        if self._is_duplicate_click(event):
            return True
        return self._handle_surface_click(event)

    def _on_window_scroll(self, _widget, event) -> bool:
        if self._anim_interaction_locked:
            return True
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
            mode_val = self._mode_value()
            if self._mode_is_expanded() or (
                mode_val in ("compact", "preview") and self._desired_keyboard_mode != "none"
            ):
                self.coordinator.notify_focused(self.tab_id)
                self.state.set_focused(True)
        else:
            GLib.idle_add(self._check_focus_left)

    def _on_active_changed(self, *_args) -> None:
        if not self.is_active():
            GLib.idle_add(self._check_click_outside)

    def _check_focus_left(self) -> bool:
        if self._mode_is_expanded() and GLib.get_monotonic_time() < self._focus_grace_until_us:
            return False
        if not self.get_property("has-toplevel-focus"):
            self.state.set_focused(False)
        return False

    def _check_click_outside(self) -> bool:
        now = GLib.get_monotonic_time()
        if self._mode_is_expanded() and now < self._focus_grace_until_us:
            return False
        if now < self._collapse_grace_until_us:
            return False
        if not self.is_active() and not self.get_property("has-toplevel-focus") and not self._is_pointer_inside():
            self.state.click_outside()
        return False

    def _on_key_press(self, _widget, event) -> bool:
        if self._anim_interaction_locked:
            return True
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
            self._apply_expand_alt_cap(None)
            self._last_settled_expand_alt = None
        elif self._mode_is_expanded() and self.expanded_revealer is not None and self.expanded_revealer.get_child_revealed():
            if self.expanded_clip is not None and self._anim_from_expand_alt is None:
                ca = self.expanded_clip.get_allocation()
                settled = ca.height if self._panel_orientation == "v" else ca.width
                if settled > 10:
                    self._last_settled_expand_alt = int(settled)
            self._focus_after_expand()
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
        cap_w = min(self._safe_max_w, getattr(self.expanded_box, "_max_width", self._safe_max_w))
        return float(max(200, min(cap_w, exp_w)))

    def _walk_dropdowns(self, root: Gtk.Widget | None) -> list[UIDropdownList]:
        found: list[UIDropdownList] = []
        if root is None:
            return found
        stack: list[Gtk.Widget] = [root]
        while stack:
            w = stack.pop()
            if isinstance(w, UIDropdownList):
                found.append(w)
            elif isinstance(w, Gtk.Container):
                stack.extend(w.get_children())
        return found

    def _sync_dropdown_transitions(self, root: Gtk.Widget | None) -> None:
        dur = 0 if self._reduced_motion else self._transition_ms
        for dd in self._walk_dropdowns(root):
            dd.set_transition_duration(dur)

    def _any_dropdown_animating(self) -> bool:
        for dd in self._walk_dropdowns(self.expanded_box):
            try:
                if dd.body_revealer.get_transition_running():
                    return True
            except Exception:
                pass
        return False

    def _expanded_target_alt(self) -> float:
        if self._panel_orientation == "v":
            target_w = max(1, int(round(self._expanded_target_cross())))
            exp_h = (
                self.expanded_box.get_preferred_height_for_width(target_w)[1]
                if self.expanded_box is not None
                else 200
            )
            delta = sum(dd.projected_alt_delta(target_w) for dd in self._walk_dropdowns(self.expanded_box))
            return float(max(1, min(self._safe_max_h, int(exp_h) + int(delta))))
        exp_w = self.expanded_box.get_preferred_width()[1] if self.expanded_box is not None else 260
        return float(max(1, min(self._safe_max_w, exp_w)))

    def _current_cross_hint(self) -> float:
        if self._applied_expand_cross is not None:
            return float(self._applied_expand_cross)
        bump_w_px, bump_h_px = self.tab_config.bump_pixel_size()
        if self._panel_orientation == "h":
            if self.expanded_clip is not None and self.expanded_clip.get_visible():
                ah = self.expanded_clip.get_allocation().height
                if ah > 10:
                    return float(ah)
            top_h = self.top_stack.get_allocated_height()
            if top_h > 10:
                return float(top_h)
            return float(max(bump_h_px, self.top_stack.get_preferred_height()[1]))
        if self.expanded_clip is not None and self.expanded_clip.get_visible():
            aw = self.expanded_clip.get_allocation().width
            if aw > 10:
                return float(aw)
        top_w = self.top_stack.get_allocated_width()
        if top_w > 10:
            return float(top_w)
        return float(max(bump_w_px, self.top_stack.get_preferred_width()[1]))

    def _bump_cross_hint(self) -> float:
        bump_w_px, bump_h_px = self.tab_config.bump_pixel_size()
        return float(bump_h_px if self._panel_orientation == "h" else bump_w_px)

    def _preview_cross_hint(self) -> float:
        bump_w_px, bump_h_px = self.tab_config.bump_pixel_size()
        if self.preview_box is None:
            return float(bump_h_px if self._panel_orientation == "h" else bump_w_px)
        if self._panel_orientation == "h":
            return float(max(bump_h_px, self.preview_box.get_preferred_height()[1]))
        return float(max(bump_w_px, self.preview_box.get_preferred_width()[1]))

    def _apply_expand_cross_cap(self, cap: int | None) -> None:
        if self.expanded_clip is None or cap == self._applied_expand_cross:
            return
        self._applied_expand_cross = cap
        self.expanded_clip.set_size_cap(cap)

    def _apply_expand_alt_cap(self, cap: int | None) -> None:
        if self.expanded_clip is None or cap == self._applied_expand_alt:
            return
        self._applied_expand_alt = cap
        self.expanded_clip.set_alt_cap(cap)

    def _start_expanded_resize_anim(
        self,
        from_cross: float,
        to_cross: float,
        from_alt: float | None,
        to_alt: float | None,
    ) -> None:
        self._anim_from_border = self._applied_border
        self._anim_to_border = self._applied_border
        self._anim_from_padding = self._applied_padding
        self._anim_to_padding = self._applied_padding
        self._anim_from_radii = self._applied_radii
        self._anim_to_radii = self._applied_radii
        self._anim_from_hp = self._applied_hp
        self._anim_to_hp = self._applied_hp
        self._anim_from_edge_gap = self._applied_edge_gap
        self._anim_to_edge_gap = self._applied_edge_gap
        self._anim_from_expand_cross = float(from_cross)
        self._anim_to_expand_cross = float(to_cross)
        self._apply_expand_cross_cap(max(1, int(round(from_cross))))
        if from_alt is not None and to_alt is not None:
            self._anim_from_expand_alt = float(from_alt)
            self._anim_to_expand_alt = float(to_alt)
            self._apply_expand_alt_cap(max(1, int(round(from_alt))))
        else:
            self._anim_from_expand_alt = None
            self._anim_to_expand_alt = None
            self._apply_expand_alt_cap(None)
        now = GLib.get_monotonic_time()
        self._style_start_us = now
        self._style_end_us = now + self._transition_ms * 1000
        if self._transition_ms > 0:
            self._size_end_us = max(self._size_end_us, now + (self._transition_ms + 70) * 1000)
            self._hard_cap_us = max(self._hard_cap_us, now + (self._transition_ms + 300) * 1000)
            self._lock_anim_interaction()

    def _target_shell_style(
        self,
        *,
        padding: tuple[float, float, float, float],
        border: float,
        radii: tuple[float, float],
        hover_padding: float,
        edge_gap: float = 0.0,
        expand_from_cross: float | None = None,
        expand_to_cross: float | None = None,
    ) -> None:
        self._anim_from_border, self._anim_to_border = self._applied_border, float(border)
        self._anim_from_padding, self._anim_to_padding = self._applied_padding, padding
        self._anim_from_radii, self._anim_to_radii = self._applied_radii, radii
        self._anim_from_hp, self._anim_to_hp = self._applied_hp, float(hover_padding)
        self._anim_from_edge_gap, self._anim_to_edge_gap = self._applied_edge_gap, float(edge_gap)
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
        edge_gap = lerp(self._anim_from_edge_gap, self._anim_to_edge_gap, eased)
        self._applied_edge_gap = edge_gap
        self._apply_hover_padding(hp, edge_gap)

        if self._anim_from_expand_cross is not None and self._anim_to_expand_cross is not None:
            if self._mode_is_expanded():
                live_target = float(self._expanded_target_cross())
                self._anim_to_expand_cross = live_target
            else:
                live_target = self._anim_to_expand_cross
            if progress >= 1.0 and self._mode_is_expanded():
                self._apply_expand_cross_cap(max(1, int(round(live_target))))
                self._anim_from_expand_cross = None
                self._anim_to_expand_cross = None
            else:
                cur_cross = lerp(self._anim_from_expand_cross, live_target, eased)
                self._apply_expand_cross_cap(max(1, int(round(cur_cross))))

        if self._anim_from_expand_alt is not None and self._anim_to_expand_alt is not None:
            if self._mode_is_expanded():
                live_alt = float(self._expanded_target_alt())
                self._anim_to_expand_alt = live_alt
            else:
                live_alt = self._anim_to_expand_alt
            if progress >= 1.0 or not self._mode_is_expanded():
                self._apply_expand_alt_cap(None)
                if self._mode_is_expanded():
                    self._last_settled_expand_alt = max(1, int(round(live_alt)))
                self._anim_from_expand_alt = None
                self._anim_to_expand_alt = None
            else:
                cur_alt = lerp(self._anim_from_expand_alt, live_alt, eased)
                self._apply_expand_alt_cap(max(1, int(round(cur_alt))))

        if (final or progress >= 1.0) and self._mode_value() == "bump":
            self.shell.set_floating(False)
            self.shell.get_style_context().remove_class("floating")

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
        revealer_running = False
        if self.expanded_revealer is not None:
            try:
                revealer_running = bool(self.expanded_revealer.get_transition_running())
            except Exception:
                pass
        keep_going = (
            now < self._style_end_us
            or now < self._size_end_us
            or stack_running
            or revealer_running
            or self._any_dropdown_animating()
        ) and (now < self._hard_cap_us)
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
            self._apply_expand_alt_cap(None)
            self._last_settled_expand_alt = None
        self._sync_window_size()
        self.shell.queue_draw()
        return False

    def _lock_anim_interaction(self) -> None:
        self._anim_interaction_locked = True
        self.top_click_box.set_above_child(True)
        if self.expanded_shield is not None:
            self.expanded_shield.set_above_child(True)

    def _unlock_anim_interaction(self) -> None:
        was_locked = self._anim_interaction_locked
        self._anim_interaction_locked = False
        self.top_click_box.set_above_child(self._desired_top_above_child)
        if self.expanded_shield is not None:
            self.expanded_shield.set_above_child(False)
        if was_locked and self._mode_value() == "bump" and self._surface_hovered and self._pointer_in_shell():
            if not getattr(self.state, "hovered", False):
                self.state.set_hovered(True)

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
        if (
            self._mode_is_expanded()
            and self.expanded_clip is not None
            and self.expanded_box is not None
            and self.expanded_revealer is not None
            and self.expanded_revealer.get_reveal_child()
        ):
            self._sync_expanded_dynamic_height()
            target_cross = float(self._expanded_target_cross())
            target_alt = float(self._expanded_target_alt())
            cur_cross = (
                float(self._applied_expand_cross)
                if self._applied_expand_cross is not None
                else self._current_cross_hint()
            )
            anim_target_cross = (
                float(self._anim_to_expand_cross)
                if self._anim_to_expand_cross is not None
                else cur_cross
            )
            if self._applied_expand_alt is not None:
                cur_alt: float | None = float(self._applied_expand_alt)
            elif self._last_settled_expand_alt is not None:
                cur_alt = float(self._last_settled_expand_alt)
            else:
                ca = self.expanded_clip.get_allocation()
                alloc_alt = ca.height if self._panel_orientation == "v" else ca.width
                cur_alt = float(alloc_alt) if alloc_alt > 10 else None
            anim_target_alt = (
                float(self._anim_to_expand_alt)
                if self._anim_to_expand_alt is not None
                else cur_alt
            )
            cross_changed = abs(target_cross - anim_target_cross) >= 1.0
            alt_changed = cur_alt is not None and anim_target_alt is not None and abs(target_alt - anim_target_alt) >= 1.0
            if cross_changed or alt_changed:
                if self._transition_ms > 0:
                    self._start_expanded_resize_anim(
                        cur_cross,
                        target_cross,
                        cur_alt,
                        target_alt if cur_alt is not None else None,
                    )
                else:
                    self._apply_expand_cross_cap(max(1, int(round(target_cross))))
                    self._apply_expand_alt_cap(None)
                    self._last_settled_expand_alt = max(1, int(round(target_alt)))

        if self._size_idle_id is None:
            self._size_idle_id = GLib.idle_add(self._on_idle_size_sync)
        if self._transition_ms > 0:
            now = GLib.get_monotonic_time()
            if not self._anim_interaction_locked:
                self._size_end_us = max(self._size_end_us, now + (self._transition_ms + 70) * 1000)
                self._hard_cap_us = max(self._hard_cap_us, now + (self._transition_ms + 300) * 1000)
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
            edge_pad = max(0, self._applied_edge_gap_int)
            region = cairo.Region(
                cairo.RectangleInt(
                    max(0, sh.x + x_split - bw),
                    max(0, sh.y),
                    min(max(1, sh.width), x_mid + bw) + edge_pad,
                    max(1, sh.height),
                )
            )
            arm_w = max(1, x_split + bw)
            arm_h = max(1, y_bot - y_top)
            region.union(cairo.RectangleInt(max(0, sh.x), max(0, sh.y + y_top), arm_w, arm_h))
        else:
            edge_pad = max(0, self._applied_edge_gap_int) if self._edge == "left" else 0
            base_x = 0 if edge_pad > 0 else max(0, sh.x)
            region = cairo.Region(
                cairo.RectangleInt(
                    base_x,
                    max(0, sh.y),
                    (sh.x - base_x) + min(max(1, sh.width), x_mid + bw),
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

    def _sync_expanded_dynamic_height(self) -> None:
        if not self._mode_is_expanded():
            return
        workarea = self.niri.get_monitor_workarea_size(self._current_monitor)
        wa_h = workarea[1] if workarea is not None else 900
        _min_t, nat_top = self.top_stack.get_preferred_height()
        used = self.tab_config.margin_top + self.tab_config.margin_bottom + (nat_top if self._edge in ("top", "bottom") else 0) + 64
        self.module.on_dynamic_height(max(120, wa_h - used))

    def _sync_window_size(self) -> None:
        self._sync_expanded_dynamic_height()

        _min_w, nat_w = self.event_box.get_preferred_width()
        _min_h, nat_h = self.event_box.get_preferred_height_for_width(max(1, nat_w))
        target = (max(1, nat_w), max(1, nat_h))
        self._apply_window_margins(size=target)
        cur_w, cur_h = self.get_size()
        if target != self._last_window_size or (cur_w, cur_h) != target:
            self._last_window_size = target
            self.set_default_size(target[0], target[1])
            self.resize(target[0], target[1])
            self.shell.queue_draw()
        if (
            self._mode_is_expanded()
            and self.expanded_clip is not None
            and self.expanded_revealer is not None
            and self.expanded_revealer.get_reveal_child()
            and self._anim_from_expand_alt is None
            and not self._any_dropdown_animating()
        ):
            ca = self.expanded_clip.get_allocation()
            live_alt = ca.height if self._panel_orientation == "v" else ca.width
            if live_alt > 10 and (self.expanded_revealer.get_child_revealed() or self._last_settled_expand_alt is None):
                self._last_settled_expand_alt = int(live_alt)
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
            self._desired_keyboard_mode = pres.keyboard_mode
            self.keyboard_mode = pres.keyboard_mode
        else:
            kb_mode = "on-demand" if pres.expanded else "none"
            self._desired_keyboard_mode = kb_mode
            self.keyboard_mode = kb_mode

        self._desired_top_above_child = pres.top_click_above_child
        if prev_mode != mode_val:
            if prev_mode is not None and self._transition_ms > 0:
                now_us = GLib.get_monotonic_time()
                self._size_end_us = max(self._size_end_us, now_us + (self._transition_ms + 70) * 1000)
                self._hard_cap_us = now_us + (self._transition_ms + 300) * 1000
                self._lock_anim_interaction()
            else:
                self._unlock_anim_interaction()

        ctx = self.shell.get_style_context()
        for cls in ALL_SHELL_CLASSES:
            ctx.remove_class(cls)
        for cls in pres.style_classes:
            ctx.add_class(cls)

        keep_floating_collapsing = (
            mode_val == "bump"
            and prev_mode is not None
            and prev_mode != "bump"
            and self._transition_ms > 0
            and self._is_floating_enabled()
        )
        is_floating = (mode_val != "bump" and self._is_floating_enabled()) or keep_floating_collapsing
        self.shell.set_floating(is_floating)
        if is_floating:
            ctx.add_class("floating")

        if pres.enable_1s_tick:
            self._start_visible_timers()
        else:
            self._stop_visible_timers()

        expand_from_cross: float | None = None
        expand_to_cross: float | None = None

        def _collapse_expanded() -> None:
            nonlocal expand_from_cross, expand_to_cross
            self._anim_from_expand_alt = None
            self._anim_to_expand_alt = None
            self._last_settled_expand_alt = None
            if prev_mode == "expanded" and self._transition_ms > 0 and self.expanded_clip is not None:
                self._apply_expand_alt_cap(None)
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
                    self._apply_expand_alt_cap(None)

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
                    edge_gap=0.0,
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
            self._sync_expanded_dynamic_height()
            target_exp = float(self._expanded_target_cross())
            if prev_mode is not None and prev_mode != "expanded" and self._transition_ms > 0:
                expand_from_cross = pre_cross
                expand_to_cross = target_exp
            elif prev_mode != "expanded" or self._transition_ms <= 0:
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
                edge_gap=float(self._effective_floating_gap()),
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
            compact_idle_ms=ctx.config.durations.compact_idle_ms,
            has_preview=self.has_preview,
            expandable=self.expandable,
            on_change=on_change,
            on_expanded=coordinator.notify_expanded,
            on_capture_focus=ctx.niri.capture_focused_window,
            on_restore_focus=ctx.niri.restore_focused_window,
        )
        coordinator.register(self.module_id, sm)
        return sm
