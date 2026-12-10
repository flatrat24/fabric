"""Expanded Dynamic Island sections built on unified UI elements (`UICard`, `UISlider`, `UIMediaImage`, `UIDropdownList`)."""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.image import Image

from ..services.audio import AudioOutputStream
from ..services.mpd import MpdState
from ..services.mpris import MprisSourceSummary, MprisState, format_duration_us
from ..services.notifications import NotificationRecord, format_relative_timestamp
from .elements import (
    DISMISS_ICON,
    UIButton,
    UICard,
    UIDropdownList,
    UIMediaImage,
    UIScrollArea,
    UISlider,
    UIText,
    clear_container,
    enable_native_smooth_scroll,
    set_accessible_name,
)

AUDIO_ART_SIZE = 46


def _enable_native_smooth_scroll(scroll: Gtk.ScrolledWindow, content: Gtk.Widget) -> None:
    """Ensure native GTK3 smooth & kinetic trackpad scrolling propagates through child containers."""
    enable_native_smooth_scroll(scroll, content)


class AudioCardView(UICard):
    """Shared media/audio card for MPRIS, MPD, and active PipeWire/PulseAudio output streams."""

    def __init__(
        self,
        *,
        show_media_controls: bool = True,
        on_previous: Callable[[], None] | None = None,
        on_play_pause: Callable[[], None] | None = None,
        on_next: Callable[[], None] | None = None,
        on_seek: Callable[[float], None] | None = None,
        on_toggle_mute: Callable[[], None] | None = None,
        on_set_volume: Callable[[float], None] | None = None,
        on_art_click: Callable[[], None] | None = None,
        scroll_container: Gtk.ScrolledWindow | None = None,
        card_style_class: str | None = None,
        fixed_width: int | None = None,
        max_width: int | None = None,
        max_title_chars: int = 28,
        orientation: str = "h",
    ):
        self._show_media_controls = show_media_controls
        self._on_previous = on_previous
        self._on_play_pause = on_play_pause
        self._on_next = on_next
        self._on_seek = on_seek
        self._on_toggle_mute = on_toggle_mute
        self._on_set_volume = on_set_volume
        self._on_art_click = on_art_click

        self._has_media = False
        self._last_artwork_path: str | None = None
        self._last_app_icon_key: str | None = None
        self._art_size: int = AUDIO_ART_SIZE

        # Cover-clipped rounded art/icon container
        self.art_box = UIMediaImage(
            size=AUDIO_ART_SIZE,
            border_radius=10.0,
            fit="cover",
            draw_frame=True,
            placeholder_text="♪",
            placeholder_name="music-art-placeholder",
            name="music-art-box",
            style_classes=["audio-art-box"],
        )
        self.art_placeholder = self.art_box.placeholder_label
        self.art_image = self.art_box.canvas
        self.art_placeholder.show()

        self.art_button = UIButton(
            variant="plain",
            child=self.art_box,
            style_classes=["art-btn"],
            on_clicked=lambda *_: self._handle_art_click(),
        )
        self.art_button.set_size_request(AUDIO_ART_SIZE, AUDIO_ART_SIZE)

        slider_rows: list[Gtk.Widget] = []
        self.seek_slider: UISlider | None = None
        self.seek_scale = None
        self.prev_btn: UIButton | None = None
        self.play_btn: UIButton | None = None
        self.next_btn: UIButton | None = None

        if show_media_controls:
            self.seek_slider = UISlider(
                orientation="h",
                value=0.0,
                min_value=0.0,
                max_value=1.0,
                icon="\uf017",
                on_change=lambda v: self._on_seek(max(0.0, min(1.0, v))) if self._on_seek else None,
                on_release=lambda v: self._on_seek(max(0.0, min(1.0, v))) if self._on_seek else None,
                commit_on_release=True,
                scroll_container=scroll_container,
                scale_name="music-seek",
                accessible_name="Playback progress",
            )
            self.seek_scale = self.seek_slider.scale

            self.prev_btn = UIButton(
                label="⏮",
                variant="compact",
                center_vertical=True,
                accessible_name="Previous track",
                on_clicked=lambda *_: self._on_previous() if self._on_previous else None,
            )
            self.play_btn = UIButton(
                label="▶",
                variant="compact",
                center_vertical=True,
                accessible_name="Play or pause",
                on_clicked=lambda *_: self._on_play_pause() if self._on_play_pause else None,
            )
            self.next_btn = UIButton(
                label="⏭",
                variant="compact",
                center_vertical=True,
                accessible_name="Next track",
                on_clicked=lambda *_: self._on_next() if self._on_next else None,
            )

            media_row = Box(
                orientation="h",
                spacing=4,
                v_align="center",
                h_expand=True,
                children=[self.seek_slider, self.prev_btn, self.play_btn, self.next_btn],
            )
            slider_rows.append(media_row)

        self.vol_slider = UISlider(
            orientation="h",
            value=100.0,
            min_value=0.0,
            max_value=100.0,
            icon="\uf028",
            on_icon_click=lambda: self._on_toggle_mute() if self._on_toggle_mute else None,
            on_change=lambda v: self._on_set_volume(max(0.0, min(150.0, v))) if self._on_set_volume else None,
            on_release=lambda v: self._on_set_volume(max(0.0, min(150.0, v))) if self._on_set_volume else None,
            commit_on_release=False,
            scroll_container=scroll_container,
            scale_name="audio-stream-vol",
            scale_style_classes=["audio-vol"],
            accessible_name="Output volume",
        )
        assert self.vol_slider.icon_button is not None
        self.mute_btn = self.vol_slider.icon_button
        self.mute_btn.get_style_context().add_class("audio-mute-btn")
        self.vol_scale = self.vol_slider.scale
        slider_rows.append(self.vol_slider)

        controls_col = Box(
            orientation="v",
            spacing=0,
            h_expand=True,
            children=slider_rows,
        )

        classes = [card_style_class] if card_style_class else []
        super().__init__(
            variant="media",
            orientation="v" if orientation == "v" else "h",
            title="Nothing playing",
            subtitle="",
            leading=self.art_button,
            body=[controls_col],
            fixed_width=fixed_width,
            max_width=max_width,
            scrollable_when_capped=False,
            style_classes=classes,
        )
        self.title_lbl = self.title_label
        self.subtitle_lbl = self.subtitle_label
        self.title_label.set_max_width_chars(max_title_chars)
        self.subtitle_label.set_max_width_chars(max_title_chars + 2)
        self._sync_art_interactivity()
        if self._show_media_controls and self.right_col is not None:
            self.right_col.connect("size-allocate", self._on_right_col_size_allocate)
            self._sync_art_square_size()

    def _on_right_col_size_allocate(self, _widget, alloc: Gdk.Rectangle) -> None:
        if alloc.height > 1:
            self._sync_art_square_size(int(alloc.height))

    def _sync_art_square_size(self, allocated_h: int | None = None) -> None:
        if not self._show_media_controls or self.right_col is None:
            return
        if allocated_h is not None and allocated_h > 1:
            nat_h = int(allocated_h)
        else:
            _min_h, nat_h = self.right_col.get_preferred_height()
        target = max(AUDIO_ART_SIZE, min(112, int(round(nat_h))))
        if target != self._art_size:
            self._art_size = target
            self.art_box.set_image_size(target, target)
            self.art_button.set_size_request(target, target)

    def _sync_art_interactivity(self) -> None:
        ctx = self.art_button.get_style_context()
        box_ctx = self.art_box.get_style_context()
        interactive = self._on_art_click is not None and self._has_media
        if interactive:
            ctx.add_class("clickable")
            box_ctx.add_class("clickable")
            self.art_button.set_tooltip_text("Focus window")
            set_accessible_name(self.art_button, "Focus window")
        else:
            ctx.remove_class("clickable")
            box_ctx.remove_class("clickable")
            self.art_button.set_tooltip_text(None)
            set_accessible_name(self.art_button, "Media artwork")

    def _handle_art_click(self) -> None:
        if self._on_art_click is not None and self._has_media:
            self._on_art_click()

    def set_controls(
        self,
        *,
        on_previous: Callable[[], None] | None = None,
        on_play_pause: Callable[[], None] | None = None,
        on_next: Callable[[], None] | None = None,
        on_seek: Callable[[float], None] | None = None,
        on_toggle_mute: Callable[[], None] | None = None,
        on_set_volume: Callable[[float], None] | None = None,
        on_art_click: Callable[[], None] | None = None,
    ) -> None:
        self._on_previous = on_previous
        self._on_play_pause = on_play_pause
        self._on_next = on_next
        self._on_seek = on_seek
        self._on_toggle_mute = on_toggle_mute
        self._on_set_volume = on_set_volume
        self._on_art_click = on_art_click
        self._sync_art_interactivity()

    def _update_visual_icon(self, *, artwork_path: str | None = None, app_icon_key: str | None = None) -> None:
        if artwork_path:
            if artwork_path != self._last_artwork_path or self.art_placeholder.get_visible():
                self._last_artwork_path = artwork_path
                self._last_app_icon_key = None
                if self.art_box.set_from_file(artwork_path):
                    return
            else:
                return

        self._last_artwork_path = None
        if app_icon_key:
            if app_icon_key != self._last_app_icon_key or self.art_placeholder.get_visible():
                self._last_app_icon_key = app_icon_key
                self.art_box.set_app_icon(app_icon_key, icon_size=26)
            return

        self._last_app_icon_key = None
        self.art_box.set_placeholder("♪")

    def _refresh_volume(self, audio_stream: AudioOutputStream | None) -> None:
        if audio_stream is None:
            self.vol_slider.set_icon("\uf028", tooltip=None)
            self.vol_slider.set_dimmed(False)
            self.vol_slider.set_interactive(False)
            self.vol_scale.set_tooltip_text(None)
            self.vol_slider.set_value(0.0)
            return

        self.mute_btn.set_sensitive(self._on_toggle_mute is not None)
        self.vol_scale.set_sensitive(self._on_set_volume is not None)

        if audio_stream.muted:
            self.vol_slider.set_icon("\uf026", tooltip="Unmute")
            self.vol_slider.set_dimmed(True)
        else:
            self.vol_slider.set_icon("\uf028", tooltip="Mute")
            self.vol_slider.set_dimmed(False)

        self.vol_slider.set_value(float(audio_stream.volume))
        vol_tip = f"{audio_stream.volume}% (Muted)" if audio_stream.muted else f"{audio_stream.volume}%"
        self.vol_scale.set_tooltip_text(vol_tip)

    @staticmethod
    def _set_label_if_changed(lbl: UIText, text: str) -> None:
        if (lbl.get_label() or "") != text:
            lbl.set_label(text)

    def _set_paused_dimmed(self, paused: bool) -> None:
        ctx = self.get_style_context()
        if paused:
            ctx.add_class("paused")
        else:
            ctx.remove_class("paused")

    def refresh_media(
        self,
        state: MprisState | MpdState,
        audio_stream: AudioOutputStream | None = None,
    ) -> None:
        has_media = getattr(state, "has_player", None)
        if has_media is None:
            has_media = bool(getattr(state, "active", False))
        self._has_media = bool(has_media)
        self._sync_art_interactivity()

        if not has_media:
            self._set_paused_dimmed(True)
            self._set_label_if_changed(self.title_lbl, "nothing playing")
            self._set_label_if_changed(self.subtitle_lbl, "")
            self.subtitle_lbl.hide()
            self._update_visual_icon()
            self._sync_art_square_size()
            if self.seek_slider is not None:
                self.seek_slider.set_value(0.0)
                self.seek_slider.set_interactive(False)
                self.seek_slider.scale.set_tooltip_text(None)
            if self.prev_btn is not None:
                self.prev_btn.set_sensitive(False)
            if self.play_btn is not None:
                self.play_btn.set_sensitive(False)
                self.play_btn.set_label("▶")
            if self.next_btn is not None:
                self.next_btn.set_sensitive(False)
            self._refresh_volume(audio_stream)
            return

        self._set_label_if_changed(self.title_lbl, state.title or "unknown track")
        if state.artist:
            self._set_label_if_changed(self.subtitle_lbl, state.artist)
            self.subtitle_lbl.show()
        else:
            self.subtitle_lbl.hide()

        self._update_visual_icon(artwork_path=state.artwork_path)
        self._sync_art_square_size()

        if self.seek_slider is not None:
            frac = (state.position_us / state.length_us) if state.length_us > 0 else 0.0
            self.seek_slider.set_value(max(0.0, min(1.0, frac)))
            if state.length_us > 0:
                self.seek_slider.scale.set_tooltip_text(
                    f"{format_duration_us(state.position_us)} / {format_duration_us(state.length_us)}"
                )
            else:
                self.seek_slider.scale.set_tooltip_text(None)

        can_seek = getattr(state, "can_seek", True)
        can_prev = getattr(state, "can_go_previous", True)
        can_next = getattr(state, "can_go_next", True)
        can_play = getattr(state, "can_play", True)
        can_pause = getattr(state, "can_pause", True)

        if self.seek_slider is not None:
            self.seek_slider.set_interactive(can_seek and state.length_us > 0)
        if self.prev_btn is not None:
            self.prev_btn.set_sensitive(can_prev)
        if self.next_btn is not None:
            self.next_btn.set_sensitive(can_next)
        if self.play_btn is not None:
            can_toggle = can_pause if state.playback_status == "Playing" else can_play
            self.play_btn.set_sensitive(can_toggle)
            self.play_btn.set_label("⏸" if state.playback_status == "Playing" else "▶")
            set_accessible_name(
                self.play_btn, "Pause" if state.playback_status == "Playing" else "Play"
            )

        self._set_paused_dimmed(state.playback_status != "Playing")
        self._refresh_volume(audio_stream)

    def refresh_stream(self, stream: AudioOutputStream, *, paused: bool | None = None) -> None:
        self._has_media = True
        self._sync_art_interactivity()
        self._set_paused_dimmed((not stream.is_running) if paused is None else bool(paused))
        self._set_label_if_changed(self.title_lbl, stream.display_title)
        app_txt = stream.display_app
        if app_txt:
            self._set_label_if_changed(self.subtitle_lbl, app_txt)
            self.subtitle_lbl.show()
        else:
            self._set_label_if_changed(self.subtitle_lbl, "")
            self.subtitle_lbl.hide()
        icon_key = stream.application_id or stream.name or stream.icon_name
        self._update_visual_icon(app_icon_key=icon_key or None)
        self._refresh_volume(stream)


