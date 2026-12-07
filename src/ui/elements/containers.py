"""Container UI elements: ScrollArea, Card (info/media + overflow scroll + live resize), DropdownList, and Shell sub-views."""

from __future__ import annotations

from typing import Any, Callable, Literal, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox
from fabric.widgets.scrolledwindow import ScrolledWindow

from .primitives import (
    ColorAccentBar,
    UIButton,
    UIMediaImage,
    UIPill,
    UIText,
    set_accessible_name,
)
from .style import ElementStyle, apply_element_style, apply_style_classes


def clear_container(container: Gtk.Container) -> None:
    """Remove all children from a GTK container."""
    for child in list(container.get_children()):
        container.remove(child)


def enable_native_smooth_scroll(scroll: Gtk.ScrolledWindow, content: Gtk.Widget) -> None:
    """Ensure native GTK3 smooth & kinetic trackpad scrolling propagates through child containers."""
    mask = Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK
    scroll.add_events(mask)
    content.add_events(mask)
    if (viewport := scroll.get_child()) is not None:
        viewport.add_events(mask)


class UIScrollArea(ScrolledWindow):
    """Unified smooth-scrolling container supporting vertical, horizontal, or 2D scrolling."""

    def __init__(
        self,
        child: Gtk.Widget,
        *,
        orientation: Literal["v", "h", "both"] = "v",
        min_width: int = -1,
        min_height: int = -1,
        max_width: int = -1,
        max_height: int = -1,
        propagate_width: bool | None = None,
        propagate_height: bool | None = None,
        kinetic_scroll: bool = False,
        overlay_scroll: bool = False,
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        if orientation == "h":
            h_pol, v_pol = "automatic", "never"
            prop_w = True if propagate_width is None else propagate_width
            prop_h = True if propagate_height is None else propagate_height
        elif orientation == "both":
            h_pol, v_pol = "automatic", "automatic"
            prop_w = True if propagate_width is None else propagate_width
            prop_h = True if propagate_height is None else propagate_height
        else:
            h_pol, v_pol = "never", "automatic"
            prop_w = True if propagate_width is None else propagate_width
            prop_h = True if propagate_height is None else propagate_height

        super().__init__(
            name=name,
            min_content_size=(min_width, min_height),
            max_content_size=(max_width, max_height),
            style_classes=["ui-scroll", "fabric-scroll", f"orientation-{orientation}", *style_classes],
            propagate_width=prop_w,
            propagate_height=prop_h,
            kinetic_scroll=kinetic_scroll,
            overlay_scroll=overlay_scroll,
            h_scrollbar_policy=h_pol,
            v_scrollbar_policy=v_pol,
            child=child,
        )
        enable_native_smooth_scroll(self, child)
        if style is not None:
            apply_element_style(self, style)

    def set_bounds(
        self,
        *,
        min_width: int | None = None,
        max_width: int | None = None,
        min_height: int | None = None,
        max_height: int | None = None,
    ) -> None:
        """Safely update min/max content bounds without triggering GTK min > max warnings."""
        if min_width is not None or max_width is not None:
            self.set_min_content_width(0 if min_width is None else min(0, int(min_width)))
            if max_width is not None:
                self.set_max_content_width(int(max_width))
            if min_width is not None:
                self.set_min_content_width(int(min_width))
        if min_height is not None or max_height is not None:
            self.set_min_content_height(0 if min_height is None else min(0, int(min_height)))
            if max_height is not None:
                self.set_max_content_height(int(max_height))
            if min_height is not None:
                self.set_min_content_height(int(min_height))

    def preserve_scroll_during(self, update_fn: Callable[[], None]) -> None:
        """Run `update_fn` and restore the current vertical/horizontal scroll offsets on idle."""
        vadj = self.get_vadjustment()
        hadj = self.get_hadjustment()
        saved_y = vadj.get_value() if vadj is not None else 0.0
        saved_x = hadj.get_value() if hadj is not None else 0.0
        update_fn()
        if (vadj is not None and saved_y > 0.0) or (hadj is not None and saved_x > 0.0):
            def _restore() -> bool:
                if vadj is not None and saved_y > 0.0:
                    upper_y = max(0.0, vadj.get_upper() - vadj.get_page_size())
                    vadj.set_value(min(saved_y, upper_y))
                if hadj is not None and saved_x > 0.0:
                    upper_x = max(0.0, hadj.get_upper() - hadj.get_page_size())
                    hadj.set_value(min(saved_x, upper_x))
                return False

            GLib.idle_add(_restore)


class UICard(Box):
    """Unified Card supporting `"info"` and `"media"` styles, h/v orientation, max-size scrolling, and live resize."""

    def __init__(
        self,
        *,
        variant: Literal["info", "media"] = "info",
        orientation: Literal["v", "h"] | None = None,
        title: str = "",
        subtitle: str = "",
        accent_color: str | None = None,
        leading: Gtk.Widget | None = None,
        pill: UIPill | None = None,
        actions: Sequence[Gtk.Widget] = (),
        body: Sequence[Gtk.Widget] = (),
        fixed_width: int | None = None,
        max_width: int | None = None,
        max_height: int | None = None,
        scrollable_when_capped: bool = True,
        on_click: Callable[[], None] | None = None,
        on_size_changed: Callable[[], None] | None = None,
        focusable: bool = False,
        status_class: str | None = None,
        spacing: int | None = None,
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
        accessible_name: str | None = None,
    ):
        self._variant: Literal["info", "media"] = variant if variant in ("info", "media") else "info"
        resolved_ori: Literal["v", "h"] = (
            orientation
            if orientation in ("v", "h")
            else ("h" if self._variant == "media" else "v")
        )
        self._card_orientation: Literal["v", "h"] = resolved_ori
        self._fixed_width = max(40, int(fixed_width)) if fixed_width is not None else None
        self._max_width = max_width
        self._max_height = max_height
        self._scrollable_when_capped = bool(scrollable_when_capped)
        self._on_click = on_click
        self._on_size_changed = on_size_changed

        default_spacing = 8 if self._variant == "media" else 4
        super().__init__(
            name=name,
            orientation="v",
            spacing=0,
            h_expand=True,
            h_align="fill",
            v_align="center" if self._variant == "media" else "start",
        )
        ctx = self.get_style_context()
        ctx.add_class("ui-card")
        ctx.add_class(f"card-variant-{self._variant}")
        ctx.add_class(f"orientation-{self._card_orientation}")
        if status_class:
            ctx.add_class(status_class)
        if on_click is not None:
            ctx.add_class("clickable")
        apply_style_classes(self, style_classes)
        if focusable:
            self.set_can_focus(True)
        if accessible_name:
            set_accessible_name(self, accessible_name)

        self._accent_bar: ColorAccentBar | None = None
        if accent_color is not None:
            bar_ori = "h" if (self._variant == "info" and self._card_orientation == "h") else "v"
            self._accent_bar = ColorAccentBar(accent_color, thickness=4, orientation=bar_ori)

        self.leading_slot = Box(
            orientation="h",
            spacing=0,
            h_align="center",
            v_align="center",
        )
        self.leading_slot.set_no_show_all(True)
        if leading is not None:
            self.leading_slot.add(leading)
            self.leading_slot.show_all()
        else:
            self.leading_slot.hide()

        self.title_label = UIText(
            title,
            role="title",
            ellipsize=True,
            max_chars=52,
            h_expand=True,
        )
        self.subtitle_label = UIText(
            subtitle,
            role="subtitle",
            ellipsize=True,
            max_chars=52,
            h_expand=True,
        )
        self.subtitle_label.set_no_show_all(True)
        if subtitle:
            self.subtitle_label.show()
        else:
            self.subtitle_label.hide()

        self.pill_slot = Box(orientation="h", spacing=4, v_align="center")
        self.pill_slot.set_no_show_all(True)
        if pill is not None:
            self.pill_slot.add(pill)
            self.pill_slot.show_all()
        else:
            self.pill_slot.hide()

        self.actions_box = Box(orientation="h", spacing=4, h_align="end", v_align="center")
        self.actions_box.set_no_show_all(True)
        if actions:
            for act in actions:
                self.actions_box.add(act)
            self.actions_box.show_all()
        else:
            self.actions_box.hide()

        self.body_box = Box(
            orientation="v",
            spacing=2,
            h_expand=True,
            v_align="start",
        )
        for widget in body:
            self.body_box.add(widget)

        self.right_col: Box | None = None
        self._build_layout(spacing=default_spacing if spacing is None else spacing)
        if self._fixed_width is not None:
            self.set_size_request(self._fixed_width, -1)
        if style is not None:
            apply_element_style(self, style)

    def do_get_preferred_width(self) -> tuple[int, int]:
        minimum, natural = Box.do_get_preferred_width(self)
        if self._fixed_width is not None:
            return self._fixed_width, self._fixed_width
        if self._max_width is not None:
            cap = max(40, int(self._max_width))
            return min(minimum, cap), min(natural, cap)
        return minimum, natural

    def _capped_content_heights(self, width: int) -> tuple[int, int]:
        eff_w = max(40, int(self._fixed_width if self._fixed_width is not None else width))
        base_min, base_nat = Box.do_get_preferred_height_for_width(self, eff_w)
        c_min, c_nat = self.content_box.get_preferred_height_for_width(eff_w)
        chrome = max(0, base_nat - c_nat) if base_nat >= c_nat else 0
        if self._max_height is not None:
            cap_content = max(40, int(self._max_height))
            cap_total = cap_content + chrome
            target_min = min(max(c_min, c_nat), cap_content) + chrome
            target_nat = min(c_nat, cap_content) + chrome
            return min(max(base_min, target_min), cap_total), min(max(base_nat, target_nat), cap_total)
        return max(base_min, c_nat + chrome), max(base_nat, c_nat + chrome)

    def do_get_preferred_height(self) -> tuple[int, int]:
        if self._fixed_width is not None or self._max_height is not None:
            alloc_w = self.get_allocated_width()
            fallback_w = self._fixed_width or self._max_width or (alloc_w if alloc_w > 40 else 360)
            return self._capped_content_heights(fallback_w)
        return Box.do_get_preferred_height(self)

    def do_get_preferred_height_for_width(self, width: int) -> tuple[int, int]:
        if self._fixed_width is not None or self._max_height is not None:
            return self._capped_content_heights(width)
        return Box.do_get_preferred_height_for_width(self, width)

    def _build_layout(self, *, spacing: int) -> None:
        if self._variant == "media":
            title_col = Box(
                orientation="v",
                spacing=0,
                h_expand=True,
                children=[self.title_label, self.subtitle_label],
            )
            header_row = Box(
                orientation="h",
                spacing=6,
                v_align="center",
                h_expand=True,
                children=[title_col, self.pill_slot, self.actions_box],
            )
            right_col = Box(
                orientation="v",
                spacing=2,
                v_align="center",
                h_expand=True,
                children=[header_row, self.body_box],
            )
            self.right_col = right_col
            content_children: list[Gtk.Widget] = []
            if self._accent_bar is not None:
                content_children.append(self._accent_bar)
            content_children.append(self.leading_slot)
            content_children.append(right_col)
            self.content_box = Box(
                orientation=self._card_orientation,
                spacing=spacing,
                v_align="center",
                h_expand=True,
                children=content_children,
            )
        else:
            title_col = Box(
                orientation="v",
                spacing=1,
                h_expand=True,
                children=[self.title_label, self.subtitle_label],
            )
            top_row = Box(
                orientation="h",
                spacing=6,
                v_align="center",
                h_expand=True,
                children=[self.leading_slot, title_col, self.pill_slot, self.actions_box],
            )
            main_col = Box(
                orientation="v",
                spacing=spacing,
                h_expand=True,
                children=[top_row, self.body_box],
            )
            if self._accent_bar is not None:
                outer_ori = "v" if self._card_orientation == "h" else "h"
                self.content_box = Box(
                    orientation=outer_ori,
                    spacing=8,
                    v_align="fill",
                    h_expand=True,
                    children=[self._accent_bar, main_col],
                )
            else:
                self.content_box = main_col

        self.scroll_area: UIScrollArea | None = None
        if self._scrollable_when_capped and (self._max_height is not None or self._max_width is not None):
            scroll_ori: Literal["v", "h", "both"] = (
                "both"
                if (self._max_height is not None and self._max_width is not None)
                else ("h" if self._max_width is not None else "v")
            )
            self.scroll_area = UIScrollArea(
                self.content_box,
                orientation=scroll_ori,
                min_width=0,
                min_height=0,
                max_width=self._max_width if self._max_width is not None else -1,
                max_height=self._max_height if self._max_height is not None else -1,
                propagate_width=(self._max_width is None),
                propagate_height=True,
                style_classes=["ui-card-scroll"],
            )
            inner_root: Gtk.Widget = self.scroll_area
        else:
            inner_root = self.content_box

        self._click_box: EventBox | None = None
        if self._on_click is not None:
            self._click_box = EventBox(events=["button-press"], child=inner_root, h_expand=True)
            self._click_box.set_visible_window(False)
            self._click_box.set_above_child(False)
            self._click_box.connect("button-press-event", self._handle_click_event)
            self.add(self._click_box)
        else:
            self.add(inner_root)

    def _handle_click_event(self, _widget, event) -> bool:
        if getattr(event, "button", 1) != 1 or self._on_click is None:
            return False
        self._on_click()
        return True

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)

    def set_status_class(
        self,
        status_class: str | None,
        *,
        all_classes: Sequence[str] = ("good", "bad", "neutral", "focused", "active", "urgent", "urgency-low", "urgency-normal", "urgency-critical"),
    ) -> None:
        ctx = self.get_style_context()
        for cls in all_classes:
            ctx.remove_class(cls)
        if status_class:
            ctx.add_class(status_class)

    def set_variant(self, variant: Literal["info", "media"], *, orientation: Literal["v", "h"] | None = None) -> None:
        """Toggle between `'info'` and `'media'` card layouts dynamically."""
        new_var: Literal["info", "media"] = "media" if variant == "media" else "info"
        new_ori: Literal["v", "h"] = (
            orientation if orientation in ("v", "h") else ("h" if new_var == "media" else "v")
        )
        if new_var == self._variant and new_ori == self._card_orientation:
            return
        ctx = self.get_style_context()
        ctx.remove_class(f"card-variant-{self._variant}")
        ctx.remove_class(f"orientation-{self._card_orientation}")
        self._variant = new_var
        self._card_orientation = new_ori
        ctx.add_class(f"card-variant-{self._variant}")
        ctx.add_class(f"orientation-{self._card_orientation}")

        # Detach reusable slots before rebuilding layout wrapper
        for slot in (self._accent_bar, self.leading_slot, self.title_label, self.subtitle_label, self.pill_slot, self.actions_box, self.body_box):
            if slot is not None and slot.get_parent() is not None:
                slot.get_parent().remove(slot)
        clear_container(self)
        self._build_layout(spacing=(8 if new_var == "media" else 4))
        self.show_all()
        self._notify_size_changed()

    def set_max_size(self, *, max_width: int | None = None, max_height: int | None = None) -> None:
        """Update max width/height constraints live."""
        self._max_width = max_width
        self._max_height = max_height
        if self.scroll_area is not None:
            self.scroll_area.set_bounds(
                min_width=0 if max_width is not None else None,
                max_width=max_width,
                min_height=0 if max_height is not None else None,
                max_height=max_height,
            )
        self._notify_size_changed()

    def set_body_widgets(self, widgets: Sequence[Gtk.Widget]) -> None:
        """Replace body widgets cleanly and trigger live resize."""
        clear_container(self.body_box)
        for w in widgets:
            self.body_box.add(w)
        self.body_box.show_all()
        self._notify_size_changed()

    def _notify_size_changed(self) -> None:
        self.queue_resize()
        if self._on_size_changed is not None:
            self._on_size_changed()


