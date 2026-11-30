"""Expanded Dynamic Island sections: shared AudioCardView, CollapsibleCardListSection, MPRIS/MPD player, active audio outputs, and notification history."""

from __future__ import annotations

import os
import time
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.button import Button
from fabric.widgets.eventbox import EventBox
from fabric.widgets.image import Image
from fabric.widgets.label import Label
from fabric.widgets.scale import Scale
from fabric.widgets.scrolledwindow import ScrolledWindow

from ..services.audio import AudioOutputStream
from ..services.mpd import MpdState
from ..services.mpris import MprisSourceSummary, MprisState, format_duration_us
from ..services.notifications import NotificationRecord, format_relative_timestamp
from .helpers import CenteredButton, CenteredLabel, clear_box, load_app_icon, make_label, set_accessible_name


def _enable_native_smooth_scroll(scroll: Gtk.ScrolledWindow, content: Gtk.Widget) -> None:
    """Ensure native GTK3 smooth & kinetic trackpad scrolling propagates through child containers."""
    mask = Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK
    scroll.add_events(mask)
    content.add_events(mask)
    if (viewport := scroll.get_child()) is not None:
        viewport.add_events(mask)


def _forward_scale_scroll_to_list(scale: Gtk.Scale, scroll: Gtk.ScrolledWindow | None) -> None:
    """Prevent Scale widgets inside a ScrolledWindow from hijacking vertical trackpad scrolls."""
    if scroll is None:
        return

    def _on_scale_scroll(_w, event) -> bool:
        try:
            scroll.event(event.copy())
        except Exception:
            pass
        return True

    scale.connect("scroll-event", _on_scale_scroll)


AUDIO_ART_SIZE = 46