class PlayerSectionView(Box):
    """MPRIS/MPD now-playing section built on shared AudioCardView + source switcher."""

    def __init__(
        self,
        *,
        on_previous: Callable[[], None],
        on_play_pause: Callable[[], None],
        on_next: Callable[[], None],
        on_seek: Callable[[float], None],
        on_toggle_mute: Callable[[], None] | None = None,
        on_set_volume: Callable[[float], None] | None = None,
        on_art_click: Callable[[], None] | None = None,
        on_select_source: Callable[[str], None] | None = None,
        card_style_class: str | None = None,
        max_width: int | None = None,
    ):
        super().__init__(name="player-section", orientation="v", spacing=6, v_align="center")
        self._on_select_source = on_select_source
        self._sources_sig: tuple | None = None

        self.card = AudioCardView(
            show_media_controls=True,
            on_previous=on_previous,
            on_play_pause=on_play_pause,
            on_next=on_next,
            on_seek=on_seek,
            on_toggle_mute=on_toggle_mute,
            on_set_volume=on_set_volume,
            on_art_click=on_art_click,
            card_style_class=card_style_class,
            max_width=max_width,
        )
        self.add(self.card)

        # Expose inner widget aliases for tests and focus traversal.
        self.art_box = self.card.art_box
        self.art_placeholder = self.card.art_placeholder
        self.art_image = self.card.art_image
        self.art_button = self.card.art_button
        self.title_lbl = self.card.title_lbl
        self.artist_lbl = self.card.subtitle_lbl
        self.seek_scale = self.card.seek_scale
        self.prev_btn = self.card.prev_btn
        self.play_btn = self.card.play_btn
        self.next_btn = self.card.next_btn

        self.sources_row = Box(
            name="mpris-sources-row",
            orientation="h",
            spacing=6,
            h_align="start",
            v_align="center",
        )
        self.sources_row.set_no_show_all(True)
        self.sources_row.hide()
        self.add(self.sources_row)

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
        """Point playback/volume controls at the currently displayed media provider."""
        self.card.set_controls(
            on_previous=on_previous,
            on_play_pause=on_play_pause,
            on_next=on_next,
            on_seek=on_seek,
            on_toggle_mute=on_toggle_mute,
            on_set_volume=on_set_volume,
            on_art_click=on_art_click,
        )

    def _refresh_sources(self, sources: tuple[MprisSourceSummary, ...]) -> None:
        if self._on_select_source is None or len(sources) <= 1:
            if self._sources_sig is not None:
                self._sources_sig = None
                clear_container(self.sources_row)
            self.sources_row.hide()
            return

        sig = tuple(
            (s.bus_name, s.player_name, s.playback_status, s.selected) for s in sources
        )
        if sig == self._sources_sig:
            self.sources_row.show()
            return
        self._sources_sig = sig
        clear_container(self.sources_row)
        for src in sources:
            icon = "▶" if src.playback_status == "Playing" else "⏸"
            classes = ["mpris-source-btn"]
            if src.playback_status == "Playing":
                classes.append("active")
            if src.selected:
                classes.append("selected")
            btn = UIButton(
                label=f"{icon} {src.player_name}",
                variant="action",
                center_vertical=False,
                style_classes=classes,
                tooltip=f"{src.player_name}: {src.title}" if src.title else src.player_name,
                accessible_name=f"Switch player to {src.player_name}",
                on_clicked=lambda *_, bn=src.bus_name: self._on_select_source(bn),
            )
            self.sources_row.add(btn)
        self.sources_row.show_all()
        self.sources_row.show()

    def refresh(
        self,
        state: MprisState | MpdState,
        audio_stream: AudioOutputStream | None = None,
    ) -> None:
        sources = getattr(state, "sources", ()) or ()
        self._refresh_sources(sources)
        self.card.refresh_media(state, audio_stream=audio_stream)


