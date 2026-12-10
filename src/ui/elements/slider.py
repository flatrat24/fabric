"""Unified Slider and LevelBar elements with per-component colors, dimming, and optional icon."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box
from fabric.widgets.scale import Scale

from .primitives import UIButton, UIText, set_accessible_name
from .style import (
    ElementStyle,
    apply_element_style,
    apply_style_classes,
    normalize_css_color,
    parse_hex_rgb,
)


@dataclass(frozen=True)
class SliderColors:
    """Configurable colors for every visual component of a `UISlider` or `UILevelBar`."""

    trough_color: str | None = None
    fill_color: str | None = None
    dimmed_fill_color: str | None = None
    knob_color: str | None = None
    dimmed_knob_color: str | None = None
    knob_hover_color: str | None = None
    knob_active_color: str | None = None
    icon_color: str | None = None
    dimmed_icon_color: str | None = None


def _dimmed_rgba(color_str: str, alpha: float = 0.35) -> str:
    raw = (color_str or "").strip()
    if raw.startswith("#") or (len(raw) == 6 and all(c in "0123456789abcdefABCDEF" for c in raw)):
        r, g, b = parse_hex_rgb(raw)
        return f"rgba({int(round(r * 255))}, {int(round(g * 255))}, {int(round(b * 255))}, {alpha:.2f})"
    return raw


def _forward_scale_scroll(scale: Gtk.Widget, scroll: Gtk.ScrolledWindow | None) -> None:
    if scroll is None:
        return

    def _on_scale_scroll(_w, event) -> bool:
        try:
            scroll.event(event.copy())
        except Exception:
            pass
        return True

    scale.connect("scroll-event", _on_scale_scroll)


class UISlider(Box):
    """Unified horizontal/vertical slider with configurable colors, dimming, and optional icon."""

    def __init__(
        self,
        *,
        orientation: Literal["h", "v"] = "h",
        value: float = 0.0,
        min_value: float = 0.0,
        max_value: float = 100.0,
        step: float | None = None,
        draw_value: bool = False,
        length: int | None = None,
        colors: SliderColors | None = None,
        dimmed: bool = False,
        icon: str | Gtk.Widget | None = None,
        icon_position: Literal["start", "end"] = "start",
        icon_size: tuple[int, int] = (22, 20),
        on_icon_click: Callable[[], None] | None = None,
        icon_tooltip: str | None = None,
        icon_accessible_name: str | None = None,
        on_change: Callable[[float], None] | None = None,
        on_press: Callable[[], None] | None = None,
        on_release: Callable[[float], None] | None = None,
        commit_on_release: bool = False,
        drag_aware: bool = True,
        scroll_container: Gtk.ScrolledWindow | None = None,
        name: str | None = None,
        scale_name: str | None = None,
        style_classes: Sequence[str] = (),
        scale_style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        accessible_name: str | None = None,
    ):
        self._orientation: Literal["h", "v"] = "v" if orientation == "v" else "h"
        super().__init__(
            name=name,
            orientation=self._orientation,
            spacing=4,
            v_align="center" if self._orientation == "h" else "fill",
            h_align="fill" if self._orientation == "h" else "center",
            h_expand=(self._orientation == "h"),
            v_expand=(self._orientation == "v"),
        )
        apply_style_classes(self, ("ui-slider-row", f"orientation-{self._orientation}", *style_classes))
        if style is not None:
            apply_element_style(self, style)

        self._min_value = float(min_value)
        self._max_value = float(max_value)
        self._colors = colors
        self._dimmed = bool(dimmed)
        self._on_change = on_change
        self._on_press = on_press
        self._on_release = on_release
        self._commit_on_release = bool(commit_on_release)
        self._drag_aware = bool(drag_aware)
        self._dragging = False
        self._pointer_dragging = False
        self._drag_offset = 0.0
        self._updating = False
        self._on_icon_click = on_icon_click

        self.icon_button: UIButton | None = None
        self.icon_label: UIText | None = None
        self.icon_widget: Gtk.Widget | None = None

        if icon is not None:
            if on_icon_click is not None:
                self.icon_button = UIButton(
                    label=icon if isinstance(icon, str) else "",
                    child=None if isinstance(icon, str) else icon,
                    variant="icon",
                    style_classes=["slider-icon-btn"],
                    tooltip=icon_tooltip,
                    accessible_name=icon_accessible_name,
                    on_clicked=lambda *_: self._handle_icon_click(),
                )
                # Ensure consistent compact padding/size even before screen CSS overrides Adwaita defaults.
                icon_btn_prov = Gtk.CssProvider()
                icon_btn_prov.load_from_data(
                    b"button.slider-icon-btn { border: none; padding: 1px 2px; min-width: 18px; min-height: 18px; }"
                )
                self.icon_button.get_style_context().add_provider(
                    icon_btn_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )
                self.icon_button.set_size_request(*icon_size)
                self.icon_widget = self.icon_button
            elif isinstance(icon, str):
                self.icon_label = UIText(
                    icon,
                    css_class="slider-icon",
                    center_ink=True,
                    center_vertical=True,
                    xalign=0.5,
                )
                self.icon_label.set_size_request(*icon_size)
                if icon_tooltip:
                    self.icon_label.set_tooltip_text(icon_tooltip)
                self.icon_widget = self.icon_label
            else:
                self.icon_widget = icon

        scale_classes = ["ui-slider", "card-slider", f"orientation-{self._orientation}", *scale_style_classes]
        increments = (float(step), float(step) * 5.0) if step is not None and step > 0 else None
        self.scale = Scale(
            name=scale_name,
            value=float(value),
            min_value=self._min_value,
            max_value=self._max_value,
            draw_value=draw_value,
            orientation=self._orientation,
            inverted=(self._orientation == "v"),
            has_origin=True,
            increments=increments,
            h_expand=(self._orientation == "h"),
            v_expand=(self._orientation == "v"),
            v_align="center" if self._orientation == "h" else "fill",
            h_align="fill" if self._orientation == "h" else "center",
            style_classes=scale_classes,
        )
        self.scale.set_can_focus(False)
        if length is not None:
            if self._orientation == "h":
                self.scale.set_size_request(int(length), -1)
            else:
                self.scale.set_size_request(-1, int(length))
        elif self._orientation == "h":
            self.scale.set_size_request(90, -1)
        else:
            self.scale.set_size_request(-1, 90)

        self.scale.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.BUTTON1_MOTION_MASK
        )
        self.scale.connect("button-press-event", self._handle_press)
        self.scale.connect("motion-notify-event", self._handle_motion)
        self.scale.connect("button-release-event", self._handle_release)
        self.scale.connect("grab-broken-event", self._handle_grab_broken)
        self.scale.connect("unmap", self._handle_grab_broken)
        self.scale.connect("change-value", self._handle_change_value)
        _forward_scale_scroll(self.scale, scroll_container)
        if accessible_name:
            set_accessible_name(self.scale, accessible_name)

        if self.icon_widget is not None and icon_position == "start":
            self.add(self.icon_widget)
            self.add(self.scale)
        elif self.icon_widget is not None:
            self.add(self.scale)
            self.add(self.icon_widget)
        else:
            self.add(self.scale)

        self._apply_colors_and_dimmed()

    @property
    def dragging(self) -> bool:
        return self._dragging

    @property
    def dimmed(self) -> bool:
        return self._dimmed

    def _handle_icon_click(self) -> None:
        if self._on_icon_click is not None:
            self._on_icon_click()

    def _track_bounds(self) -> tuple[float, float]:
        """Return `(start_px, span_px)` of the thumb center travel along the slider axis."""
        rr = self.scale.get_range_rect()
        if self._orientation == "v":
            start, span = float(rr.y), float(rr.height)
            if span <= 1.0:
                alloc = self.scale.get_allocation()
                start, span = 0.0, float(max(1, alloc.height))
        else:
            start, span = float(rr.x), float(rr.width)
            if span <= 1.0:
                alloc = self.scale.get_allocation()
                start, span = 0.0, float(max(1, alloc.width))
        return (start, max(1.0, span))

    def _value_to_thumb_center(self, value: float) -> float:
        adj = self.scale.get_adjustment()
        lower = float(adj.get_lower())
        upper = float(adj.get_upper())
        span_val = upper - lower
        frac = 0.0 if span_val <= 0.0 else max(0.0, min(1.0, (float(value) - lower) / span_val))
        if self.scale.get_inverted():
            frac = 1.0 - frac
        start, span = self._track_bounds()
        return start + frac * span

    def _coord_to_value(self, coord: float) -> float:
        start, span = self._track_bounds()
        frac = max(0.0, min(1.0, (float(coord) - start) / span))
        if self.scale.get_inverted():
            frac = 1.0 - frac
        adj = self.scale.get_adjustment()
        lower = float(adj.get_lower())
        upper = float(adj.get_upper())
        return lower + frac * (upper - lower)

    def _apply_pointer_value(self, value: float) -> None:
        adj = self.scale.get_adjustment()
        clamped = max(float(adj.get_lower()), min(float(adj.get_upper()), float(value)))
        self._updating = True
        self.scale.set_value(clamped)
        self._updating = False
        if not self._commit_on_release and self._on_change is not None:
            self._on_change(clamped)

    def _handle_press(self, _scale, event) -> bool:
        if getattr(event, "button", 1) != 1 or not self.scale.get_sensitive():
            return False
        self._pointer_dragging = True
        if self._drag_aware:
            self._dragging = True
        self.scale.get_style_context().add_class("dragging")
        if self._on_press is not None:
            self._on_press()

        coord = float(event.y if self._orientation == "v" else event.x)
        sr_start, sr_end = self.scale.get_slider_range()
        if sr_end > sr_start and sr_start <= coord <= sr_end:
            self._drag_offset = coord - self._value_to_thumb_center(float(self.scale.get_value()))
        else:
            self._drag_offset = 0.0
            self._apply_pointer_value(self._coord_to_value(coord))
        return False

    def _handle_motion(self, _scale, event) -> bool:
        if not self._pointer_dragging or not self.scale.get_sensitive():
            return False
        coord = float(event.y if self._orientation == "v" else event.x)
        self._apply_pointer_value(self._coord_to_value(coord - self._drag_offset))
        return True

    def _handle_release(self, _scale, event) -> bool:
        if getattr(event, "button", 1) != 1:
            return False
        was_dragging = self._dragging or self._pointer_dragging
        self._pointer_dragging = False
        self._dragging = False
        self._drag_offset = 0.0
        self.scale.get_style_context().remove_class("dragging")
        if was_dragging:
            val = float(self.scale.get_value())
            if self._on_release is not None:
                self._on_release(val)
            elif self._on_change is not None:
                self._on_change(val)
        return False

    def _handle_grab_broken(self, *_args) -> bool:
        self._pointer_dragging = False
        self._dragging = False
        self._drag_offset = 0.0
        self.scale.get_style_context().remove_class("dragging")
        return False

    def _handle_change_value(self, _scale, _scroll, value: float) -> bool:
        if self._pointer_dragging:
            return True
        if self._updating:
            return False
        adj = self.scale.get_adjustment()
        clamped = max(float(adj.get_lower()), min(float(adj.get_upper()), float(value)))
        if self._commit_on_release and self._dragging:
            return False
        if not self._dragging and self._on_change is not None:
            self._on_change(clamped)
        elif not self._commit_on_release and self._on_change is not None:
            self._on_change(clamped)
        return False

    def set_value(self, value: float, *, force: bool = False) -> None:
        """Update slider value programmatically without firing change callbacks (skipped while dragging)."""
        if self._dragging and not force:
            return
        self._updating = True
        adj = self.scale.get_adjustment()
        val = float(value)
        if val > adj.get_upper():
            adj.set_upper(val)
        if val < adj.get_lower():
            adj.set_lower(val)
        self.scale.set_value(val)
        self._updating = False

    def get_value(self) -> float:
        return float(self.scale.get_value())

    def set_upper(self, upper: float) -> None:
        self.scale.get_adjustment().set_upper(float(upper))

    def set_dimmed(self, dimmed: bool) -> None:
        """Dim or restore the filled/highlight portion (left/bottom of circle) and icon."""
        flag = bool(dimmed)
        if flag == self._dimmed:
            return
        self._dimmed = flag
        self._apply_colors_and_dimmed()

    def set_colors(self, colors: SliderColors | None) -> None:
        self._colors = colors
        self._apply_colors_and_dimmed()

    def set_callbacks(
        self,
        *,
        on_change: Callable[[float], None] | None = None,
        on_press: Callable[[], None] | None = None,
        on_release: Callable[[float], None] | None = None,
        on_icon_click: Callable[[], None] | None = None,
    ) -> None:
        self._on_change = on_change
        self._on_press = on_press
        self._on_release = on_release
        self._on_icon_click = on_icon_click
        if self.icon_button is not None:
            self.icon_button.set_sensitive(on_icon_click is not None)

    def set_icon(self, label: str, *, tooltip: str | None = None) -> None:
        if self.icon_button is not None:
            self.icon_button.set_label(label)
            if tooltip is not None:
                self.icon_button.set_tooltip_text(tooltip)
        elif self.icon_label is not None:
            self.icon_label.set_label(label)
            if tooltip is not None:
                self.icon_label.set_tooltip_text(tooltip)

    def set_interactive(self, enabled: bool) -> None:
        self.scale.set_sensitive(bool(enabled))
        if self.icon_button is not None:
            self.icon_button.set_sensitive(bool(enabled) and self._on_icon_click is not None)

    def _apply_colors_and_dimmed(self) -> None:
        sctx = self.scale.get_style_context()
        if self._dimmed:
            sctx.add_class("dimmed")
            sctx.add_class("muted")
        else:
            sctx.remove_class("dimmed")
            sctx.remove_class("muted")

        if self.icon_button is not None:
            ictx = self.icon_button.get_style_context()
            if self._dimmed:
                ictx.add_class("dimmed")
                ictx.add_class("muted")
            else:
                ictx.remove_class("dimmed")
                ictx.remove_class("muted")

        c = self._colors
        if c is None:
            apply_element_style(self.scale, None)
            if self.icon_widget is not None:
                apply_element_style(self.icon_widget, None)
            return

        css_parts: list[str] = []
        if c.trough_color:
            col = normalize_css_color(c.trough_color)
            css_parts.append(f"scale trough, scale:focus trough, scale:active trough {{ background-color: {col}; }}")

        active_fill = (
            normalize_css_color(c.dimmed_fill_color)
            if (self._dimmed and c.dimmed_fill_color)
            else (_dimmed_rgba(normalize_css_color(c.fill_color)) if (self._dimmed and c.fill_color) else (normalize_css_color(c.fill_color) if c.fill_color else None))
        )
        if active_fill:
            css_parts.append(f"scale highlight {{ background-color: {active_fill}; }}")

        active_knob = (
            normalize_css_color(c.dimmed_knob_color)
            if (self._dimmed and c.dimmed_knob_color)
            else (_dimmed_rgba(normalize_css_color(c.knob_color), 0.55) if (self._dimmed and c.knob_color) else (normalize_css_color(c.knob_color) if c.knob_color else None))
        )
        if active_knob:
            css_parts.append(f"scale slider {{ background-image: none; background-color: {active_knob}; }}")
        if c.knob_hover_color:
            hcol = normalize_css_color(c.knob_hover_color)
            css_parts.append(f"scale:hover slider, scale slider:hover {{ background-image: none; background-color: {hcol}; }}")
        if c.knob_active_color:
            acol = normalize_css_color(c.knob_active_color)
            css_parts.append(f"scale:active slider, scale slider:active, scale.dragging slider {{ background-image: none; background-color: {acol}; }}")

        apply_element_style(self.scale, "\n".join(css_parts) if css_parts else None)

        if self.icon_widget is not None:
            icon_col = (
                normalize_css_color(c.dimmed_icon_color)
                if (self._dimmed and c.dimmed_icon_color)
                else (_dimmed_rgba(normalize_css_color(c.icon_color), 0.5) if (self._dimmed and c.icon_color) else (normalize_css_color(c.icon_color) if c.icon_color else None))
            )
            if icon_col:
                apply_element_style(
                    self.icon_widget,
                    f"* {{ color: {icon_col}; }} * label {{ color: {icon_col}; }}",
                )
            else:
                apply_element_style(self.icon_widget, None)


class UILevelBar(Box):
    """Non-interactive horizontal/vertical level bar (OSD) sharing `SliderColors` and dimming."""

    def __init__(
        self,
        *,
        orientation: Literal["h", "v"] = "h",
        length: int = 210,
        colors: SliderColors | None = None,
        dimmed: bool = False,
        name: str | None = None,
        bar_name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        accessible_name: str = "System level",
    ):
        self._orientation: Literal["h", "v"] = "v" if orientation == "v" else "h"
        super().__init__(
            name=name,
            orientation=self._orientation,
            h_align="center",
            v_align="center",
            v_expand=(self._orientation == "h"),
            h_expand=(self._orientation == "v"),
        )
        self._colors = colors
        self._dimmed = bool(dimmed)

        self.progress = Gtk.ProgressBar()
        if bar_name:
            self.progress.set_name(bar_name)
        if self._orientation == "v":
            self.progress.set_orientation(Gtk.Orientation.VERTICAL)
            self.progress.set_inverted(True)
            self.progress.set_halign(Gtk.Align.CENTER)
            self.progress.set_size_request(-1, int(length))
        else:
            self.progress.set_orientation(Gtk.Orientation.HORIZONTAL)
            self.progress.set_valign(Gtk.Align.CENTER)
            self.progress.set_size_request(int(length), -1)

        self.progress.set_show_text(False)
        self.progress.set_tooltip_text(None)
        self.progress.set_can_focus(False)
        apply_style_classes(self.progress, ("ui-level-bar", "osd-bar", f"orientation-{self._orientation}", *style_classes))
        set_accessible_name(self.progress, accessible_name)
        self.add(self.progress)
        if style is not None:
            apply_element_style(self, style)
        self._apply_colors_and_dimmed()

    def set_level(self, fraction: float, *, dimmed: bool | None = None, style_classes: Sequence[str] | None = None) -> None:
        if dimmed is not None:
            self._dimmed = bool(dimmed)
        if style_classes is not None:
            ctx = self.progress.get_style_context()
            for cls in ("volume", "brightness"):
                ctx.remove_class(cls)
            for cls in style_classes:
                if cls:
                    ctx.add_class(cls)
        self.progress.set_fraction(max(0.0, min(1.0, float(fraction))))
        self._apply_colors_and_dimmed()

    def _apply_colors_and_dimmed(self) -> None:
        ctx = self.progress.get_style_context()
        if self._dimmed:
            ctx.add_class("dimmed")
            ctx.add_class("muted")
        else:
            ctx.remove_class("dimmed")
            ctx.remove_class("muted")
        c = self._colors
        if c is None:
            apply_element_style(self.progress, None)
            return
        parts: list[str] = []
        if c.trough_color:
            parts.append(f"progressbar trough {{ background-color: {normalize_css_color(c.trough_color)}; }}")
        fill = (
            normalize_css_color(c.dimmed_fill_color)
            if (self._dimmed and c.dimmed_fill_color)
            else (_dimmed_rgba(normalize_css_color(c.fill_color)) if (self._dimmed and c.fill_color) else (normalize_css_color(c.fill_color) if c.fill_color else None))
        )
        if fill:
            parts.append(f"progressbar progress {{ background-color: {fill}; }}")
        apply_element_style(self.progress, "\n".join(parts) if parts else None)