class AudioCardView(Box):
    """Shared card for MPRIS, MPD, and active PipeWire/PulseAudio output streams."""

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
    ):
        super().__init__(orientation="h", spacing=8, v_align="center")
        if card_style_class:
            self.get_style_context().add_class(card_style_class)

        self._show_media_controls = show_media_controls
        self._on_previous = on_previous
        self._on_play_pause = on_play_pause
        self._on_next = on_next
        self._on_seek = on_seek
        self._on_toggle_mute = on_toggle_mute
        self._on_set_volume = on_set_volume
        self._on_art_click = on_art_click

        self._seeking = False
        self._updating_seek = False
        self._vol_dragging = False
        self._updating_vol = False
        self._has_media = False
        self._last_artwork_path: str | None = None
        self._last_app_icon_key: str | None = None

        # Forced-square art/icon container shared across all audio cards
        self.art_box = Box(name="music-art-box", h_align="center", v_align="center")
        self.art_box.get_style_context().add_class("audio-art-box")
        self.art_box.set_size_request(AUDIO_ART_SIZE, AUDIO_ART_SIZE)

        self.art_placeholder = CenteredLabel("♪", name="music-art-placeholder", center_vertical=True)
        self.art_placeholder.set_hexpand(True)
        self.art_placeholder.set_vexpand(True)
        self.art_placeholder.set_no_show_all(True)

        self.art_image = Image(size=AUDIO_ART_SIZE)
        self.art_image.set_no_show_all(True)

        self.app_icon_slot = Box(h_align="center", v_align="center")
        self.app_icon_slot.set_hexpand(True)
        self.app_icon_slot.set_vexpand(True)
        self.app_icon_slot.set_no_show_all(True)

        self.art_box.pack_start(self.art_placeholder, True, True, 0)
        self.art_box.pack_start(self.art_image, True, True, 0)
        self.art_box.pack_start(self.app_icon_slot, True, True, 0)
        self.art_placeholder.show()
        self.art_image.hide()
        self.app_icon_slot.hide()

        self.art_button = Button(
            child=self.art_box,
            style_classes=["art-btn"],
            on_clicked=lambda *_: self._handle_art_click(),
        )
        self.art_button.set_size_request(AUDIO_ART_SIZE, AUDIO_ART_SIZE)
        self.art_button.set_can_focus(False)
        self.art_button.set_focus_on_click(False)
        self._sync_art_interactivity()

        # Right: title, subtitle, compact stacked slider rows (time + volume)
        self.title_lbl = make_label(
            "Nothing playing",
            css_class="panel-title",
            ellipsize=True,
            max_chars=52,
            h_expand=True,
        )
        self.subtitle_lbl = make_label(
            "",
            css_class="panel-subtitle",
            ellipsize=True,
            max_chars=52,
            h_expand=True,
        )
        self.subtitle_lbl.set_no_show_all(True)
        self.subtitle_lbl.hide()

        header_col = Box(
            orientation="v",
            spacing=0,
            h_expand=True,
            children=[self.title_lbl, self.subtitle_lbl],
        )
        slider_rows: list[Gtk.Widget] = []

        self.seek_scale: Scale | None = None
        self.prev_btn: CenteredButton | None = None
        self.play_btn: CenteredButton | None = None
        self.next_btn: CenteredButton | None = None
        if show_media_controls:
            time_icon = CenteredLabel("\uf017", css_class="slider-icon", center_vertical=True)
            time_icon.set_size_request(16, 14)

            self.seek_scale = Scale(
                name="music-seek",
                value=0.0,
                min_value=0.0,
                max_value=1.0,
                draw_value=False,
                h_expand=True,
                v_align="center",
                style_classes=["card-slider"],
            )
            self.seek_scale.set_can_focus(False)
            self.seek_scale.set_size_request(90, -1)
            self.seek_scale.connect("button-press-event", self._on_seek_press)
            self.seek_scale.connect("button-release-event", self._on_seek_release)
            self.seek_scale.connect("change-value", self._on_seek_change)
            _forward_scale_scroll_to_list(self.seek_scale, scroll_container)
            set_accessible_name(self.seek_scale, "Playback progress")

            self.prev_btn = CenteredButton(
                label="⏮",
                center_vertical=True,
                style_classes=["action-btn", "compact-ctrl"],
                on_clicked=lambda *_: self._on_previous() if self._on_previous else None,
            )
            self.play_btn = CenteredButton(
                label="▶",
                center_vertical=True,
                style_classes=["action-btn", "compact-ctrl"],
                on_clicked=lambda *_: self._on_play_pause() if self._on_play_pause else None,
            )
            self.next_btn = CenteredButton(
                label="⏭",
                center_vertical=True,
                style_classes=["action-btn", "compact-ctrl"],
                on_clicked=lambda *_: self._on_next() if self._on_next else None,
            )
            for b in (self.prev_btn, self.play_btn, self.next_btn):
                b.set_can_focus(False)
                b.set_focus_on_click(False)
            set_accessible_name(self.prev_btn, "Previous track")
            set_accessible_name(self.play_btn, "Play or pause")
            set_accessible_name(self.next_btn, "Next track")

            media_row = Box(
                orientation="h",
                spacing=4,
                v_align="center",
                h_expand=True,
                children=[time_icon, self.seek_scale, self.prev_btn, self.play_btn, self.next_btn],
            )
            slider_rows.append(media_row)

        self.mute_btn = CenteredButton(
            label="\uf028",
            center_vertical=True,
            style_classes=["slider-icon-btn", "audio-mute-btn"],
            on_clicked=lambda *_: self._on_toggle_mute() if self._on_toggle_mute else None,
        )
        self.mute_btn.set_size_request(16, 14)
        self.mute_btn.set_can_focus(False)
        self.mute_btn.set_focus_on_click(False)

        self.vol_scale = Scale(
            name="audio-stream-vol",
            value=100.0,
            min_value=0.0,
            max_value=100.0,
            draw_value=False,
            h_expand=True,
            v_align="center",
            style_classes=["card-slider", "audio-vol"],
        )
        self.vol_scale.set_can_focus(False)
        self.vol_scale.set_size_request(90, -1)
        self.vol_scale.connect("button-press-event", self._on_vol_press)
        self.vol_scale.connect("button-release-event", self._on_vol_release)
        self.vol_scale.connect("change-value", self._on_vol_change)
        _forward_scale_scroll_to_list(self.vol_scale, scroll_container)
        set_accessible_name(self.vol_scale, "Output volume")

        vol_row = Box(
            orientation="h",
            spacing=4,
            v_align="center",
            h_expand=True,
            children=[self.mute_btn, self.vol_scale],
        )
        slider_rows.append(vol_row)

        controls_col = Box(
            orientation="v",
            spacing=0,
            h_expand=True,
            children=slider_rows,
        )

        right_col = Box(
            orientation="v",
            spacing=2,
            v_align="center",
            h_expand=True,
            children=[header_col, controls_col],
        )

        self.add(self.art_button)
        self.add(right_col)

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

    def _on_seek_press(self, *_args) -> bool:
        self._seeking = True
        return False

    def _on_seek_release(self, *_args) -> bool:
        if self._seeking and self.seek_scale is not None:
            self._seeking = False
            if self._on_seek is not None:
                self._on_seek(float(self.seek_scale.get_value()))
        return False

    def _on_seek_change(self, _scale, _scroll, value: float) -> bool:
        if self._updating_seek:
            return False
        if not self._seeking and self._on_seek is not None:
            self._on_seek(max(0.0, min(1.0, float(value))))
        return False

    def _set_seek_scale(self, fraction: float) -> None:
        if self.seek_scale is None:
            return
        self._updating_seek = True
        self.seek_scale.set_value(fraction)
        self._updating_seek = False

    def _on_vol_press(self, *_args) -> bool:
        self._vol_dragging = True
        return False

    def _on_vol_release(self, *_args) -> bool:
        if self._vol_dragging:
            self._vol_dragging = False
            if self._on_set_volume is not None:
                self._on_set_volume(float(self.vol_scale.get_value()))
        return False

    def _on_vol_change(self, _scale, _scroll, value: float) -> bool:
        if self._updating_vol:
            return False
        if not self._vol_dragging and self._on_set_volume is not None:
            self._on_set_volume(max(0.0, min(150.0, float(value))))
        return False

    def _update_visual_icon(self, *, artwork_path: str | None = None, app_icon_key: str | None = None) -> None:
        if artwork_path:
            if artwork_path != self._last_artwork_path or not self.art_image.get_visible():
                self._last_artwork_path = artwork_path
                self._last_app_icon_key = None
                if os.path.isfile(artwork_path):
                    try:
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                            artwork_path, AUDIO_ART_SIZE, AUDIO_ART_SIZE, True
                        )
                        self.art_image.set_from_pixbuf(pb)
                        self.art_placeholder.hide()
                        self.app_icon_slot.hide()
                        self.art_image.show()
                        return
                    except Exception:
                        pass
            else:
                return

        self._last_artwork_path = None
        if app_icon_key:
            if app_icon_key != self._last_app_icon_key or not self.app_icon_slot.get_visible():
                self._last_app_icon_key = app_icon_key
                clear_box(self.app_icon_slot)
                self.app_icon_slot.add(load_app_icon(app_icon_key, size=26))
                self.app_icon_slot.show_all()
                self.art_image.hide()
                self.art_placeholder.hide()
                self.app_icon_slot.show()
            return

        self._last_app_icon_key = None
        self.art_image.hide()
        self.app_icon_slot.hide()
        self.art_placeholder.show()

    def _refresh_volume(self, audio_stream: AudioOutputStream | None) -> None:
        mctx = self.mute_btn.get_style_context()
        vctx = self.vol_scale.get_style_context()

        if audio_stream is None:
            self.mute_btn.set_label("\uf028")
            mctx.remove_class("muted")
            vctx.remove_class("muted")
            self.mute_btn.set_sensitive(False)
            self.vol_scale.set_sensitive(False)
            self.vol_scale.set_tooltip_text(None)
            self.mute_btn.set_tooltip_text(None)
            if not self._vol_dragging:
                self._updating_vol = True
                self.vol_scale.set_value(0.0)
                self._updating_vol = False
            return

        self.mute_btn.set_sensitive(self._on_toggle_mute is not None)
        self.vol_scale.set_sensitive(self._on_set_volume is not None)

        if audio_stream.muted:
            self.mute_btn.set_label("\uf026")
            mctx.add_class("muted")
            vctx.add_class("muted")
            self.mute_btn.set_tooltip_text("Unmute")
        else:
            self.mute_btn.set_label("\uf028")
            mctx.remove_class("muted")
            vctx.remove_class("muted")
            self.mute_btn.set_tooltip_text("Mute")

        if not self._vol_dragging:
            self._updating_vol = True
            adj = self.vol_scale.get_adjustment()
            if audio_stream.volume > adj.get_upper():
                adj.set_upper(150.0)
            self.vol_scale.set_value(float(audio_stream.volume))
            self._updating_vol = False

        vol_tip = f"{audio_stream.volume}% (Muted)" if audio_stream.muted else f"{audio_stream.volume}%"
        self.vol_scale.set_tooltip_text(vol_tip)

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
            self.title_lbl.set_label("Nothing playing")
            self.subtitle_lbl.set_label("")
            self.subtitle_lbl.hide()
            self._update_visual_icon()
            self._set_seek_scale(0.0)
            if self.seek_scale is not None:
                self.seek_scale.set_sensitive(False)
                self.seek_scale.set_tooltip_text(None)
            if self.prev_btn is not None:
                self.prev_btn.set_sensitive(False)
            if self.play_btn is not None:
                self.play_btn.set_sensitive(False)
                self.play_btn.set_label("▶")
            if self.next_btn is not None:
                self.next_btn.set_sensitive(False)
            self._refresh_volume(audio_stream)
            return

        self.title_lbl.set_label(state.title or "Unknown track")
        if state.artist:
            self.subtitle_lbl.set_label(state.artist)
            self.subtitle_lbl.show()
        else:
            self.subtitle_lbl.hide()

        self._update_visual_icon(artwork_path=state.artwork_path)

        if not self._seeking:
            frac = (state.position_us / state.length_us) if state.length_us > 0 else 0.0
            self._set_seek_scale(max(0.0, min(1.0, frac)))

        if self.seek_scale is not None:
            if state.length_us > 0:
                self.seek_scale.set_tooltip_text(
                    f"{format_duration_us(state.position_us)} / {format_duration_us(state.length_us)}"
                )
            else:
                self.seek_scale.set_tooltip_text(None)

        can_seek = getattr(state, "can_seek", True)
        can_prev = getattr(state, "can_go_previous", True)
        can_next = getattr(state, "can_go_next", True)
        can_play = getattr(state, "can_play", True)
        can_pause = getattr(state, "can_pause", True)

        if self.seek_scale is not None:
            self.seek_scale.set_sensitive(can_seek and state.length_us > 0)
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

        self._refresh_volume(audio_stream)

    def refresh_stream(self, stream: AudioOutputStream) -> None:
        self._has_media = True
        self._sync_art_interactivity()
        self.title_lbl.set_label(stream.display_title)
        app_txt = stream.display_app
        if app_txt:
            self.subtitle_lbl.set_label(app_txt)
            self.subtitle_lbl.show()
        else:
            self.subtitle_lbl.set_label("")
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
                clear_box(self.sources_row)
            self.sources_row.hide()
            return

        sig = tuple(
            (s.bus_name, s.player_name, s.playback_status, s.selected) for s in sources
        )
        if sig == self._sources_sig:
            self.sources_row.show()
            return
        self._sources_sig = sig
        clear_box(self.sources_row)
        for src in sources:
            icon = "▶" if src.playback_status == "Playing" else "⏸"
            classes = ["action-btn", "mpris-source-btn"]
            if src.playback_status == "Playing":
                classes.append("active")
            if src.selected:
                classes.append("selected")
            btn = CenteredButton(
                label=f"{icon} {src.player_name}",
                center_vertical=False,
                style_classes=classes,
                on_clicked=lambda *_, bn=src.bus_name: self._on_select_source(bn),
            )
            btn.set_can_focus(False)
            tip = f"{src.player_name}: {src.title}" if src.title else src.player_name
            btn.set_tooltip_text(tip)
            set_accessible_name(btn, f"Switch player to {src.player_name}")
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


