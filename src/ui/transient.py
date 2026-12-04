"""Transient popup views built on unified UI elements (`UIPopup`, `UILevelBar`, `UICard`)."""

from __future__ import annotations

import time
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from fabric.widgets.box import Box

from ..services.mpd import MpdState
from ..services.mpris import MprisState
from ..services.notifications import NotificationRecord
from .elements import UILevelBar, UIPopup, UIText, clear_container, set_accessible_name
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


class BarOnlyView(UIPopup):
    """Clickable OSD level bar popup (volume / brightness) with zero visible text or icons."""

    def __init__(
        self,
        *,
        orientation: str = "h",
        on_click: Callable[[], None] | None = None,
    ):
        self.level_bar = UILevelBar(
            orientation="v" if orientation == "v" else "h",
            length=210,
            accessible_name="System level",
        )
        self.progress = self.level_bar.progress
        super().__init__(
            popup_id="bar-only",
            name="bar-only-view",
            content=self.level_bar,
            on_click=on_click,
            orientation="v" if orientation == "v" else "h",
        )

    def update_level(self, *, kind: str, percentage: int, muted: bool = False) -> None:
        """Update fill level and mute/kind CSS state without showing any visible text."""
        clamped = max(0, min(100, int(percentage)))
        classes = [kind] if kind in ("volume", "brightness") else []
        if kind in ("volume", "brightness"):
            set_accessible_name(
                self.progress,
                "Volume level" if kind == "volume" else "Brightness level",
            )
        self.level_bar.set_level(
            clamped / 100.0,
            dimmed=muted,
            style_classes=classes,
        )


class MultiNotificationPopupView(UIPopup):
    """Multi-notification popup stack; clicking a notification opens the Notifications widget."""

    def __init__(
        self,
        *,
        on_expand: Callable[[], None],
        on_open_app: Callable[[NotificationRecord], None],
        on_dismiss: Callable[[int], None],
        can_open_app: Callable[[NotificationRecord], bool] | None = None,
        popup_width: int = 412,
    ):
        self._on_expand = on_expand
        self._on_open_app = on_open_app
        self._on_dismiss = on_dismiss
        self._can_open_app = can_open_app
        self._popup_width = max(280, int(popup_width))
        self.cards_box = Box(orientation="v", spacing=6)
        super().__init__(
            popup_id="notification",
            name="multi-notif-popup",
            content=self.cards_box,
            on_click=on_expand,
            max_width=self._popup_width,
        )

    def set_popup_width(self, width: int) -> None:
        """Adjust target popup stack width while clamping to active monitor bounds."""
        clamped = max(280, int(width))
        if clamped != self._popup_width:
            self._popup_width = clamped
            self.set_max_width(clamped)
            for card in self.cards_box.get_children():
                card.set_size_request(clamped, -1)

    def show_notifications(self, records: tuple[NotificationRecord, ...]) -> None:
        """Render active popup notifications (newest first)."""
        clear_container(self.cards_box)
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
                card_width=self._popup_width,
                max_height=190,
            )
            self.cards_box.add(card)
        self.cards_box.show_all()


class MusicPopupView(UIPopup):
    """Temporary music popup shared by MPRIS and MPD; clicking opens the Audio/Visual widget."""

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
        self._on_expand = on_expand
        self._popup_width = max(280, int(popup_width))

        self.header_lbl = UIText(
            "MUSIC",
            name="music-popup-meta",
            role="header",
            ellipsize=True,
            max_chars=44,
            h_expand=True,
        )
        self.player_view = PlayerSectionView(
            on_previous=on_previous,
            on_play_pause=on_play_pause,
            on_next=on_next,
            on_seek=on_seek,
            on_toggle_mute=on_toggle_mute,
            on_set_volume=on_set_volume,
            on_art_click=on_art_click,
        )
        inner = Box(
            orientation="v",
            spacing=6,
            children=[self.header_lbl, self.player_view],
        )
        super().__init__(
            popup_id="music",
            name="music-popup-view",
            content=inner,
            on_click=on_expand,
            max_width=self._popup_width,
        )

    def set_popup_width(self, width: int) -> None:
        """Adjust target music popup width while clamping to monitor bounds."""
        clamped = max(280, int(width))
        if clamped != self._popup_width:
            self._popup_width = clamped
            self.set_max_width(clamped)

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
        source = (source_name or player_name or "player").upper()
        status = (state.playback_status or "playing").lower()
        self.header_lbl.set_label(f"{source} • {status}")
        self.player_view.refresh(state, audio_stream=audio_stream)
