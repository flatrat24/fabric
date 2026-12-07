"""Primitive unified UI elements: Text, Button, Pill, Color indicators, Divider, and MediaImage."""

from __future__ import annotations

import math
import os
import weakref
from typing import Any, Callable, Literal, Sequence

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

from fabric.widgets.box import Box
from fabric.widgets.button import Button
from fabric.widgets.label import Label

from .style import ElementStyle, apply_element_style, apply_style_classes, parse_hex_rgb


def apply_tabular_numerals(label: Gtk.Label) -> None:
    """Apply OpenType tabular-nums (`tnum=1`) to prevent layout jitter on numeric updates."""
    try:
        attrs = label.get_attributes() or Pango.AttrList()
        attrs.insert(Pango.attr_font_features_new("tnum=1"))
        label.set_attributes(attrs)
    except Exception:
        pass


def set_accessible_name(widget: Gtk.Widget, name: str) -> None:
    """Assign an accessible name to icon-only or interactive controls."""
    try:
        atk_obj = widget.get_accessible()
        if atk_obj is not None:
            atk_obj.set_name(name)
    except Exception:
        pass


def _trace_rounded_rect(
    cr: cairo.Context, x: float, y: float, w: float, h: float, radius: float
) -> None:
    r = max(0.0, min(float(radius), w * 0.5, h * 0.5))
    if r <= 0.0:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -0.5 * math.pi, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, 0.5 * math.pi)
    cr.arc(x + r, y + h - r, r, 0.5 * math.pi, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


TRASH_ICON = "\uf1f8"
DISMISS_ICON = "\uf00d"

_VALID_SCROLL_MODES = ("always", "hover", "never")
_GLOBAL_ELLIPSIZE_SCROLL_MODE: str = "always"
_ACTIVE_UITEXTS: weakref.WeakSet[UIText] = weakref.WeakSet()


def get_global_ellipsize_scroll_mode() -> str:
    """Return the active global marquee scroll policy for ellipsized `UIText` labels."""
    return _GLOBAL_ELLIPSIZE_SCROLL_MODE


def set_global_ellipsize_scroll_mode(mode: str) -> None:
    """Set global marquee scroll mode (`always`, `hover`, or `never`) for all `UIText` widgets."""
    global _GLOBAL_ELLIPSIZE_SCROLL_MODE
    cleaned = str(mode or "always").strip().lower()
    _GLOBAL_ELLIPSIZE_SCROLL_MODE = cleaned if cleaned in _VALID_SCROLL_MODES else "always"
    for lbl in list(_ACTIVE_UITEXTS):
        try:
            lbl._on_scroll_policy_changed()
        except Exception:
            pass


_TEXT_ROLE_CLASS: dict[str, str] = {
    "header": "panel-header",
    "title": "panel-title",
    "subtitle": "panel-subtitle",
    "body": "ui-text-body",
    "muted": "panel-muted",
    "caption": "ui-text-caption",
}


class UIText(Label):
    """Unified label supporting semantic roles, tabular digits, ellipsized marquee scroll, and ink centering."""

    _SCROLL_GAP_PX = 32.0
    _SCROLL_STEP_PX = 1.15
    _SCROLL_INTERVAL_MS = 33
    _SCROLL_INITIAL_DWELL_TICKS = 24

    def __init__(
        self,
        text: str = "",
        *,
        name: str | None = None,
        role: Literal["header", "title", "subtitle", "body", "muted", "caption"] | None = None,
        css_class: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        wrap: bool = False,
        max_chars: int = 44,
        ellipsize: bool = False,
        scroll_mode: Literal["always", "hover", "never"] | None = None,
        tabular: bool = False,
        xalign: float = 0.0,
        yalign: float = 0.5,
        h_expand: bool = False,
        center_ink: bool = False,
        center_vertical: bool = True,
        angle: float = 0.0,
        **kwargs,
    ):
        super().__init__(label=text, name=name, h_expand=h_expand, **kwargs)
        self._center_ink = bool(center_ink)
        self._center_vertical = bool(center_vertical)
        self._wrap = bool(wrap)
        self._max_chars = int(max_chars)
        self._ellipsize = bool(ellipsize)
        cleaned_override = str(scroll_mode).strip().lower() if scroll_mode is not None else None
        self._scroll_mode_override: str | None = (
            cleaned_override if cleaned_override in _VALID_SCROLL_MODES else None
        )
        self._scroll_timer_id: int | None = None
        self._scroll_offset: float = 0.0
        self._scroll_pause_ticks: int = self._SCROLL_INITIAL_DWELL_TICKS
        self._scroll_hovered: bool = False
        self._hover_target: Gtk.Widget | None = None
        self._hover_sigs: list[int] = []
        self._unwrapped_cache_key: tuple[str, int] | None = None
        self._unwrapped_layout: Pango.Layout | None = None
        self._unwrapped_width: int = 0
        self._last_alloc_w: int = -1
        self._scroll_content_key: tuple[str, str] | None = None

        ctx = self.get_style_context()
        ctx.add_class("ui-text")
        if role and role in _TEXT_ROLE_CLASS:
            ctx.add_class(_TEXT_ROLE_CLASS[role])
        if css_class:
            ctx.add_class(css_class)
        apply_style_classes(self, style_classes)
        if tabular:
            ctx.add_class("tabular")
            apply_tabular_numerals(self)

        self.set_xalign(xalign)
        self.set_yalign(yalign)
        if angle:
            self.set_angle(angle)
        self._sync_wrap_ellipsize()
        if style is not None:
            apply_element_style(self, style)

        _ACTIVE_UITEXTS.add(self)
        self.connect("notify::label", self._on_label_or_style_changed)
        self.connect("style-updated", self._on_label_or_style_changed)
        self.connect("size-allocate", self._on_size_allocate_scroll)
        self.connect("map", self._on_scroll_map)
        self.connect("unmap", self._on_scroll_unmap)
        self.connect("destroy", self._on_scroll_destroy)

    @property
    def ellipsize_scroll_mode(self) -> str:
        if self._scroll_mode_override is not None:
            return self._scroll_mode_override
        return _GLOBAL_ELLIPSIZE_SCROLL_MODE

    def set_scroll_mode(self, mode: Literal["always", "hover", "never"] | None) -> None:
        cleaned = str(mode).strip().lower() if mode is not None else None
        self._scroll_mode_override = cleaned if cleaned in _VALID_SCROLL_MODES else None
        self._on_scroll_policy_changed()

    def _current_scroll_content_key(self) -> tuple[str, str]:
        text = self.get_text() or ""
        try:
            ctx = self.get_pango_context()
            fd = ctx.get_font_description() if ctx is not None else None
            font_str = fd.to_string() if fd is not None else ""
        except Exception:
            font_str = ""
        return (text, font_str)

    def _on_label_or_style_changed(self, *_args) -> None:
        key = self._current_scroll_content_key()
        if self._scroll_content_key == key:
            return
        self._scroll_content_key = key
        self._unwrapped_cache_key = None
        self._unwrapped_layout = None
        self._unwrapped_width = 0
        self._scroll_offset = 0.0
        self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
        self._reconcile_scroll_state()

    def _on_size_allocate_scroll(self, _w, alloc: Gdk.Rectangle) -> None:
        if self._last_alloc_w < 0 or abs(alloc.width - self._last_alloc_w) > 2:
            self._last_alloc_w = alloc.width
            self._scroll_offset = 0.0
            self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
            self._reconcile_scroll_state()
        else:
            self._last_alloc_w = alloc.width

    def _on_scroll_policy_changed(self) -> None:
        self._scroll_offset = 0.0
        self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
        self._unbind_hover_target()
        if self.get_mapped() and self.ellipsize_scroll_mode == "hover":
            self._bind_hover_target()
        self._reconcile_scroll_state()
        self.queue_draw()

    def _on_scroll_map(self, *_args) -> None:
        if self.ellipsize_scroll_mode == "hover":
            self._bind_hover_target()
        self._reconcile_scroll_state()

    def _on_scroll_unmap(self, *_args) -> None:
        self._stop_scroll_timer()
        self._scroll_hovered = False
        self._scroll_offset = 0.0

    def _on_scroll_destroy(self, *_args) -> None:
        self._stop_scroll_timer()
        self._unbind_hover_target()

    def _bind_hover_target(self) -> None:
        if self._hover_target is not None:
            return
        anc = self.get_parent()
        target: Gtk.Widget | None = None
        while anc is not None:
            if isinstance(anc, (Gtk.EventBox, Gtk.Button, Gtk.Window)):
                target = anc
                break
            anc = anc.get_parent()
        if target is None:
            return
        try:
            target.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            s1 = target.connect("enter-notify-event", self._on_hover_enter)
            s2 = target.connect("leave-notify-event", self._on_hover_leave)
            self._hover_target = target
            self._hover_sigs = [s1, s2]
        except Exception:
            self._hover_target = None
            self._hover_sigs.clear()

    def _unbind_hover_target(self) -> None:
        target = getattr(self, "_hover_target", None)
        sigs = getattr(self, "_hover_sigs", ())
        if target is not None:
            for sid in sigs:
                try:
                    target.disconnect(sid)
                except Exception:
                    pass
        self._hover_target = None
        if hasattr(self, "_hover_sigs"):
            self._hover_sigs.clear()

    def _on_hover_enter(self, _w, event) -> bool:
        if getattr(event, "detail", None) == Gdk.NotifyType.INFERIOR:
            return False
        if not self._scroll_hovered:
            self._scroll_hovered = True
            self._scroll_offset = 0.0
            self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
            self._reconcile_scroll_state()
            self.queue_draw()
        return False

    def _on_hover_leave(self, _w, event) -> bool:
        if getattr(event, "detail", None) == Gdk.NotifyType.INFERIOR:
            return False
        if self._scroll_hovered:
            self._scroll_hovered = False
            self._scroll_offset = 0.0
            self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
            self._stop_scroll_timer()
            self.queue_draw()
        return False

    def _measure_unwrapped(self) -> tuple[Pango.Layout | None, int]:
        if self._wrap or not self._ellipsize or self._center_ink:
            return (None, 0)
        base = self.get_layout()
        if base is None:
            return (None, 0)
        text = self.get_text() or ""
        font_desc = base.get_font_description()
        key = (text, hash(font_desc.to_string()) if font_desc is not None else 0)
        if self._unwrapped_cache_key == key and self._unwrapped_layout is not None:
            return (self._unwrapped_layout, self._unwrapped_width)
        layout = base.copy()
        layout.set_ellipsize(Pango.EllipsizeMode.NONE)
        layout.set_width(-1)
        w, _h = layout.get_pixel_size()
        self._unwrapped_cache_key = key
        self._unwrapped_layout = layout
        self._unwrapped_width = int(w)
        return (layout, int(w))

    def _should_animate_scroll(self) -> bool:
        if self._wrap or not self._ellipsize or self._center_ink:
            return False
        mode = self.ellipsize_scroll_mode
        if mode == "never":
            return False
        if mode == "hover" and not self._scroll_hovered:
            return False
        alloc_w = self.get_allocated_width()
        if alloc_w <= 4:
            return False
        _layout, full_w = self._measure_unwrapped()
        return full_w > alloc_w

    def _reconcile_scroll_state(self) -> None:
        if self.get_mapped() and self.get_visible() and self._should_animate_scroll():
            if self._scroll_timer_id is None:
                self._scroll_timer_id = GLib.timeout_add(
                    self._SCROLL_INTERVAL_MS, self._on_scroll_tick
                )
        else:
            self._stop_scroll_timer()

    def _stop_scroll_timer(self) -> None:
        tid = getattr(self, "_scroll_timer_id", None)
        if tid is not None:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            self._scroll_timer_id = None

    def _on_scroll_tick(self) -> bool:
        if not self.get_mapped() or not self.get_visible() or not self._should_animate_scroll():
            self._scroll_timer_id = None
            return False
        _layout, full_w = self._measure_unwrapped()
        if full_w <= max(1, self.get_allocated_width()):
            self._scroll_offset = 0.0
            self._scroll_timer_id = None
            return False
        if self._scroll_pause_ticks > 0:
            self._scroll_pause_ticks -= 1
            return True
        cycle = float(full_w) + self._SCROLL_GAP_PX
        self._scroll_offset += self._SCROLL_STEP_PX
        if self._scroll_offset >= cycle:
            self._scroll_offset = 0.0
            self._scroll_pause_ticks = self._SCROLL_INITIAL_DWELL_TICKS
        self.queue_draw()
        return True

    def _sync_wrap_ellipsize(self) -> None:
        if self._wrap:
            self.set_line_wrap(True)
            self.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.set_ellipsize(Pango.EllipsizeMode.NONE)
            self.set_max_width_chars(self._max_chars)
        elif self._ellipsize:
            self.set_line_wrap(False)
            self.set_ellipsize(Pango.EllipsizeMode.END)
            self.set_max_width_chars(self._max_chars)
        else:
            self.set_line_wrap(False)
            self.set_ellipsize(Pango.EllipsizeMode.NONE)
            self.set_max_width_chars(-1)

    def set_wrapping(self, wrap: bool, *, ellipsize: bool | None = None, max_chars: int | None = None) -> None:
        """Dynamically switch wrapping / ellipsizing (e.g. when a Card expands live)."""
        self._wrap = bool(wrap)
        if ellipsize is not None:
            self._ellipsize = bool(ellipsize)
        if max_chars is not None:
            self._max_chars = int(max_chars)
        self._sync_wrap_ellipsize()
        self._unwrapped_cache_key = None
        self._reconcile_scroll_state()
        self.queue_resize()

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)

    def do_get_preferred_width(self) -> tuple[int, int]:
        min_w, nat_w = Label.do_get_preferred_width(self)
        if self._center_ink:
            layout = self.get_layout()
            if layout is not None:
                ink, _log = layout.get_pixel_extents()
                min_w = max(min_w, ink.width)
                nat_w = max(nat_w, ink.width)
        return min_w, nat_w

    def do_get_preferred_height(self) -> tuple[int, int]:
        min_h, nat_h = Label.do_get_preferred_height(self)
        if self._center_ink:
            layout = self.get_layout()
            if layout is not None:
                ink, _log = layout.get_pixel_extents()
                min_h = max(min_h, ink.height)
                nat_h = max(nat_h, ink.height)
        return min_h, nat_h

    def do_draw(self, cr: cairo.Context) -> bool:
        if self._center_ink:
            layout = self.get_layout()
            if layout is None:
                return Label.do_draw(self, cr)
            alloc = self.get_allocation()
            ink, log = layout.get_pixel_extents()
            if ink.width <= 0 or ink.height <= 0:
                return Label.do_draw(self, cr)
            x = (alloc.width - ink.width) * 0.5 - ink.x
            y = (
                (alloc.height - ink.height) * 0.5 - ink.y
                if self._center_vertical
                else (alloc.height - log.height) * 0.5 - log.y
            )
            Gtk.render_layout(self.get_style_context(), cr, x, y, layout)
            return False

        if self._should_animate_scroll():
            layout, full_w = self._measure_unwrapped()
            alloc = self.get_allocation()
            if layout is not None and full_w > alloc.width > 0:
                self._reconcile_scroll_state()
                _ink, log = layout.get_pixel_extents()
                ly = (alloc.height - log.height) * float(self.get_yalign()) - log.y
                ctx = self.get_style_context()
                cr.save()
                cr.rectangle(0.0, 0.0, float(alloc.width), float(alloc.height))
                cr.clip()
                Gtk.render_layout(ctx, cr, -self._scroll_offset, ly, layout)
                wrap_x = float(full_w) + self._SCROLL_GAP_PX - self._scroll_offset
                if wrap_x < float(alloc.width):
                    Gtk.render_layout(ctx, cr, wrap_x, ly, layout)
                cr.restore()
                return False

        return Label.do_draw(self, cr)


