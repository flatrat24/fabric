"""Unified horizontal/vertical window & columns bar with hover-to-preview window Card."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Literal, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.revealer import Revealer

from ...services.niri import ColumnsSnapshot, WindowInfo
from .containers import UICard, clear_container
from .primitives import UIButton, UIDivider, UIMediaImage, UIPill, UIText
from .style import ElementStyle, apply_element_style, apply_style_classes

if TYPE_CHECKING:
    from ...services.screencopy import WindowPreviewService


def window_display_title(win: WindowInfo) -> str:
    """Return the shortest non-empty display title for a Niri window."""
    return win.title.strip() or win.app_id.strip() or f"window {win.id}"


class _FixedWidthPreviewBox(Box):
    """Fixed-width preview container so min_width == natural_width (prevents GtkRevealer slide-clipping)."""

    def __init__(self, *, width: int = 240, **kwargs):
        super().__init__(**kwargs)
        self._fixed_width = max(120, int(width))
        self.set_size_request(self._fixed_width, -1)

    def do_get_preferred_width(self) -> tuple[int, int]:
        return self._fixed_width, self._fixed_width

    def do_get_preferred_height(self) -> tuple[int, int]:
        return Box.do_get_preferred_height_for_width(self, self._fixed_width)

    def do_get_preferred_height_for_width(self, _width: int) -> tuple[int, int]:
        return Box.do_get_preferred_height_for_width(self, self._fixed_width)


class UIWindowView(Box):
    """Clickable horizontal/vertical columns + floating window bar with animated hover Card."""

    def __init__(
        self,
        *,
        orientation: Literal["h", "v"] = "h",
        edge: str = "top",
        bar_align: Literal["start", "center"] = "start",
        on_focus_window: Callable[[int], None],
        on_layout_changed: Callable[[], None] | None = None,
        is_animating: Callable[[], bool] | None = None,
        preview_service: WindowPreviewService | None = None,
        reduced_motion: bool = False,
        transition_ms: int = 200,
        empty_text: str | None = None,
        icon_size: int = 18,
        name: str | None = "window-columns-bar",
        style_classes: Sequence[str] = (),
        style: ElementStyle | dict[str, Any] | str | None = None,
    ):
        self._bar_orientation: Literal["h", "v"] = "v" if orientation == "v" else "h"
        self._edge = edge if edge in ("top", "bottom", "left", "right") else ("left" if self._bar_orientation == "v" else "top")
        self._bar_align: Literal["start", "center"] = "center" if bar_align == "center" else "start"
        outer_orientation: Literal["h", "v"] = "v" if self._bar_orientation == "h" else "h"
        super().__init__(
            name=name,
            orientation=outer_orientation,
            spacing=0,
            h_align=self._bar_align if self._bar_orientation == "h" else "start",
            v_align="start" if self._bar_orientation == "h" else self._bar_align,
        )
        apply_style_classes(self, ("ui-window-view", f"orientation-{self._bar_orientation}", *style_classes))
        if style is not None:
            apply_element_style(self, style)

        self._on_focus_window = on_focus_window
        self._on_layout_changed = on_layout_changed
        self._is_animating = is_animating
        self._preview_service = preview_service
        self._transition_ms = 0 if reduced_motion else transition_ms
        self._empty_text = empty_text
        self._icon_size = max(12, int(icon_size))

        self._structure_sig: tuple | None = None
        self._content_sig: tuple | None = None
        self._windows_by_id: dict[int, tuple[WindowInfo, int | None]] = {}
        self._win_buttons: dict[int, UIButton] = {}
        self._col_groups: dict[int, Box] = {}
        self._floating_group: Box | None = None
        self._hovered_win_id: int | None = None
        self._hovered_win_ids: set[int] = set()
        self._hover_clear_id: int | None = None
        self._preview_sig: tuple | None = None
        self._preview_card_inner: UICard | None = None
        self._preview_thumb: UIMediaImage | None = None
        self._preview_mockup: Box | None = None

        if self._preview_service is not None:
            self._preview_service.subscribe(self._on_preview_frame_updated)
            self.connect("destroy", self._on_bar_destroy)

        self.icons_row = Box(
            name="window-columns-icons",
            orientation=self._bar_orientation,
            spacing=6,
            h_align=self._bar_align if self._bar_orientation == "h" else "start",
            v_align="center" if self._bar_orientation == "h" else self._bar_align,
        )

        card_h_align = self._bar_align if self._bar_orientation == "h" else "start"
        card_v_align = "start" if self._bar_orientation == "h" else self._bar_align
        self.preview_card = _FixedWidthPreviewBox(
            width=240,
            name="window-hover-preview",
            orientation="v",
            spacing=6,
            style_classes=["win-hover-preview", f"edge-{self._edge}"],
            h_align=card_h_align,
            v_align=card_v_align,
        )
        if reduced_motion:
            rev_transition = "none"
        elif self._bar_orientation == "v":
            rev_transition = "slide-left" if self._edge == "right" else "slide-right"
        else:
            rev_transition = "slide-up" if self._edge == "bottom" else "slide-down"
        self.preview_revealer = Revealer(
            transition_type=rev_transition,
            transition_duration=0 if reduced_motion else min(180, transition_ms),
            child_revealed=False,
            h_align=card_h_align,
            v_align=card_v_align,
            child=self.preview_card,
        )
        self.preview_revealer.set_no_show_all(True)
        self.preview_revealer.hide()
        self.preview_revealer.connect("notify::child-revealed", self._on_preview_settled)

        if (self._bar_orientation == "h" and self._edge == "bottom") or (
            self._bar_orientation == "v" and self._edge == "right"
        ):
            self.add(self.preview_revealer)
            self.add(self.icons_row)
        else:
            self.add(self.icons_row)
            self.add(self.preview_revealer)

    def _on_bar_destroy(self, *_args) -> None:
        if self._preview_service is not None:
            self._preview_service.unsubscribe(self._on_preview_frame_updated)
            if self._hovered_win_id is not None:
                self._preview_service.set_hovered_window(None)

    def _preview_subtitle(self, win: WindowInfo, col_idx: int | None, *, has_img: bool, is_live: bool) -> str:
        loc = "floating" if win.is_floating else (f"column {col_idx}" if col_idx is not None else "tiled")
        app = win.app_id.strip() or "application"
        if not has_img:
            return f"{app} • {loc}"
        tag = "live" if is_live else "cached"
        return f"{app} • {loc} • {tag}"

    @staticmethod
    def _apply_preview_media(
        thumb: UIMediaImage,
        mockup: Box | None,
        pb: Any,
    ) -> None:
        if pb is not None:
            thumb.canvas.set_mockup_mode(False)
            if mockup is not None:
                mockup.hide()
            thumb.set_pixbuf(pb, fit="cover")
        else:
            thumb.canvas.set_mockup_mode(True, header_height=24)
            thumb.set_pixbuf(None)
            thumb.placeholder_label.hide()
            if mockup is not None:
                mockup.show()

    def _on_preview_frame_updated(self, win_id: int) -> None:
        if self._hovered_win_id != win_id or self._preview_thumb is None or self._preview_service is None:
            return
        entry = self._windows_by_id.get(win_id)
        if entry is None:
            return
        win, col_idx = entry
        pb, is_live = self._preview_service.get_preview(win_id)
        if pb is not None:
            self._apply_preview_media(self._preview_thumb, self._preview_mockup, pb)
        if self._preview_card_inner is not None:
            self._preview_card_inner.subtitle_label.set_label(
                self._preview_subtitle(win, col_idx, has_img=(pb is not None), is_live=is_live)
            )

    @staticmethod
    def _build_window_mockup(win: WindowInfo, col_idx: int | None) -> Box:
        """Build a small generic window mockup displaying key metadata when no screenshot exists."""
        frame = Box(
            name="win-preview-mockup",
            orientation="v",
            spacing=0,
            style_classes=["win-mockup-frame"],
            h_expand=True,
            v_expand=True,
            h_align="fill",
            v_align="fill",
        )
        titlebar = Box(
            orientation="h",
            spacing=4,
            style_classes=["win-mockup-titlebar"],
            v_align="center",
        )

        mini_icon = UIMediaImage(size=12, border_radius=3, draw_frame=False, placeholder_text="")
        mini_icon.set_app_icon(win.app_id, icon_size=12)
        titlebar.add(mini_icon)

        bar_app = win.app_id.strip() or "window"
        titlebar.add(
            UIText(
                bar_app,
                ellipsize=True,
                h_expand=True,
                style_classes=["win-mockup-bar-title"],
            )
        )

        for variant in ("max", "min", "close"):
            dot = Box(style_classes=["win-mockup-dot", variant], v_align="center")
            dot.set_size_request(6, 6)
            titlebar.add(dot)

        frame.add(titlebar)

        body = Box(
            orientation="v",
            spacing=2,
            style_classes=["win-mockup-body"],
            h_expand=True,
            v_expand=True,
            h_align="fill",
            v_align="center",
        )
        body.add(
            UIText(
                window_display_title(win),
                ellipsize=True,
                h_align="center",
                style_classes=["win-mockup-app"],
            )
        )
        loc = "floating" if win.is_floating else (f"column {col_idx}" if col_idx is not None else "tiled")
        state = " • focused" if win.is_focused else (" • urgent" if win.is_urgent else "")
        body.add(
            UIText(
                f"{loc}{state}",
                ellipsize=True,
                h_align="center",
                style_classes=["win-mockup-meta"],
            )
        )
        if win.window_size is not None and win.window_size[0] > 0 and win.window_size[1] > 0:
            size_text = f"{int(round(win.window_size[0]))} × {int(round(win.window_size[1]))}"
        else:
            size_text = "preview pending"
        body.add(
            UIText(
                size_text,
                ellipsize=True,
                h_align="center",
                style_classes=["win-mockup-meta"],
            )
        )
        frame.add(body)
        frame.show_all()
        frame.set_no_show_all(True)
        return frame

    def _on_preview_settled(self, *_args) -> None:
        if not self.preview_revealer.get_reveal_child() and not self.preview_revealer.get_child_revealed():
            self.preview_revealer.hide()
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _cancel_hover_clear(self) -> None:
        if self._hover_clear_id is not None:
            GLib.source_remove(self._hover_clear_id)
            self._hover_clear_id = None

    def clear_hover_preview(self) -> None:
        """Collapse the hover preview; the revealer hides it once the slide finishes."""
        self._cancel_hover_clear()
        self._hovered_win_ids.clear()
        self._preview_sig = None
        self._preview_card_inner = None
        self._preview_thumb = None
        self._preview_mockup = None
        if self._preview_service is not None:
            self._preview_service.set_hovered_window(None)
        if self._hovered_win_id is None and not self.preview_revealer.get_visible():
            return
        self._hovered_win_id = None
        self.preview_revealer.set_reveal_child(False)
        if self._transition_ms <= 0:
            self.preview_revealer.hide()
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _show_hover_preview(self, win: WindowInfo, col_idx: int | None) -> None:
        self._cancel_hover_clear()
        title = window_display_title(win)
        pb = None
        is_live = False
        if self._preview_service is not None:
            pb, is_live = self._preview_service.get_preview(win.id)
        subtitle = self._preview_subtitle(win, col_idx, has_img=(pb is not None), is_live=is_live)
        preview_sig = (
            win.id,
            win.title,
            win.app_id,
            win.is_focused,
            win.is_urgent,
            col_idx,
            win.is_floating,
            win.window_size,
        )

        if (
            self._hovered_win_id == win.id
            and self._preview_sig is not None
            and self._preview_sig[2:] == preview_sig[2:]
            and self.preview_revealer.get_reveal_child()
            and self._preview_card_inner is not None
        ):
            self._preview_sig = preview_sig
            self._preview_card_inner.title_label.set_label(title)
            self._preview_card_inner.subtitle_label.set_label(subtitle)
            if self._preview_thumb is not None:
                self._apply_preview_media(self._preview_thumb, self._preview_mockup, pb)
            return

        self._hovered_win_id = win.id
        self._preview_sig = preview_sig
        clear_container(self.preview_card)
        self._preview_thumb = None
        self._preview_mockup = None

        pill: UIPill | None = None
        if win.is_focused:
            pill = UIPill("FOCUSED", variant="focused")
        elif win.is_urgent:
            pill = UIPill("URGENT", variant="urgent")

        card = UICard(
            variant="media",
            orientation="h",
            title=title,
            subtitle=subtitle,
            leading=None,
            pill=pill,
            style_classes=["ui-win-preview-inner"],
        )
        card.title_label.set_max_width_chars(-1)
        card.subtitle_label.set_max_width_chars(-1)
        card.subtitle_label.show()
        self._preview_card_inner = card
        self.preview_card.add(card)

        thumb = UIMediaImage(
            width=218,
            height=136,
            border_radius=8,
            fit="cover",
            draw_frame=True,
            placeholder_text="",
            h_expand=True,
            style_classes=["win-preview-thumb"],
        )
        mockup = self._build_window_mockup(win, col_idx)
        if thumb.overlay is not None:
            thumb.overlay.add_overlay(mockup)
            thumb.overlay.set_overlay_pass_through(mockup, True)
        self._preview_mockup = mockup
        self._apply_preview_media(thumb, mockup, pb)
        self._preview_thumb = thumb
        self.preview_card.add(thumb)

        self.preview_card.show_all()
        self.preview_revealer.show()
        self.preview_revealer.set_reveal_child(True)
        self.queue_resize()
        if self._preview_service is not None:
            self._preview_service.set_hovered_window(win.id)
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _on_win_enter(self, win_id: int) -> bool:
        if self._is_animating is not None and self._is_animating():
            return False
        self._hovered_win_ids.add(win_id)
        entry = self._windows_by_id.get(win_id)
        if entry is not None:
            win, col_idx = entry
            self._show_hover_preview(win, col_idx)
        return False

    def _on_win_leave(self, win_id: int, event) -> bool:
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self._hovered_win_ids.discard(win_id)
        self._cancel_hover_clear()
        self._hover_clear_id = GLib.timeout_add(110, self._commit_win_leave)
        return False

    def _commit_win_leave(self) -> bool:
        self._hover_clear_id = None
        if not self._hovered_win_ids:
            self.clear_hover_preview()
        return False

    @staticmethod
    def _set_state_classes(widget: Gtk.Widget, classes: tuple[str, ...]) -> None:
        ctx = widget.get_style_context()
        for cls in ("multi", "focused", "urgent", "floating"):
            ctx.remove_class(cls)
        for cls in classes:
            ctx.add_class(cls)

    def _sync_button_state(self, btn: UIButton, win: WindowInfo) -> None:
        """Update a button in place; replacing it under the pointer causes hover flicker."""
        classes: list[str] = []
        if win.is_floating:
            classes.append("floating")
        if win.is_focused:
            classes.append("focused")
        if win.is_urgent:
            classes.append("urgent")
        self._set_state_classes(btn, tuple(classes))
        from .primitives import set_accessible_name

        set_accessible_name(btn, f"Focus {window_display_title(win)}")

    def _handle_win_click(self, win_id: int) -> None:
        if self._is_animating is not None and self._is_animating():
            return
        self._on_focus_window(win_id)

    def _build_win_button(self, win: WindowInfo) -> UIButton:
        icon_img = UIMediaImage(
            size=self._icon_size,
            border_radius=4,
            draw_frame=False,
            placeholder_text="",
        )
        icon_img.set_app_icon(win.app_id, icon_size=self._icon_size)
        btn = UIButton(
            variant="tile",
            child=icon_img,
            style_classes=["win-btn"],
            on_clicked=lambda *_, wid=win.id: self._handle_win_click(wid),
            on_hover_enter=lambda *_, wid=win.id: self._on_win_enter(wid),
            on_hover_leave=lambda _w, ev, wid=win.id: self._on_win_leave(wid, ev),
        )
        self._sync_button_state(btn, win)
        self._win_buttons[win.id] = btn
        return btn

    def refresh(self, snap: ColumnsSnapshot) -> bool:
        """Refresh icons, rebuilding only when the set/order of windows changes."""
        structure_sig = (
            snap.workspace_id,
            tuple((col.index, tuple(w.id for w in col.windows)) for col in snap.columns),
            tuple(w.id for w in snap.floating_windows),
        )
        content_sig = (
            tuple(
                (
                    col.index,
                    col.is_focused,
                    col.has_urgent,
                    tuple((w.id, w.title, w.app_id, w.is_focused, w.is_urgent) for w in col.windows),
                )
                for col in snap.columns
            ),
            tuple(
                (w.id, w.title, w.app_id, w.is_focused, w.is_urgent) for w in snap.floating_windows
            ),
        )
        if structure_sig == self._structure_sig and content_sig == self._content_sig:
            return False
        self._content_sig = content_sig
        self._windows_by_id.clear()

        group_ori: Literal["h", "v"] = "h" if self._bar_orientation == "h" else "v"
        sep_ori: Literal["h", "v"] = "v" if self._bar_orientation == "h" else "h"

        if structure_sig != self._structure_sig:
            self._structure_sig = structure_sig
            clear_container(self.icons_row)
            self._win_buttons.clear()
            self._col_groups.clear()
            self._floating_group = None

            if not snap.columns and not snap.floating_windows:
                if self._empty_text:
                    self.icons_row.add(UIText(self._empty_text, role="muted"))
                self.clear_hover_preview()
                self.icons_row.show_all()
                return True

            for col in snap.columns:
                group = Box(orientation=group_ori, spacing=4, style_classes=["col-group"], v_align="center")
                col_classes: list[str] = []
                if col.is_multi:
                    col_classes.append("multi")
                if col.is_focused:
                    col_classes.append("focused")
                if col.has_urgent:
                    col_classes.append("urgent")
                self._set_state_classes(group, tuple(col_classes))
                for win in col.windows:
                    self._windows_by_id[win.id] = (win, col.index)
                    group.add(self._build_win_button(win))
                self._col_groups[col.index] = group
                self.icons_row.add(group)

            if snap.columns and snap.floating_windows:
                sep = UIDivider(
                    orientation=sep_ori,
                    name="col-floating-sep",
                    style_classes=["col-floating-sep"],
                )
                self.icons_row.add(sep)

            if snap.floating_windows:
                flt_group = Box(
                    orientation=group_ori,
                    spacing=4,
                    style_classes=["col-group", "floating-group"],
                    v_align="center",
                )
                self._floating_group = flt_group
                for win in snap.floating_windows:
                    self._windows_by_id[win.id] = (win, None)
                    flt_group.add(self._build_win_button(win))
                self.icons_row.add(flt_group)
        else:
            for col in snap.columns:
                group = self._col_groups.get(col.index)
                if group is not None:
                    group_classes: list[str] = []
                    if col.is_multi:
                        group_classes.append("multi")
                    if col.is_focused:
                        group_classes.append("focused")
                    if col.has_urgent:
                        group_classes.append("urgent")
                    self._set_state_classes(group, tuple(group_classes))
                for win in col.windows:
                    self._windows_by_id[win.id] = (win, col.index)
                    btn = self._win_buttons.get(win.id)
                    if btn is not None:
                        self._sync_button_state(btn, win)
            for win in snap.floating_windows:
                self._windows_by_id[win.id] = (win, None)
                btn = self._win_buttons.get(win.id)
                if btn is not None:
                    self._sync_button_state(btn, win)
            if not self._windows_by_id and self._hovered_win_id is not None:
                self.clear_hover_preview()

        if self._hovered_win_id is not None:
            if self._hovered_win_id in self._windows_by_id:
                win, ci = self._windows_by_id[self._hovered_win_id]
                self._show_hover_preview(win, ci)
            else:
                self.clear_hover_preview()

        self.icons_row.show_all()
        return True