class CollapsibleSection(Box):
    """Shared collapsible section with full-header click-to-toggle and unified styling."""

    def __init__(
        self,
        *,
        name: str,
        title_text: str,
        collapse_label: str,
        body_widget: Gtk.Widget,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
        extra_header_widgets: list[Gtk.Widget] | None = None,
    ):
        super().__init__(name=name, orientation="v", spacing=6)
        self.set_no_show_all(True)
        self._collapse_label = collapse_label
        self._body_widget = body_widget
        self._on_collapsed_changed = on_collapsed_changed
        self._collapsed: bool = bool(default_collapsed)

        self.header_row = Box(orientation="h", spacing=4, v_align="center")
        self.header_row.get_style_context().add_class("section-header-row")
        self.header_title = make_label(title_text, css_class="panel-header", h_expand=True)
        self.collapse_btn = CenteredButton(
            label="\uf054" if self._collapsed else "\uf078",
            center_vertical=True,
            style_classes=["collapse-icon-btn"],
            on_clicked=lambda *_: self.toggle_collapsed(),
        )
        self.collapse_btn.set_can_focus(False)
        self.collapse_btn.set_focus_on_click(False)
        set_accessible_name(
            self.collapse_btn,
            f"{'Expand' if self._collapsed else 'Collapse'} {collapse_label}",
        )

        self.header_row.add(self.collapse_btn)
        self.header_row.add(self.header_title)
        for extra in extra_header_widgets or ():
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

        self._body_widget.set_no_show_all(True)
        self.add(self.header_event_box)
        self.add(self._body_widget)
        self.hide()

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
        self._body_widget.show()

    def _hide_body(self) -> None:
        self._body_widget.hide()

    def toggle_collapsed(self) -> None:
        """Collapse or expand the section body."""
        self._collapsed = not self._collapsed
        if self._collapsed:
            self.collapse_btn.set_label("\uf054")
            set_accessible_name(self.collapse_btn, f"Expand {self._collapse_label}")
            self._hide_body()
        else:
            self.collapse_btn.set_label("\uf078")
            set_accessible_name(self.collapse_btn, f"Collapse {self._collapse_label}")
            self._show_body()
        if self._on_collapsed_changed is not None:
            self._on_collapsed_changed()

    def _reveal_section(self) -> None:
        self.header_row.show_all()
        self.header_event_box.show()
        if self._collapsed:
            self._hide_body()
        else:
            self._show_body()
        self.show()