class CenteredLabel(UIText):
    """Label that centers its rendered glyph ink bounds inside its allocation."""

    def __init__(self, text: str = "", *, center_vertical: bool = True, **kwargs):
        super().__init__(
            text=text,
            center_ink=True,
            center_vertical=center_vertical,
            **kwargs,
        )


_BUTTON_VARIANT_CLASSES: dict[str, tuple[str, ...]] = {
    "action": ("action-btn",),
    "compact": ("action-btn", "compact-ctrl"),
    "icon": ("ui-icon-btn",),
    "tile": ("ui-tile-btn",),
    "plain": (),
}


class UIButton(Button):
    """Unified button supporting action, compact, icon, and tile variants plus per-instance styling."""

    def __init__(
        self,
        label: str = "",
        *,
        name: str | None = None,
        variant: Literal["action", "compact", "icon", "tile", "plain"] = "action",
        orientation: Literal["h", "v"] = "h",
        icon: str | Gtk.Widget | None = None,
        child: Gtk.Widget | None = None,
        center_ink: bool = True,
        center_vertical: bool = True,
        spacing: int = 4,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        tooltip: str | None = None,
        accessible_name: str | None = None,
        focusable: bool = False,
        on_clicked: Callable[..., Any] | None = None,
        on_hover_enter: Callable[..., Any] | None = None,
        on_hover_leave: Callable[..., Any] | None = None,
        **kwargs,
    ):
        self._label_widget: CenteredLabel | None = None
        self._icon_widget: Gtk.Widget | None = None
        self._content_box: Box | None = None

        resolved_child: Gtk.Widget
        if child is not None:
            resolved_child = child
        elif icon is not None and label:
            self._icon_widget = (
                CenteredLabel(icon, center_vertical=center_vertical)
                if isinstance(icon, str)
                else icon
            )
            self._label_widget = CenteredLabel(label, center_vertical=center_vertical)
            if not center_ink:
                self._label_widget._center_ink = False
            self._content_box = Box(
                orientation=orientation,
                spacing=spacing,
                h_align="center",
                v_align="center",
                children=[self._icon_widget, self._label_widget],
            )
            resolved_child = self._content_box
        elif icon is not None:
            if isinstance(icon, str):
                self._label_widget = CenteredLabel(icon, center_vertical=center_vertical)
                if not center_ink:
                    self._label_widget._center_ink = False
                resolved_child = self._label_widget
            else:
                self._icon_widget = icon
                resolved_child = icon
        else:
            self._label_widget = CenteredLabel(label, center_vertical=center_vertical)
            if not center_ink:
                self._label_widget._center_ink = False
            resolved_child = self._label_widget

        classes = ["ui-btn", *_BUTTON_VARIANT_CLASSES.get(variant, ()), *style_classes]
        btn_kwargs = dict(kwargs)
        if on_clicked is not None:
            btn_kwargs["on_clicked"] = on_clicked
        super().__init__(
            name=name,
            child=resolved_child,
            style_classes=classes,
            **btn_kwargs,
        )
        self.set_can_focus(focusable)
        self.set_focus_on_click(False)
        if tooltip:
            self.set_tooltip_text(tooltip)
        if accessible_name:
            set_accessible_name(self, accessible_name)
        if style is not None:
            apply_element_style(self, style)
        if on_hover_enter is not None or on_hover_leave is not None:
            self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            if on_hover_enter is not None:
                self.connect("enter-notify-event", on_hover_enter)
            if on_hover_leave is not None:
                self.connect("leave-notify-event", on_hover_leave)

    def set_label(self, label: str) -> None:
        if self._label_widget is not None:
            self._label_widget.set_label(label)

    def get_label(self) -> str:
        if self._label_widget is not None:
            return self._label_widget.get_label()
        return ""

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)

    def set_state_classes(
        self,
        active_classes: Sequence[str],
        *,
        all_states: Sequence[str] = ("good", "bad", "neutral", "focused", "active", "occupied", "empty", "urgent", "selected", "hovered", "muted", "danger"),
    ) -> None:
        ctx = self.get_style_context()
        for cls in all_states:
            ctx.remove_class(cls)
        for cls in active_classes:
            if cls:
                ctx.add_class(cls)