class CollapsibleSection(UIDropdownList):
    """Shared collapsible section built on `UIDropdownList`."""

    def __init__(
        self,
        *,
        name: str,
        title_text: str,
        collapse_label: str,
        body_widget: Gtk.Widget,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
        extra_header_widgets: Sequence[Gtk.Widget] = (),
        orientation: str = "v",
    ):
        super().__init__(
            name=name,
            title_text=title_text,
            collapse_label=collapse_label,
            body_widget=body_widget,
            orientation="h" if orientation == "h" else "v",
            scrollable=False,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
            extra_header_widgets=extra_header_widgets,
        )


class PlayControlsSectionView(CollapsibleSection):
    """Collapsible Play Controls section hosting MPRIS and MPD player cards."""

    def __init__(
        self,
        *,
        player_view: PlayerSectionView,
        mpd_view: PlayerSectionView,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
    ):
        self.player_view = player_view
        self.mpd_view = mpd_view
        self.body_box = Box(
            name="play-controls-body",
            orientation="v",
            spacing=6,
            children=[player_view, mpd_view],
        )
        super().__init__(
            name="play-controls-section",
            title_text="PLAY CONTROLS",
            collapse_label="play controls",
            body_widget=self.body_box,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
        )

    def sync_visibility(self, *, show_mpris: bool, show_mpd: bool) -> None:
        any_visible = show_mpris or show_mpd
        if not any_visible:
            self.hide()
            return
        self.player_view.set_visible(show_mpris)
        self.mpd_view.set_visible(show_mpd)
        self._reveal_section()


