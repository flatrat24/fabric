"""Temporary and idle island views: top bump, bar-only OSD, and multi-notification popup."""

from __future__ import annotations

import time
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox

from ..services.mpd import MpdState
from ..services.mpris import MprisState
from ..services.notifications import NotificationRecord
from .helpers import CenteredButton, clear_box, make_label, set_accessible_name
from .modules import PlayerSectionView, build_notification_card


class BumpView(Box):
    """Empty top-center bump; the island applies the configured outer dimensions."""

    def __init__(self):
        super().__init__(
            name="bump-view",
            orientation="h",
            h_align="center",
            v_align="start",
        )


class BarOnlyView(Box):
    """Horizontal level bar with zero visible text, icons, percentages, or tooltips."""

    def __init__(self):
        super().__init__(
            name="bar-only-view",
            orientation="h",
            h_align="center",
            v_align="center",
            v_expand=True,
        )
        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(False)
        self.progress.set_tooltip_text(None)
        self.progress.set_can_focus(False)
        self.progress.set_valign(Gtk.Align.CENTER)
        self.progress.get_style_context().add_class("osd-bar")
        self.progress.set_size_request(210, -1)
        set_accessible_name(self.progress, "System level")
        self.add(self.progress)

    def update_level(self, *, kind: str, percentage: int, muted: bool = False) -> None:
        """Update fill level and mute/kind CSS state without showing any visible text."""
        clamped = max(0, min(100, int(percentage)))
        ctx = self.progress.get_style_context()
        ctx.remove_class("volume")
        ctx.remove_class("brightness")
        if kind in ("volume", "brightness"):
            ctx.add_class(kind)
            set_accessible_name(
                self.progress,
                "Volume level" if kind == "volume" else "Brightness level",
            )

        if muted:
            ctx.add_class("muted")
        else:
            ctx.remove_class("muted")
        self.progress.set_fraction(clamped / 100.0)


class MultiNotificationPopupView(Box):
    """Multi-notification popup stack shown when not expanded; clicking expands full menu."""

    def __init__(
        self,
        *,
        on_expand: Callable[[], None],
        on_open_app: Callable[[NotificationRecord], None],
        on_dismiss: Callable[[int], None],
        can_open_app: Callable[[NotificationRecord], bool] | None = None,
        popup_width: int = 416,
    ):
        super().__init__(name="multi-notif-popup", orientation="v", spacing=6)
        self._on_expand = on_expand
        self._on_open_app = on_open_app
        self._on_dismiss = on_dismiss
        self._can_open_app = can_open_app
        self._popup_width = max(280, int(popup_width))
        self.set_size_request(self._popup_width, -1)

    def set_popup_width(self, width: int) -> None:
        """Adjust target popup stack width while clamping to active monitor bounds."""
        clamped = max(280, int(width))
        if clamped != self._popup_width:
            self._popup_width = clamped
            self.set_size_request(clamped, -1)
            self.queue_resize()

    def show_notifications(self, records: tuple[NotificationRecord, ...]) -> None:
        """Render active popup notifications (newest first) without expanding the full menu."""
        clear_box(self)
        now = time.time()
        for rec in records:
            can_open = (
                bool(self._can_open_app(rec))
                if self._can_open_app is not None
                else bool(rec.desktop_entry)
            )
            card, _meta_lbl = build_notification_card(
                rec,
                now=now,
                can_open=can_open,
                on_open_app=self._on_open_app,
                on_dismiss=self._on_dismiss,
                on_card_click=self._on_expand,
                focusable=False,
            )
            self.add(card)
        self.show_all()


class MusicPopupView(Box):
    """Temporary non-expanded music view shared by MPRIS and native MPD events."""

    def __init__(
        self,
        *,
        on_expand: Callable[[], None],
        on_previous: Callable[[], None],
        on_play_pause: Callable[[], None],
        on_next: Callable[[], None],
        on_seek: Callable[[float], None],
        on_toggle_mute: Callable[[], None] | None = None,
        on_set_volume: Callable[[float], None] | None = None,
        on_art_click: Callable[[], None] | None = None,
        popup_width: int = 416,
    ):
        super().__init__(name="music-popup-view", orientation="v", spacing=6)
        self._on_expand = on_expand
        self._popup_width = max(280, int(popup_width))
        self.set_size_request(self._popup_width, -1)

        self.header_lbl = make_label(
            "MUSIC",
            name="music-popup-meta",
            css_class="panel-header",
            ellipsize=True,
            max_chars=44,
            h_expand=True,
        )
        header_ev = EventBox(events=["button-press"], child=self.header_lbl)
        header_ev.set_visible_window(False)
        header_ev.connect("button-press-event", lambda *_: (self._on_expand(), True)[1])

        self.player_view = PlayerSectionView(
            on_previous=on_previous,
            on_play_pause=on_play_pause,
            on_next=on_next,
            on_seek=on_seek,
            on_toggle_mute=on_toggle_mute,
            on_set_volume=on_set_volume,
            on_art_click=on_art_click,
        )
        self.add(header_ev)
        self.add(self.player_view)
        self.show_all()

    def set_popup_width(self, width: int) -> None:
        """Adjust target music popup width while clamping to monitor bounds."""
        clamped = max(280, int(width))
        if clamped != self._popup_width:
            self._popup_width = clamped
            self.set_size_request(clamped, -1)
            self.queue_resize()

    def set_controls(
        self,
        *,
        on_previous: Callable[[], None],
        on_play_pause: Callable[[], None],
        on_next: Callable[[], None],
        on_seek: Callable[[float], None],
        on_toggle_mute: Callable[[], None] | None = None,
        on_set_volume: Callable[[float], None] | None = None,
        on_art_click: Callable[[], None] | None = None,
    ) -> None:
        """Use the event source's controls without duplicating the popup view."""
        self.player_view.set_controls(
            on_previous=on_previous,
            on_play_pause=on_play_pause,
            on_next=on_next,
            on_seek=on_seek,
            on_toggle_mute=on_toggle_mute,
            on_set_volume=on_set_volume,
            on_art_click=on_art_click,
        )

    def refresh(
        self,
        state: MprisState | MpdState,
        *,
        source_name: str | None = None,
        audio_stream=None,
    ) -> None:
        """Update the shared music popup from either MPRIS or native MPD state."""
        player_name = getattr(state, "player_name", "")
        source = source_name or player_name or "Player"
        status = state.playback_status or "Playing"
        self.header_lbl.set_label(f"{source} • {status}")
        self.player_view.refresh(state, audio_stream=audio_stream)