class CenteredButton(UIButton):
    """Backwards-compatible alias for `UIButton` with ink-centered label."""

    def __init__(self, label: str = "", *, center_vertical: bool = True, **kwargs):
        kwargs.setdefault("variant", "plain")
        super().__init__(
            label=label,
            center_ink=True,
            center_vertical=center_vertical,
            **kwargs,
        )


class ColorDot(Gtk.Box):
    """Crisp anti-aliased colored dot (windowless so parent buttons keep 100% hover/click input)."""

    def __init__(
        self,
        hex_color: str,
        *,
        diameter: int = 8,
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__()
        if name:
            self.set_name(name)
        self._rgb = parse_hex_rgb(hex_color)
        self._diameter = max(4, int(diameter))
        self.set_size_request(self._diameter + 2, self._diameter + 2)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        apply_style_classes(self, ("ui-color-dot", *style_classes))
        if style is not None:
            apply_element_style(self, style)
        self.connect("draw", self._on_draw)

    def set_color(self, hex_color: str) -> None:
        rgb = parse_hex_rgb(hex_color)
        if rgb != self._rgb:
            self._rgb = rgb
            self.queue_draw()

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cx = alloc.width * 0.5
        cy = alloc.height * 0.5
        rad = min(alloc.width, alloc.height, float(self._diameter)) * 0.5
        cr.set_source_rgb(*self._rgb)
        cr.arc(cx, cy, max(1.5, rad), 0.0, 2.0 * math.pi)
        cr.fill()
        return False


class ColorAccentBar(Gtk.Box):
    """Rounded color accent stripe supporting vertical (`v`) and horizontal (`h`) orientations."""

    def __init__(
        self,
        hex_color: str,
        *,
        thickness: int = 4,
        min_length: int = 18,
        orientation: Literal["v", "h"] = "v",
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__()
        if name:
            self.set_name(name)
        self._rgb = parse_hex_rgb(hex_color)
        self._orientation = "h" if orientation == "h" else "v"
        self._thickness = max(2, int(thickness))
        self._min_length = max(6, int(min_length))
        self._sync_geometry()
        apply_style_classes(self, ("ui-accent-bar", *style_classes))
        if style is not None:
            apply_element_style(self, style)
        self.connect("draw", self._on_draw)

    def _sync_geometry(self) -> None:
        if self._orientation == "h":
            self.set_size_request(self._min_length, self._thickness)
            self.set_hexpand(True)
            self.set_vexpand(False)
        else:
            self.set_size_request(self._thickness, self._min_length)
            self.set_hexpand(False)
            self.set_vexpand(True)

    def set_color(self, hex_color: str) -> None:
        rgb = parse_hex_rgb(hex_color)
        if rgb != self._rgb:
            self._rgb = rgb
            self.queue_draw()

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 0 or h <= 0:
            return False
        r = min(w * 0.5, h * 0.5, 2.5)
        cr.set_source_rgb(*self._rgb)
        _trace_rounded_rect(cr, 0.0, 0.0, w, h, r)
        cr.fill()
        return False


class UIPill(Box):
    """Compact rounded status/tag pill with optional color dot and semantic status classes."""

    def __init__(
        self,
        text: str = "",
        *,
        variant: str | None = None,
        dot_color: str | None = None,
        orientation: Literal["h", "v"] = "h",
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__(
            name=name,
            orientation=orientation,
            spacing=4,
            h_align="center",
            v_align="center",
        )
        ctx = self.get_style_context()
        ctx.add_class("ui-pill")
        ctx.add_class("state-pill")
        if variant:
            ctx.add_class(variant)
        apply_style_classes(self, style_classes)

        self.dot: ColorDot | None = None
        if dot_color is not None:
            self.dot = ColorDot(dot_color, diameter=6)
            self.add(self.dot)

        self.label = UIText(
            text,
            css_class="ui-pill-label",
            xalign=0.5,
            yalign=0.5,
        )
        self.add(self.label)
        if style is not None:
            apply_element_style(self, style)

    def set_text(self, text: str) -> None:
        self.label.set_label(text)

    def set_variant(self, variant: str | None) -> None:
        ctx = self.get_style_context()
        for cls in ("online", "offline", "focused", "active", "urgent", "unavailable", "unknown", "neutral"):
            ctx.remove_class(cls)
        if variant:
            ctx.add_class(variant)

    def set_dot_color(self, hex_color: str | None) -> None:
        if hex_color is None:
            if self.dot is not None:
                self.dot.hide()
            return
        if self.dot is None:
            self.dot = ColorDot(hex_color, diameter=6)
            self.pack_start(self.dot, False, False, 0)
            self.reorder_child(self.dot, 0)
        else:
            self.dot.set_color(hex_color)
        self.dot.show()

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)


class UIDivider(Gtk.Separator):
    """Theme-consistent horizontal or vertical divider."""

    def __init__(
        self,
        *,
        orientation: Literal["h", "v"] = "h",
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        no_show_all: bool = False,
    ):
        gtk_ori = (
            Gtk.Orientation.VERTICAL if orientation == "v" else Gtk.Orientation.HORIZONTAL
        )
        super().__init__(orientation=gtk_ori)
        if name:
            self.set_name(name)
        apply_style_classes(self, ("ui-divider", f"orientation-{orientation}", *style_classes))
        if no_show_all:
            self.set_no_show_all(True)
        if style is not None:
            apply_element_style(self, style)

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)


_APP_ICON_CACHE: dict[tuple[str, int], GdkPixbuf.Pixbuf | None] = {}


def resolve_app_pixbuf(app_id: str, size: int) -> GdkPixbuf.Pixbuf | None:
    """Resolve and cache a themed icon pixbuf for an application ID or desktop entry."""
    from gi.repository import Gio

    key = ((app_id or "").strip().lower(), int(size))
    if key in _APP_ICON_CACHE:
        return _APP_ICON_CACHE[key]

    theme = Gtk.IconTheme.get_default()
    pb: GdkPixbuf.Pixbuf | None = None
    raw = (app_id or "").strip()

    if theme is not None and raw:
        candidates = [raw, raw.lower()]
        if "." in raw:
            candidates.append(raw.rsplit(".", 1)[-1].lower())
        if raw.endswith(".desktop"):
            candidates.append(raw[:-8].lower())

        for name in candidates:
            if name and theme.has_icon(name):
                try:
                    pb = theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    if pb is not None:
                        break
                except Exception:
                    pass

        if pb is None:
            for desktop_name in (raw if raw.endswith(".desktop") else f"{raw}.desktop", f"{raw.lower()}.desktop"):
                try:
                    app_info = Gio.DesktopAppInfo.new(desktop_name)
                    if app_info is not None and (gicon := app_info.get_icon()) is not None:
                        info = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                        if info is not None:
                            pb = info.load_icon()
                            if pb is not None:
                                break
                except Exception:
                    pass

        if pb is None:
            try:
                matches = Gio.DesktopAppInfo.search(raw)
                for group in matches:
                    if not group:
                        continue
                    app_info = Gio.DesktopAppInfo.new(group[0])
                    if app_info is not None and (gicon := app_info.get_icon()) is not None:
                        info = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                        if info is not None:
                            pb = info.load_icon()
                            if pb is not None:
                                break
                    if pb is not None:
                        break
            except Exception:
                pass

    if pb is None and theme is not None:
        for fallback in ("application-x-executable", "window", "utilities-terminal"):
            if theme.has_icon(fallback):
                try:
                    pb = theme.load_icon(fallback, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    if pb is not None:
                        break
                except Exception:
                    pass

    _APP_ICON_CACHE[key] = pb
    return pb


def load_notification_pixbuf(
    icon_ref: str, size: int = 24, icon_pixbuf: Any = None
) -> GdkPixbuf.Pixbuf | None:
    """Resolve a notification icon reference (local path, theme name, or pixbuf) to a GdkPixbuf."""
    if icon_ref:
        if os.path.isfile(icon_ref):
            try:
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_ref, size, size, True)
            except Exception:
                return None
        theme = Gtk.IconTheme.get_default()
        if theme is not None and theme.has_icon(icon_ref):
            try:
                return theme.load_icon(icon_ref, size, Gtk.IconLookupFlags.FORCE_SIZE)
            except Exception:
                return None
    if icon_pixbuf is not None:
        try:
            return icon_pixbuf.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR) or icon_pixbuf
        except Exception:
            return None
    return None