class CollapsibleCardListSection(UIDropdownList):
    """Shared collapsible scrollable card-list container built on `UIDropdownList` + `UIScrollArea`."""

    def __init__(
        self,
        *,
        name: str,
        scroll_name: str,
        title_text: str,
        collapse_label: str,
        min_width: int | None = None,
        max_width: int = 444,
        max_height: int = 340,
        propagate_width: bool = True,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
        extra_header_widgets: Sequence[Gtk.Widget] = (),
        orientation: str = "v",
    ):
        super().__init__(
            name=name,
            scroll_name=scroll_name,
            title_text=title_text,
            collapse_label=collapse_label,
            orientation="h" if orientation == "h" else "v",
            scrollable=True,
            min_width=min_width,
            max_width=max_width,
            max_height=max_height,
            propagate_width=propagate_width,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
            extra_header_widgets=extra_header_widgets,
        )
        assert isinstance(self.scroll, UIScrollArea)


class AudioOutputsSectionView(CollapsibleCardListSection):
    """Scrollable list of all active application audio output streams (PipeWire/PulseAudio)."""

    def __init__(
        self,
        *,
        on_toggle_mute: Callable[[int], None],
        on_set_volume: Callable[[int, float], None],
        on_focus_stream: Callable[[AudioOutputStream], None] | None = None,
        can_focus_stream: Callable[[AudioOutputStream], bool] | None = None,
        on_collapsed_changed: Callable[[], None] | None = None,
        default_collapsed: bool = True,
        max_width: int = 444,
    ):
        super().__init__(
            name="audio-outputs-section",
            scroll_name="audio-scroll",
            title_text="AUDIO OUTPUTS",
            collapse_label="active audio outputs",
            min_width=0,
            max_width=max_width,
            max_height=220,
            propagate_width=False,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
        )
        self._max_width = max(240, int(max_width))
        self._on_toggle_mute = on_toggle_mute
        self._on_set_volume = on_set_volume
        self._on_focus_stream = on_focus_stream
        self._can_focus_stream = can_focus_stream
        self._streams_sig: tuple | None = None
        self._structure_sig: tuple | None = None
        self._row_cards: dict[int, AudioCardView] = {}
        self._streams_by_id: dict[int, AudioOutputStream] = {}

    def _card_max_width(self) -> int:
        return max(220, self._max_width - 16)

    def set_max_width(self, max_width: int) -> None:
        clamped = max(240, int(max_width))
        self._max_width = clamped
        self.scroll.set_bounds(min_width=0, max_width=clamped)
        card_cap = self._card_max_width()
        for card in self._row_cards.values():
            card._max_width = card_cap
            card.queue_resize()

    @staticmethod
    def _is_mpd_stream(stream: AudioOutputStream) -> bool:
        name_l = stream.name.lower()
        return name_l == "music player daemon" or stream.icon_name.lower() == "mpd"

    def _can_focus(self, stream: AudioOutputStream) -> bool:
        if self._is_mpd_stream(stream) or self._on_focus_stream is None:
            return False
        if self._can_focus_stream is not None:
            return bool(self._can_focus_stream(stream))
        return True

    def _build_stream_card(self, stream: AudioOutputStream, *, paused: bool | None = None) -> AudioCardView:
        sid = stream.stream_id
        can_focus = self._can_focus(stream)
        card = AudioCardView(
            show_media_controls=False,
            on_toggle_mute=lambda s=sid: self._on_toggle_mute(s),
            on_set_volume=lambda v, s=sid: self._on_set_volume(s, v),
            on_art_click=(
                (lambda s=sid: (
                    self._on_focus_stream(self._streams_by_id[s])
                    if s in self._streams_by_id and self._on_focus_stream is not None
                    else None
                ))
                if can_focus
                else None
            ),
            scroll_container=self.scroll,
            card_style_class="audio-stream-card",
            max_width=self._card_max_width(),
        )
        card.refresh_stream(stream, paused=paused)
        self._row_cards[sid] = card
        return card

    def refresh(
        self,
        streams: tuple[AudioOutputStream, ...],
        *,
        paused_stream_ids: set[int] | frozenset[int] = frozenset(),
    ) -> None:
        active = tuple(s for s in streams if s.is_running)
        if not active:
            self._streams_sig = ()
            self._structure_sig = ()
            self._streams_by_id.clear()
            self._row_cards.clear()
            clear_container(self.list_box)
            self.hide()
            return

        paused_ids = frozenset(paused_stream_ids)
        sig = tuple(
            (
                s.stream_id,
                s.name,
                s.description,
                s.application_id,
                s.volume,
                s.muted,
                s.is_running,
                s.stream_id in paused_ids,
            )
            for s in active
        )
        if sig == self._streams_sig:
            self._reveal_section()
            return
        self._streams_sig = sig
        self._streams_by_id = {s.stream_id: s for s in active}
        self.header_title.set_label(f"AUDIO OUTPUTS ({len(active)})")

        structure_sig = tuple((s.stream_id, self._can_focus(s)) for s in active)
        if structure_sig != self._structure_sig:
            self._structure_sig = structure_sig
            clear_container(self.list_box)
            self._row_cards.clear()
            for stream in active:
                is_paused = (not stream.is_running) or (stream.stream_id in paused_ids)
                self.list_box.add(self._build_stream_card(stream, paused=is_paused))
        else:
            for stream in active:
                if card := self._row_cards.get(stream.stream_id):
                    is_paused = (not stream.is_running) or (stream.stream_id in paused_ids)
                    card.refresh_stream(stream, paused=is_paused)

        self._reveal_section()