class UIDropdownList(Box):
    """Unified collapsible dropdown section supporting vertical/horizontal orientation and scrolling."""

    def __init__(
        self,
        *,
        name: str,
        title_text: str,
        collapse_label: str,
        body_widget: Gtk.Widget | None = None,
        orientation: Literal["v", "h"] = "v",
        scrollable: bool = False,
        scroll_name: str | None = None,
        min_width: int | None = None,
        max_width: int = 444,
        max_height: int = 340,
        propagate_width: bool = True,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
        extra_header_widgets: Sequence[Gtk.Widget] = (),
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        self._dropdown_orientation: Literal["v", "h"] = "h" if orientation == "h" else "v"
        super().__init__(
            name=name,
            orientation=self._dropdown_orientation,
            spacing=6,
        )
        self.set_no_show_all(True)
        apply_style_classes(self, ("ui-dropdown", f"orientation-{self._dropdown_orientation}", *style_classes))
        self._collapse_label = collapse_label
        self._on_collapsed_changed = on_collapsed_changed
        self._collapsed = bool(default_collapsed)

        self.list_box = Box(orientation=self._dropdown_orientation, spacing=4)
        self.scroll: UIScrollArea | None = None
        if body_widget is not None:
            self._body_widget = body_widget
        elif scrollable:
            resolved_min_w = (
                int(min_width)
                if min_width is not None
                else (max_width if self._dropdown_orientation == "v" else 0)
            )
            self.scroll = UIScrollArea(
                self.list_box,
                orientation=self._dropdown_orientation,
                name=scroll_name,
                min_width=resolved_min_w,
                min_height=0,
                max_width=max_width,
                max_height=max_height,
                propagate_width=propagate_width,
                propagate_height=True,
                style_classes=["card-list-scroll"],
            )
            self._body_widget = self.scroll
        else:
            self._body_widget = self.list_box

        self.header_row = Box(
            orientation="h",
            spacing=4,
            v_align="center",
        )
        self.header_row.get_style_context().add_class("section-header-row")
        self.header_title = UIText(title_text, role="header", h_expand=True)
        self.collapse_btn = UIButton(
            label=self._arrow_glyph(),
            variant="icon",
            center_vertical=True,
            style_classes=["collapse-icon-btn"],
            accessible_name=f"{'Expand' if self._collapsed else 'Collapse'} {collapse_label}",
            on_clicked=lambda *_: self.toggle_collapsed(),
        )

        self.header_row.add(self.collapse_btn)
        self.header_row.add(self.header_title)
        for extra in extra_header_widgets:
            self.header_row.add(extra)

        self.header_event_box = EventBox(
            events=["button-press", "enter-notify", "leave-notify"],
            child=self.header_row,
        )
        self.header_event_box.set_visible_window(False)
        self.header_event_box.set_above_child(False)
        self.header_event_box.connect("button-press-event", self._on_header_clicked)
        self.header_event_box.connect("enter-notify-event", self._on_header_enter)
        self.header_event_box.connect("leave-notify-event", self._on_header_leave)

        self._transition_ms: int = 180
        self._body_widget.set_no_show_all(True)
        self.body_revealer = Gtk.Revealer()
        self.body_revealer.set_transition_type(
            Gtk.RevealerTransitionType.SLIDE_RIGHT
            if self._dropdown_orientation == "h"
            else Gtk.RevealerTransitionType.SLIDE_DOWN
        )
        self.body_revealer.set_transition_duration(self._effective_transition_ms())
        self.body_revealer.set_reveal_child(not self._collapsed)
        self.body_revealer.add(self._body_widget)
        self.body_revealer.set_no_show_all(True)
        self.body_revealer.connect("notify::child-revealed", self._on_body_revealed_changed)
        if self._collapsed:
            self._hide_body()
        self.add(self.header_event_box)
        self.add(self.body_revealer)
        if style is not None:
            apply_element_style(self, style)
        self.hide()

    def _effective_transition_ms(self) -> int:
        if self._transition_ms <= 0:
            return 0
        try:
            settings = Gtk.Settings.get_default()
            if settings is not None and not bool(settings.get_property("gtk-enable-animations")):
                return 0
        except Exception:
            pass
        return int(self._transition_ms)

    def set_transition_duration(self, ms: int) -> None:
        """Configure dropdown slide animation duration (0ms disables animation)."""
        self._transition_ms = max(0, int(ms))
        dur = self._effective_transition_ms()
        self.body_revealer.set_transition_duration(dur)
        self.body_revealer.set_transition_type(
            Gtk.RevealerTransitionType.NONE
            if dur <= 0
            else (
                Gtk.RevealerTransitionType.SLIDE_RIGHT
                if self._dropdown_orientation == "h"
                else Gtk.RevealerTransitionType.SLIDE_DOWN
            )
        )

    def _on_body_revealed_changed(self, *_args) -> None:
        if self._collapsed and not self.body_revealer.get_reveal_child() and not self.body_revealer.get_child_revealed():
            self._hide_body()
        if self._on_collapsed_changed is not None:
            self._on_collapsed_changed()

    def projected_alt_delta(self, width: int) -> int:
        """Return signed height delta between settled target state and live Revealer height."""
        if self._dropdown_orientation != "v" or not self.get_visible():
            return 0
        _min_r, cur_r = self.body_revealer.get_preferred_height_for_width(max(1, int(width)))
        if self._collapsed:
            return -int(cur_r)
        if not self._body_widget.get_visible():
            self._show_body()
        _min_b, target_b = self._body_widget.get_preferred_height_for_width(max(1, int(width)))
        return int(target_b) - int(cur_r)

    def _arrow_glyph(self) -> str:
        if self._collapsed:
            return "\uf054"
        return "\uf053" if self._dropdown_orientation == "h" else "\uf078"

    def _on_header_clicked(self, _widget, event) -> bool:
        if getattr(event, "button", 1) == 1:
            self.toggle_collapsed()
            return True
        return False

    def _on_header_enter(self, *_args) -> bool:
        self.header_row.get_style_context().add_class("hovered")
        return False

    def _on_header_leave(self, _widget, event) -> bool:
        if getattr(event, "detail", None) != Gdk.NotifyType.INFERIOR:
            self.header_row.get_style_context().remove_class("hovered")
        return False

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def _show_body(self) -> None:
        if self.scroll is not None:
            self.list_box.show_all()
            if (child := self.scroll.get_child()) is not None:
                child.show_all()
            self.scroll.show()
        else:
            self._body_widget.show()

    def _hide_body(self) -> None:
        self._body_widget.hide()

    def toggle_collapsed(self) -> None:
        """Collapse or expand the dropdown body smoothly."""
        self._collapsed = not self._collapsed
        self.collapse_btn.set_label(self._arrow_glyph())
        set_accessible_name(
            self.collapse_btn,
            f"{'Expand' if self._collapsed else 'Collapse'} {self._collapse_label}",
        )
        dur = self._effective_transition_ms()
        self.body_revealer.set_transition_duration(dur)
        if self._collapsed:
            self.body_revealer.set_reveal_child(False)
            if dur <= 0:
                self._hide_body()
        else:
            self._show_body()
            self.body_revealer.show()
            self.body_revealer.set_reveal_child(True)
        if self._on_collapsed_changed is not None:
            self._on_collapsed_changed()

    def _reveal_section(self) -> None:
        self.header_row.show_all()
        self.header_event_box.show()
        want_reveal = not self._collapsed
        if self.body_revealer.get_reveal_child() != want_reveal:
            self.body_revealer.set_transition_duration(0)
            if want_reveal:
                self._show_body()
                self.body_revealer.set_reveal_child(True)
            else:
                self.body_revealer.set_reveal_child(False)
                self._hide_body()
            self.body_revealer.set_transition_duration(self._effective_transition_ms())
        elif want_reveal and not self._body_widget.get_visible():
            self._show_body()
        elif not want_reveal and not self.body_revealer.get_child_revealed():
            self._hide_body()
        self.body_revealer.show()
        self.show()

    def reveal(self) -> None:
        self._reveal_section()


class BumpElement(Gtk.Box):
    """Unified edge bump element sized by `(bump_width, bump_depth)` and edge orientation."""

    def __init__(
        self,
        *,
        name: str | None = None,
        width_px: int = 75,
        depth_px: int = 5,
        edge: str = "top",
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__()
        if name:
            self.set_name(name)
        apply_style_classes(self, ("widget-bump-view", "ui-bump", f"edge-{edge}", *style_classes))
        req_w = int(depth_px) if edge in ("left", "right") else int(width_px)
        req_h = int(width_px) if edge in ("left", "right") else int(depth_px)
        self._bump_req_w = max(2, req_w)
        self._bump_req_h = max(2, req_h)
        self.set_size_request(self._bump_req_w, self._bump_req_h)
        if style is not None:
            apply_element_style(self, style)

    def do_get_preferred_width(self) -> tuple[int, int]:
        return (self._bump_req_w, self._bump_req_w)

    def do_get_preferred_height(self) -> tuple[int, int]:
        return (self._bump_req_h, self._bump_req_h)


class PreviewContainer(Box):
    """Unified container for a widget's preview / expanded header."""

    def __init__(
        self,
        *,
        name: str | None = None,
        orientation: Literal["v", "h"] = "v",
        max_width: int = 360,
        children: Sequence[Gtk.Widget] = (),
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__(
            name=name,
            orientation=orientation,
            style_classes=["ui-preview", *style_classes],
            children=list(children),
        )
        self._max_width = max(40, int(max_width))
        if style is not None:
            apply_element_style(self, style)

    def set_max_width(self, max_width: int) -> None:
        self._max_width = max(40, int(max_width))
        self.queue_resize()

    def do_get_preferred_width(self) -> tuple[int, int]:
        minimum, natural = Box.do_get_preferred_width(self)
        return min(minimum, self._max_width), min(natural, self._max_width)


class ExpandedContainer(Box):
    """Unified container for a widget's expanded panel body."""

    def __init__(
        self,
        *,
        name: str | None = None,
        orientation: Literal["v", "h"] = "v",
        spacing: int = 0,
        max_width: int = 500,
        children: Sequence[Gtk.Widget] = (),
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__(
            name=name,
            orientation=orientation,
            spacing=spacing,
            style_classes=["ui-expanded", "widget-expanded-panel", *style_classes],
            children=list(children),
        )
        self._max_width = max(40, int(max_width))
        if style is not None:
            apply_element_style(self, style)

    def set_max_width(self, max_width: int) -> None:
        self._max_width = max(40, int(max_width))
        self.queue_resize()

    def do_get_preferred_width(self) -> tuple[int, int]:
        minimum, natural = Box.do_get_preferred_width(self)
        return min(minimum, self._max_width), min(natural, self._max_width)