class PlayControlsSectionView(CollapsibleSection):
    """Collapsible Play Controls section hosting MPRIS and MPD player cards."""

    def __init__(
        self,
        *,
        player_view: PlayerSectionView,
        mpd_divider: Gtk.Separator,
        mpd_view: PlayerSectionView,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
    ):
        self.player_view = player_view
        self.mpd_divider = mpd_divider
        self.mpd_view = mpd_view
        self.body_box = Box(
            name="play-controls-body",
            orientation="v",
            spacing=6,
            children=[player_view, mpd_divider, mpd_view],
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
        self.mpd_divider.set_visible(show_mpris and show_mpd)
        self._reveal_section()


class CollapsibleCardListSection(CollapsibleSection):
    """Shared collapsible scrollable card-list container for Audio Outputs and Notifications."""

    def __init__(
        self,
        *,
        name: str,
        scroll_name: str,
        title_text: str,
        collapse_label: str,
        max_width: int = 444,
        max_height: int = 340,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
        extra_header_widgets: list[Gtk.Widget] | None = None,
    ):
        self.list_box = Box(orientation="v", spacing=4)
        self.scroll = ScrolledWindow(
            name=scroll_name,
            min_content_size=(max_width, 0),
            max_content_size=(max_width, max_height),
            style_classes=["card-list-scroll", "fabric-scroll"],
            propagate_width=True,
            propagate_height=True,
            kinetic_scroll=False,
            overlay_scroll=False,
            h_scrollbar_policy="never",
            v_scrollbar_policy="automatic",
            child=self.list_box,
        )
        _enable_native_smooth_scroll(self.scroll, self.list_box)

        super().__init__(
            name=name,
            title_text=title_text,
            collapse_label=collapse_label,
            body_widget=self.scroll,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
            extra_header_widgets=extra_header_widgets,
        )

    def _show_body(self) -> None:
        self.list_box.show_all()
        if (child := self.scroll.get_child()) is not None:
            child.show_all()
        self.scroll.show()

    def _hide_body(self) -> None:
        self.scroll.hide()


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
            max_width=max_width,
            max_height=220,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
        )
        self._on_toggle_mute = on_toggle_mute
        self._on_set_volume = on_set_volume
        self._on_focus_stream = on_focus_stream
        self._can_focus_stream = can_focus_stream
        self._streams_sig: tuple | None = None
        self._structure_sig: tuple | None = None
        self._row_cards: dict[int, AudioCardView] = {}
        self._streams_by_id: dict[int, AudioOutputStream] = {}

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

    def _build_stream_card(self, stream: AudioOutputStream) -> AudioCardView:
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
        )
        card.refresh_stream(stream)
        self._row_cards[sid] = card
        return card

    def refresh(self, streams: tuple[AudioOutputStream, ...]) -> None:
        active = tuple(s for s in streams if s.is_running)
        if not active:
            self._streams_sig = ()
            self._structure_sig = ()
            self._streams_by_id.clear()
            self._row_cards.clear()
            clear_box(self.list_box)
            self.hide()
            return

        sig = tuple(
            (s.stream_id, s.name, s.description, s.application_id, s.volume, s.muted, s.is_running)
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
            clear_box(self.list_box)
            self._row_cards.clear()
            for stream in active:
                self.list_box.add(self._build_stream_card(stream))
        else:
            for stream in active:
                if card := self._row_cards.get(stream.stream_id):
                    card.refresh_stream(stream)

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
    return " • ".join(parts) if parts else "Notification"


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
) -> tuple[Box, Label]:
    """Build a compact notification card shared between popup and expanded list views."""
    card = Box(orientation="v", spacing=2, style_classes=["notif-card", f"urgency-{rec.urgency}"])
    if focusable:
        card.set_can_focus(True)

    left_group = Box(orientation="h", spacing=6, h_expand=True)
    icon = load_notification_icon(rec.app_icon, size=18, icon_pixbuf=rec.icon_pixbuf)
    if icon is not None:
        left_group.add(icon)

    meta_lbl = make_label(
        format_notification_meta(rec, now),
        css_class="notif-meta",
        ellipsize=True,
        max_chars=44,
        h_expand=True,
    )
    left_group.add(meta_lbl)

    btn_group = Box(orientation="h", spacing=4, h_align="end", v_align="center")
    if can_open:
        open_btn = CenteredButton(
            label="Open",
            center_vertical=True,
            style_classes=["action-btn", "compact-ctrl"],
            on_clicked=lambda *_, r=rec: on_open_app(r),
        )
        open_btn.set_can_focus(False)
        open_btn.set_focus_on_click(False)
        set_accessible_name(open_btn, f"Open {rec.app_name or 'application'}")
        btn_group.add(open_btn)

    dismiss_btn = CenteredButton(
        label="✕",
        center_vertical=True,
        style_classes=["action-btn", "compact-ctrl", "danger"],
        on_clicked=lambda *_, lid=rec.local_id: on_dismiss(lid),
    )
    dismiss_btn.set_can_focus(False)
    dismiss_btn.set_focus_on_click(False)
    set_accessible_name(dismiss_btn, "Dismiss notification")
    btn_group.add(dismiss_btn)

    if on_card_click is not None:
        left_ev = EventBox(events=["button-press"], h_expand=True, child=left_group)
        left_ev.set_visible_window(False)
        left_ev.connect("button-press-event", lambda *_: (on_card_click(), True)[1])
        left_widget: Gtk.Widget = left_ev
    else:
        left_widget = left_group

    top_row = Box(orientation="h", spacing=6, h_expand=True)
    top_row.pack_start(left_widget, True, True, 0)
    top_row.pack_end(btn_group, False, False, 0)
    card.add(top_row)

    if rec.summary or rec.body:
        text_box = Box(orientation="v", spacing=1)
        if rec.summary:
            text_box.add(make_label(rec.summary, css_class="notif-summary", wrap=True, max_chars=56))
        if rec.body:
            text_box.add(make_label(rec.body, css_class="notif-body", wrap=True, max_chars=56))
        click_cb = on_card_click if on_card_click is not None else on_text_click
        if click_cb is not None:
            text_ev = EventBox(events=["button-press"], child=text_box)
            text_ev.set_visible_window(False)
            text_ev.connect("button-press-event", lambda *_: (click_cb(), True)[1])
            card.add(text_ev)
        else:
            card.add(text_box)

    return card, meta_lbl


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
        self.clear_btn = CenteredButton(
            label="\uf1f8",
            style_classes=["action-btn", "compact-ctrl", "danger"],
            on_clicked=lambda *_: self._on_clear(),
        )
        self.clear_btn.set_can_focus(False)
        self.clear_btn.set_focus_on_click(False)
        self.clear_btn.set_tooltip_text("Clear notification history")
        set_accessible_name(self.clear_btn, "Clear notification history")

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
        self._card_items: list[tuple[NotificationRecord, Label, Gtk.Widget]] = []
        self._rendered_signature: tuple[tuple[int, str, str, str], ...] | None = None

    def refresh(self, records: list[NotificationRecord]) -> None:
        if not records:
            self._rendered_signature = ()
            clear_box(self.list_box)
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

        vadj = self.scroll.get_vadjustment()
        saved_y = vadj.get_value() if vadj is not None else 0.0

        focused_id: int | None = None
        toplevel = self.get_toplevel()
        focused_widget = toplevel.get_focus() if isinstance(toplevel, Gtk.Window) else None
        if focused_widget is not None:
            for rec, _meta_lbl, card in self._card_items:
                if focused_widget is card or focused_widget.is_ancestor(card):
                    focused_id = rec.local_id
                    break

        self._rendered_signature = sig
        clear_box(self.list_box)
        self._cards.clear()
        self._card_items.clear()
        self.clear_btn.set_sensitive(True)

        restore_card: Gtk.Widget | None = None
        for idx, rec in enumerate(records):
            card, meta_lbl = self._build_card(rec, idx, now)
            self._cards.append(card)
            self._card_items.append((rec, meta_lbl, card))
            self.list_box.add(card)
            if focused_id is not None and rec.local_id == focused_id:
                restore_card = card

        self._reveal_section()
        if restore_card is not None:
            restore_card.grab_focus()
        if vadj is not None and saved_y > 0.0:
            def _restore_scroll() -> bool:
                upper = max(0.0, vadj.get_upper() - vadj.get_page_size())
                vadj.set_value(min(saved_y, upper))
                return False

            GLib.idle_add(_restore_scroll)

    def _can_open(self, rec: NotificationRecord) -> bool:
        if self._can_open_app is not None:
            return bool(self._can_open_app(rec))
        return bool(rec.desktop_entry)

    def _build_card(self, rec: NotificationRecord, index: int, now: float) -> tuple[Box, Label]:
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