class _RoundedMediaCanvas(Gtk.DrawingArea):
    """Windowless Cairo drawing surface that cover-scales and forcibly clips images to rounded corners."""

    def __init__(
        self,
        *,
        width: int,
        height: int,
        border_radius: float = 10.0,
        fit: Literal["cover", "contain"] = "cover",
        draw_frame: bool = True,
        style_widget: Gtk.Widget | None = None,
    ):
        super().__init__()
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        self._border_radius = max(0.0, float(border_radius))
        self._fit: Literal["cover", "contain"] = fit
        self._draw_frame = bool(draw_frame)
        self._style_widget = style_widget
        self._mockup_mode = False
        self._mockup_header_height = 24
        self._source_pixbuf: GdkPixbuf.Pixbuf | None = None
        self._scaled_cache_key: tuple[int, int, int, str] | None = None
        self._scaled_cache: GdkPixbuf.Pixbuf | None = None
        self.set_size_request(self._width, self._height)
        self.connect("draw", self._on_draw)
        self.show()

    def set_mockup_mode(self, enabled: bool, *, header_height: int = 24) -> None:
        self._mockup_mode = bool(enabled)
        self._mockup_header_height = max(12, int(header_height))
        self.queue_draw()

    def set_pixbuf(
        self,
        pixbuf: GdkPixbuf.Pixbuf | None,
        *,
        fit: Literal["cover", "contain"] | None = None,
    ) -> None:
        if fit is not None:
            self._fit = fit
        self._source_pixbuf = pixbuf
        self._scaled_cache_key = None
        self._scaled_cache = None
        self.queue_draw()

    def set_size(self, width: int, height: int) -> None:
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        self._scaled_cache_key = None
        self._scaled_cache = None
        self.set_size_request(self._width, self._height)
        self.queue_resize()
        self.queue_draw()

    def _get_scaled_pixbuf(self, target_w: int, target_h: int) -> GdkPixbuf.Pixbuf | None:
        pb = self._source_pixbuf
        if pb is None:
            return None
        sw = pb.get_width()
        sh = pb.get_height()
        if sw <= 0 or sh <= 0 or target_w <= 0 or target_h <= 0:
            return None
        key = (id(pb), target_w, target_h, self._fit)
        if self._scaled_cache_key == key and self._scaled_cache is not None:
            return self._scaled_cache
        if self._fit == "cover":
            scale = max(target_w / float(sw), target_h / float(sh))
            nw = max(target_w, int(math.ceil(sw * scale)))
            nh = max(target_h, int(math.ceil(sh * scale)))
        else:
            scale = min(target_w / float(sw), target_h / float(sh))
            nw = max(1, int(round(sw * scale)))
            nh = max(1, int(round(sh * scale)))
        if nw == sw and nh == sh:
            scaled = pb
        else:
            scaled = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR) or pb
        self._scaled_cache_key = key
        self._scaled_cache = scaled
        return scaled

    @staticmethod
    def _resolve_border_props(ctx: Gtk.StyleContext, state: Gtk.StateFlags) -> tuple[float, Gdk.RGBA, float]:
        bw = 0.0
        for prop in ("border-top-width", "border-left-width", "border-right-width", "border-bottom-width"):
            try:
                val = ctx.get_property(prop, state)
                if isinstance(val, (int, float)) and val > 0:
                    bw = float(val)
                    break
            except Exception:
                pass
        radius = 0.0
        col = ctx.get_border_color(state)
        for prop in ("border-top-color", "border-left-color", "border-right-color", "border-bottom-color"):
            try:
                c = ctx.get_property(prop, state)
                if isinstance(c, Gdk.RGBA) and c.alpha > 0.0:
                    col = c
                    break
            except Exception:
                pass
        return bw, col, radius

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 1.0 or h <= 1.0:
            return False

        style_widget = self._style_widget
        if style_widget is None:
            parent = self.get_parent()
            style_widget = parent.get_parent() if isinstance(parent, Gtk.Overlay) else parent
            if style_widget is None:
                style_widget = self
        ctx = style_widget.get_style_context()
        state = ctx.get_state()
        bg = ctx.get_background_color(state)
        css_bw, border_col, css_rad = self._resolve_border_props(ctx, state)
        bw = css_bw if self._draw_frame else 0.0
        rad = css_rad if css_rad > 0.0 else self._border_radius
        half = bw * 0.5

        if self._draw_frame:
            cr.save()
            _trace_rounded_rect(cr, half, half, max(1.0, w - bw), max(1.0, h - bw), max(0.0, rad - half))
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

        inner_pad = bw if (self._draw_frame and self._fit == "cover") else (bw + 4.0 if self._draw_frame else 0.0)
        clip_x = half if self._draw_frame else 0.0
        clip_y = half if self._draw_frame else 0.0
        clip_w = max(1.0, w - bw)
        clip_h = max(1.0, h - bw)
        clip_r = max(0.0, rad - half)

        target_w = max(1, int(round(w - 2.0 * inner_pad))) if self._fit == "contain" else max(1, int(math.ceil(w)))
        target_h = max(1, int(round(h - 2.0 * inner_pad))) if self._fit == "contain" else max(1, int(math.ceil(h)))
        scaled = self._get_scaled_pixbuf(target_w, target_h)
        if scaled is not None:
            cr.save()
            _trace_rounded_rect(cr, clip_x, clip_y, clip_w, clip_h, clip_r)
            cr.clip()
            dx = (w - scaled.get_width()) * 0.5
            dy = (h - scaled.get_height()) * 0.5
            Gdk.cairo_set_source_pixbuf(cr, scaled, dx, dy)
            cr.paint()
            cr.restore()
        elif self._mockup_mode:
            cr.save()
            _trace_rounded_rect(cr, clip_x, clip_y, clip_w, clip_h, clip_r)
            cr.clip()
            bar_bottom = min(h - bw, bw + float(self._mockup_header_height))
            if border_col.alpha > 0.0:
                cr.set_source_rgba(border_col.red, border_col.green, border_col.blue, 0.22)
            else:
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.16)
            cr.rectangle(0.0, 0.0, w, bar_bottom)
            cr.fill()
            if border_col.alpha > 0.0:
                cr.set_source_rgba(border_col.red, border_col.green, border_col.blue, 0.75)
                cr.set_line_width(1.0)
                cr.move_to(0.0, bar_bottom - 0.5)
                cr.line_to(w, bar_bottom - 0.5)
                cr.stroke()
            cr.restore()

        if self._draw_frame and bw > 0.0 and border_col.alpha > 0.0:
            cr.save()
            _trace_rounded_rect(cr, half, half, max(1.0, w - bw), max(1.0, h - bw), max(0.0, rad - half))
            cr.set_source_rgba(border_col.red, border_col.green, border_col.blue, border_col.alpha)
            cr.set_line_width(bw)
            cr.stroke()
            cr.restore()

        return False


