"""Shared horizontal window/columns bar with hover-to-preview window details."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.button import Button
from fabric.widgets.revealer import Revealer

from ..services.niri import ColumnsSnapshot, WindowInfo
from .helpers import clear_box, load_app_icon, make_label, set_accessible_name


def window_display_title(win: WindowInfo) -> str:
    return win.title.strip() or win.app_id.strip() or f"Window {win.id}"


class WindowColumnsBar(Box):
    """Shared clickable horizontal columns + floating window bar with hover preview."""

    def __init__(
        self,
        *,
        on_focus_window: Callable[[int], None],
        on_layout_changed: Callable[[], None] | None = None,
        is_animating: Callable[[], bool] | None = None,
        reduced_motion: bool = False,
        transition_ms: int = 200,
        empty_text: str | None = None,
    ):
        super().__init__(
            name="window-columns-bar",
            orientation="v",
            spacing=0,
            h_align="start",
            v_align="start",
        )
        self._on_focus_window = on_focus_window
        self._on_layout_changed = on_layout_changed
        self._is_animating = is_animating
        self._transition_ms = 0 if reduced_motion else transition_ms
        self._empty_text = empty_text
        self._structure_sig: tuple | None = None
        self._content_sig: tuple | None = None
        self._windows_by_id: dict[int, tuple[WindowInfo, int | None]] = {}
        self._win_buttons: dict[int, Button] = {}
        self._col_groups: dict[int, Box] = {}
        self._floating_group: Box | None = None
        self._hovered_win_id: int | None = None
        self._hovered_win_ids: set[int] = set()
        self._hover_clear_id: int | None = None
        self._preview_sig: tuple | None = None
        self._preview_title_label: Gtk.Label | None = None
        self._preview_subtitle_label: Gtk.Label | None = None

        self.icons_row = Box(
            name="window-columns-icons",
            orientation="h",
            spacing=6,
            h_align="start",
            v_align="center",
        )
        self.add(self.icons_row)

        self.preview_card = Box(
            name="window-hover-preview",
            orientation="h",
            spacing=8,
            style_classes=["win-hover-preview"],
            h_align="start",
            v_align="center",
        )
        self.preview_card.set_size_request(240, -1)
        self.preview_revealer = Revealer(
            transition_type="none" if reduced_motion else "slide-down",
            transition_duration=0 if reduced_motion else min(180, transition_ms),
            child_revealed=False,
            h_align="start",
            child=self.preview_card,
        )
        self.preview_revealer.set_no_show_all(True)
        self.preview_revealer.hide()
        self.preview_revealer.connect("notify::child-revealed", self._on_preview_settled)
        self.add(self.preview_revealer)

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
        self._preview_title_label = None
        self._preview_subtitle_label = None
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
        loc = "Floating" if win.is_floating else (f"Column {col_idx}" if col_idx is not None else "Tiled")
        app = win.app_id.strip() or "Application"
        subtitle = f"{app} • {loc}"
        preview_sig = (win.id, win.title, win.app_id, win.is_focused, win.is_urgent, col_idx)

        # Update labels in-place when only title/subtitle changed so hovering never flickers.
        if (
            self._hovered_win_id == win.id
            and self._preview_sig is not None
            and self._preview_sig[2:6] == preview_sig[2:6]
            and self.preview_revealer.get_reveal_child()
            and self._preview_title_label is not None
        ):
            self._preview_sig = preview_sig
            self._preview_title_label.set_label(title)
            if self._preview_subtitle_label is not None:
                self._preview_subtitle_label.set_label(subtitle)
            return

        self._hovered_win_id = win.id
        self._preview_sig = preview_sig
        clear_box(self.preview_card)
        self._preview_title_label = None
        self._preview_subtitle_label = None

        self.preview_card.add(load_app_icon(win.app_id, size=24))

        text_col = Box(orientation="v", spacing=1, h_expand=True)
        title_label = make_label(
            title,
            css_class="panel-title",
            ellipsize=True,
            max_chars=24,
            h_expand=True,
        )
        subtitle_label = make_label(
            subtitle,
            css_class="panel-subtitle",
            ellipsize=True,
            max_chars=24,
            h_expand=True,
        )
        self._preview_title_label = title_label
        self._preview_subtitle_label = subtitle_label
        text_col.add(title_label)
        text_col.add(subtitle_label)
        self.preview_card.add(text_col)

        if win.is_focused:
            pill = make_label("FOCUSED", css_class="state-pill")
            pill.get_style_context().add_class("focused")
            self.preview_card.add(pill)
        elif win.is_urgent:
            pill = make_label("URGENT", css_class="state-pill")
            pill.get_style_context().add_class("urgent")
            self.preview_card.add(pill)

        self.preview_card.show_all()
        self.preview_revealer.show()
        self.preview_revealer.set_reveal_child(True)
        self.queue_resize()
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

    def _sync_button_state(self, btn: Button, win: WindowInfo) -> None:
        """Update a button in place; replacing it under the pointer causes hover flicker."""
        classes: list[str] = []
        if win.is_floating:
            classes.append("floating")
        if win.is_focused:
            classes.append("focused")
        if win.is_urgent:
            classes.append("urgent")
        self._set_state_classes(btn, tuple(classes))
        set_accessible_name(btn, f"Focus {window_display_title(win)}")

    def _build_win_button(self, win: WindowInfo) -> Button:
        btn = Button(
            child=load_app_icon(win.app_id, size=18),
            style_classes=["win-btn"],
            on_clicked=lambda *_, wid=win.id: self._on_focus_window(wid),
        )
        btn.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        btn.connect("enter-notify-event", lambda *_, wid=win.id: self._on_win_enter(wid))
        btn.connect("leave-notify-event", lambda _w, ev, wid=win.id: self._on_win_leave(wid, ev))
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

        if structure_sig != self._structure_sig:
            self._structure_sig = structure_sig
            clear_box(self.icons_row)
            self._win_buttons.clear()
            self._col_groups.clear()
            self._floating_group = None

            if not snap.columns and not snap.floating_windows:
                if self._empty_text:
                    self.icons_row.add(make_label(self._empty_text, css_class="panel-muted"))
                self.clear_hover_preview()
                self.icons_row.show_all()
                return True

            for col in snap.columns:
                group = Box(orientation="h", spacing=4, style_classes=["col-group"], v_align="center")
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
                sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
                sep.set_name("col-floating-sep")
                sep.get_style_context().add_class("col-floating-sep")
                self.icons_row.add(sep)

            if snap.floating_windows:
                flt_group = Box(
                    orientation="h",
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