def load_notification_icon(
    icon_ref: str, size: int = 24, icon_pixbuf: Any = None
) -> Image | None:
    """Load local icon path, GTK theme icon, or in-memory pixbuf without remote requests."""
    if icon_ref:
        if os.path.isfile(icon_ref):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_ref, size, size, True)
                return Image(pixbuf=pb)
            except Exception:
                return None
        theme = Gtk.IconTheme.get_default()
        if theme is not None and theme.has_icon(icon_ref):
            return Image(icon_name=icon_ref, icon_size=size)
    if icon_pixbuf is not None:
        try:
            scaled = icon_pixbuf.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            return Image(pixbuf=scaled or icon_pixbuf)
        except Exception:
            return None
    return None


def format_notification_meta(rec: NotificationRecord, now: float) -> str:
    """Build non-empty metadata line (app name + relative time) for a notification."""
    parts: list[str] = []
    if rec.app_name:
        parts.append(rec.app_name)
    rel = format_relative_timestamp(rec.timestamp, now=now)
    if rel:
        parts.append(rel)
    return " • ".join(parts) if parts else "notification"


def build_notification_card(
    rec: NotificationRecord,
    *,
    now: float,
    can_open: bool,
    on_open_app: Callable[[NotificationRecord], None],
    on_dismiss: Callable[[int], None],
    on_card_click: Callable[[], None] | None = None,
    on_text_click: Callable[[], None] | None = None,
    focusable: bool = False,
    card_width: int | None = None,
    max_height: int | None = 190,
) -> tuple[UICard, UIText]:
    """Build a notification `UICard` shared between popup and expanded list views."""
    icon_widget: Gtk.Widget | None = None
    if rec.app_icon or rec.icon_pixbuf is not None:
        img = UIMediaImage(size=18, border_radius=4, draw_frame=False, placeholder_text="")
        if img.set_notification_icon(rec.app_icon, icon_pixbuf=rec.icon_pixbuf):
            icon_widget = img

    actions: list[Gtk.Widget] = []
    if rec.on_action is not None:
        action_text = (rec.action_label or "open").lower()
        actions.append(
            UIButton(
                label=action_text,
                variant="compact",
                center_vertical=True,
                accessible_name=action_text,
                on_clicked=lambda *_, cb=rec.on_action: cb(),
            )
        )
    elif can_open:
        actions.append(
            UIButton(
                label="open",
                variant="compact",
                center_vertical=True,
                accessible_name=f"open {rec.app_name or 'application'}",
                on_clicked=lambda *_, r=rec: on_open_app(r),
            )
        )
    actions.append(
        UIButton(
            label=DISMISS_ICON,
            variant="compact",
            center_vertical=True,
            style_classes=["danger"],
            accessible_name="dismiss notification",
            on_clicked=lambda *_, lid=rec.local_id: on_dismiss(lid),
        )
    )

    body_widgets: list[Gtk.Widget] = []
    if rec.summary:
        body_widgets.append(UIText(rec.summary, css_class="notif-summary", wrap=True, max_chars=44))
    if rec.body:
        body_widgets.append(UIText(rec.body, css_class="notif-body", wrap=True, max_chars=44))

    click_cb = on_card_click if on_card_click is not None else on_text_click

    card = UICard(
        variant="info",
        orientation="v",
        title=format_notification_meta(rec, now),
        leading=icon_widget,
        actions=actions,
        body=body_widgets,
        fixed_width=card_width,
        max_height=max_height,
        on_click=click_cb,
        focusable=focusable,
        spacing=2,
        style_classes=["notif-card", f"urgency-{rec.urgency}"],
    )
    card.title_label.get_style_context().remove_class("panel-title")
    card.title_label.get_style_context().add_class("notif-meta")
    card.title_label.set_max_width_chars(34)
    return card, card.title_label


