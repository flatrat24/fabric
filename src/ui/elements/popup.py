"""Unified Popup element (`PopupSpec` and `UIPopup`) able to host any arbitrary UI element."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox

from .style import ElementStyle, apply_element_style, apply_style_classes


@dataclass
class PopupSpec:
    """Declarative specification for a transient popup hosted inside a WidgetShell."""

    popup_id: str
    content: Gtk.Widget
    duration_ms: int = 3000
    priority: int = 0
    on_click: Callable[[], None] | None = None
    style_classes: tuple[str, ...] = ()
    style: ElementStyle | dict[str, Any] | str | None = None
    bottom_radius: float = 16.0
    padding: tuple[float, float, float, float] | None = None
    max_width: int | None = None
    max_height: int | None = None
    enable_1s_tick: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class UIPopup(Box):
    """Unified popup container hosting any arbitrary UI element without an expanded view.

    - Cannot be expanded inline.
    - Inner controls (buttons, sliders) handle their own clicks; clicking anywhere else
      triggers `on_click` (e.g. opening the corresponding widget).
    - Auto-dismiss timers are paused while hovered by the host shell/state machine.
    """

    def __init__(
        self,
        *,
        popup_id: str = "popup",
        content: Gtk.Widget | None = None,
        on_click: Callable[[], None] | None = None,
        orientation: str = "v",
        max_width: int | None = None,
        max_height: int | None = None,
        name: str | None = None,
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        super().__init__(
            name=name or f"ui-popup-{popup_id}",
            orientation="h" if orientation == "h" else "v",
            spacing=0,
            h_align="fill",
            v_align="start",
        )
        self.popup_id = popup_id
        self._on_click = on_click
        self._max_width = max_width
        self._max_height = max_height
        self._content: Gtk.Widget | None = None

        apply_style_classes(self, ("ui-popup", f"popup-{popup_id}", *style_classes))
        if max_width is not None:
            self.set_size_request(max(40, int(max_width)), -1)

        self.content_slot = Box(
            orientation="h" if orientation == "h" else "v",
            spacing=0,
            h_expand=True,
            v_expand=True,
        )
        self.click_box = EventBox(
            events=["button-press"],
            child=self.content_slot,
            h_expand=True,
        )
        self.click_box.set_visible_window(False)
        self.click_box.set_above_child(False)
        self.click_box.connect("button-press-event", self._handle_click)
        self.add(self.click_box)

        if content is not None:
            self.set_content(content)
        if style is not None:
            apply_element_style(self, style)

    def _handle_click(self, _widget, event) -> bool:
        if getattr(event, "button", 1) != 1 or self._on_click is None:
            return False
        self._on_click()
        return True

    def set_on_click(self, on_click: Callable[[], None] | None) -> None:
        self._on_click = on_click

    def do_get_preferred_width(self) -> tuple[int, int]:
        minimum, natural = Box.do_get_preferred_width(self)
        if self._max_width is not None:
            cap = max(40, int(self._max_width))
            return min(minimum, cap), min(natural, cap)
        return minimum, natural

    def set_max_width(self, max_width: int | None) -> None:
        self._max_width = max_width
        if max_width is not None:
            self.set_size_request(max(40, int(max_width)), -1)
        else:
            self.set_size_request(-1, -1)
        self.queue_resize()

    def set_content(self, widget: Gtk.Widget) -> None:
        for ch in list(self.content_slot.get_children()):
            self.content_slot.remove(ch)
        self._content = widget
        self.content_slot.add(widget)
        self.content_slot.show_all()

    def set_style(self, style: ElementStyle | dict[str, Any] | str | None) -> None:
        apply_element_style(self, style)