class UIMediaImage(Box):
    """Unified image/icon element that forcibly clips images to rounded corners and fills its box."""

    def __init__(
        self,
        *,
        size: int = 46,
        width: int | None = None,
        height: int | None = None,
        border_radius: float = 10.0,
        fit: Literal["cover", "contain"] = "cover",
        draw_frame: bool = True,
        placeholder_text: str = "♪",
        placeholder_name: str | None = None,
        h_expand: bool = False,
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        on_click: Callable[[], None] | None = None,
    ):
        w = max(1, int(width if width is not None else size))
        h = max(1, int(height if height is not None else size))
        super().__init__(
            name=None if draw_frame else name,
            orientation="h",
            h_expand=h_expand,
            h_align="fill" if h_expand else "center",
            v_align="center",
        )
        self._width = w
        self._height = h
        self._default_fit: Literal["cover", "contain"] = fit
        self._on_click = on_click
        self._interactive = False
        self._last_path: str | None = None
        self._last_app_key: str | None = None

        if draw_frame:
            apply_style_classes(self, ("ui-media-box",))
        else:
            apply_style_classes(self, ("ui-media-box", *style_classes))
        self.set_size_request(-1 if h_expand else w, h)

        self.canvas = _RoundedMediaCanvas(
            width=1 if h_expand else w,
            height=h,
            border_radius=border_radius,
            fit=fit,
            draw_frame=draw_frame,
        )
        if draw_frame:
            if name:
                self.canvas.set_name(name)
            apply_style_classes(self.canvas, ("ui-media-canvas", *style_classes))
            self.canvas._style_widget = self.canvas
        if h_expand:
            self.canvas.set_hexpand(True)
            self.canvas.set_halign(Gtk.Align.FILL)
        self.placeholder_label = CenteredLabel(
            placeholder_text,
            name=placeholder_name,
            center_vertical=True,
        )
        self.placeholder_label.set_hexpand(True)
        self.placeholder_label.set_vexpand(True)
        self.placeholder_label.set_no_show_all(True)
        self.placeholder_label.hide()

        self.overlay: Gtk.Overlay | None = None
        if placeholder_text or draw_frame:
            self.overlay = Gtk.Overlay()
            self.overlay.set_size_request(-1 if h_expand else w, h)
            if h_expand:
                self.overlay.set_hexpand(True)
                self.overlay.set_halign(Gtk.Align.FILL)
            self.overlay.add(self.canvas)
            self.overlay.add_overlay(self.placeholder_label)
            self.overlay.set_overlay_pass_through(self.placeholder_label, True)
            self.overlay.show()
            self.add(self.overlay)
        else:
            self.add(self.canvas)
        self.canvas.show()
        if style is not None:
            apply_element_style(self, style)

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)

    def set_image_size(self, width: int, height: int | None = None) -> None:
        w = max(1, int(width))
        h = max(1, int(height if height is not None else width))
        self._width = w
        self._height = h
        self.set_size_request(w, h)
        if self.overlay is not None:
            self.overlay.set_size_request(w, h)
        self.canvas.set_size(w, h)

    def clear(self) -> None:
        self._last_path = None
        self._last_app_key = None
        self.canvas.set_pixbuf(None)
        self.placeholder_label.show()

    def set_placeholder(self, text: str) -> None:
        self._last_path = None
        self._last_app_key = None
        self.canvas.set_pixbuf(None)
        self.placeholder_label.set_label(text)
        self.placeholder_label.show()

    def set_pixbuf(
        self,
        pixbuf: GdkPixbuf.Pixbuf | None,
        *,
        fit: Literal["cover", "contain"] | None = None,
    ) -> None:
        self._last_path = None
        self._last_app_key = None
        if pixbuf is None:
            self.canvas.set_pixbuf(None)
            if self.placeholder_label.get_label():
                self.placeholder_label.show()
            else:
                self.placeholder_label.hide()
            return
        self.placeholder_label.hide()
        self.canvas.set_pixbuf(pixbuf, fit=fit or self._default_fit)

    def set_from_file(self, path: str | None) -> bool:
        if not path:
            self.clear()
            return False
        if path == self._last_path and not self.placeholder_label.get_visible():
            return True
        if os.path.isfile(path):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(path)
                self._last_path = path
                self._last_app_key = None
                self.placeholder_label.hide()
                self.canvas.set_pixbuf(pb, fit="cover")
                return True
            except Exception:
                pass
        self._last_path = None
        return False

    def set_app_icon(self, app_id: str | None, *, icon_size: int | None = None) -> bool:
        key = (app_id or "").strip()
        if not key:
            self.clear()
            return False
        if key == self._last_app_key and not self.placeholder_label.get_visible():
            return True
        target_sz = icon_size if icon_size is not None else max(16, min(self._width, self._height) - 12)
        pb = resolve_app_pixbuf(key, target_sz)
        self._last_path = None
        self._last_app_key = key
        if pb is not None:
            self.placeholder_label.hide()
            self.canvas.set_pixbuf(pb, fit="contain")
            return True
        self.canvas.set_pixbuf(None)
        self.placeholder_label.set_label("\uf2d0")
        self.placeholder_label.show()
        return False

    def set_notification_icon(self, icon_ref: str, *, icon_pixbuf: Any = None) -> bool:
        pb = load_notification_pixbuf(icon_ref, size=min(self._width, self._height), icon_pixbuf=icon_pixbuf)
        if pb is not None:
            self.set_pixbuf(pb, fit="cover")
            return True
        self.canvas.set_pixbuf(None)
        self.placeholder_label.hide()
        return False