class NotificationsSectionView(CollapsibleCardListSection):
    """Embedded independently scrollable notification history (hidden when empty)."""

    def __init__(
        self,
        *,
        on_open_app: Callable[[NotificationRecord], None],
        on_dismiss: Callable[[int], None],
        on_clear: Callable[[], None],
        can_open_app: Callable[[NotificationRecord], bool] | None = None,
        on_collapsed_changed: Callable[[], None] | None = None,
        default_collapsed: bool = False,
        max_width: int = 444,
    ):
        # nf-fa-trash (\uf1f8) from BlexMono Nerd Font
        self.clear_btn = UIButton(
            label="\uf1f8",
            variant="compact",
            style_classes=["danger"],
            tooltip="Clear notification history",
            accessible_name="Clear notification history",
            on_clicked=lambda *_: self._on_clear(),
        )

        super().__init__(
            name="notifications-section",
            scroll_name="notif-scroll",
            title_text="NOTIFICATIONS",
            collapse_label="notification history",
            max_width=max_width,
            max_height=340,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
            extra_header_widgets=[self.clear_btn],
        )
        self._on_open_app = on_open_app
        self._on_dismiss = on_dismiss
        self._on_clear = on_clear
        self._can_open_app = can_open_app
        self._cards: list[Gtk.Widget] = []
        self._card_items: list[tuple[NotificationRecord, UIText, Gtk.Widget]] = []
        self._rendered_signature: tuple[tuple[int, str, str, str], ...] | None = None

    def refresh(self, records: list[NotificationRecord]) -> None:
        if not records:
            self._rendered_signature = ()
            clear_container(self.list_box)
            self._cards.clear()
            self._card_items.clear()
            self.clear_btn.set_sensitive(False)
            self.hide()
            return

        sig = tuple((r.local_id, r.app_name, r.summary, r.body) for r in records)
        now = time.time()

        if sig == self._rendered_signature:
            for rec, meta_lbl, _card in self._card_items:
                meta_lbl.set_label(format_notification_meta(rec, now))
            self._reveal_section()
            return

        focused_id: int | None = None
        toplevel = self.get_toplevel()
        focused_widget = toplevel.get_focus() if isinstance(toplevel, Gtk.Window) else None
        if focused_widget is not None:
            for rec, _meta_lbl, card in self._card_items:
                if focused_widget is card or focused_widget.is_ancestor(card):
                    focused_id = rec.local_id
                    break

        self._rendered_signature = sig
        restore_card: Gtk.Widget | None = None

        def _rebuild() -> None:
            nonlocal restore_card
            clear_container(self.list_box)
            self._cards.clear()
            self._card_items.clear()
            self.clear_btn.set_sensitive(True)

            for idx, rec in enumerate(records):
                card, meta_lbl = self._build_card(rec, idx, now)
                self._cards.append(card)
                self._card_items.append((rec, meta_lbl, card))
                self.list_box.add(card)
                if focused_id is not None and rec.local_id == focused_id:
                    restore_card = card

            self._reveal_section()

        assert isinstance(self.scroll, UIScrollArea)
        self.scroll.preserve_scroll_during(_rebuild)
        if restore_card is not None:
            restore_card.grab_focus()

    def _can_open(self, rec: NotificationRecord) -> bool:
        if self._can_open_app is not None:
            return bool(self._can_open_app(rec))
        return bool(rec.desktop_entry)

    def _build_card(self, rec: NotificationRecord, index: int, now: float) -> tuple[UICard, UIText]:
        can_open = self._can_open(rec)
        card, meta_lbl = build_notification_card(
            rec,
            now=now,
            can_open=can_open,
            on_open_app=self._on_open_app,
            on_dismiss=self._on_dismiss,
            on_text_click=(lambda r=rec: self._on_open_app(r)) if can_open else None,
            focusable=True,
        )
        card.connect("key-press-event", lambda _w, ev, i=index, r=rec: self._on_card_key(i, r, ev))
        return card, meta_lbl

    def _on_card_key(self, index: int, rec: NotificationRecord, event) -> bool:
        key = event.keyval
        if key == Gdk.KEY_Down and self._cards:
            self._cards[(index + 1) % len(self._cards)].grab_focus()
            return True
        if key == Gdk.KEY_Up and self._cards:
            self._cards[(index - 1) % len(self._cards)].grab_focus()
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            if self._can_open(rec):
                self._on_open_app(rec)
                return True
            return False
        if key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            self._on_dismiss(rec.local_id)
            return True
        return False
