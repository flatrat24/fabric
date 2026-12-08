"""Audio/Visual widget module: compact now-playing preview, play controls, audio outputs, and visual display."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Sequence

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from fabric.widgets.box import Box

from ..services.audio import AudioOutputStream, AudioOutputsService, find_matching_audio_stream
from ..services.display import DisplayService, DisplaySnapshot, OutputInfo, open_path_with_program
from ..services.feedback import FeedbackWatcher
from ..services.mpd import MpdService, MpdState
from ..services.mpris import MprisService, MprisState
from ..services.notifications import NotificationService, send_dbus_action_notification
from .elements import (
    DISMISS_ICON,
    TRASH_ICON,
    ColorDot,
    SliderColors,
    UIButton,
    UICard,
    UIDivider,
    UIDropdownList,
    UIMediaImage,
    UIPill,
    UISlider,
    UIText,
    clear_container,
)
from .module_base import ModePresentation, ModuleContext
from .modules import AudioOutputsSectionView, PlayControlsSectionView, PlayerSectionView
from .shell import EdgeWidgetModule

if TYPE_CHECKING:
    from ..services.screencopy import WindowPreviewService


def _format_elapsed(seconds: int) -> str:
    mins, secs = divmod(max(0, int(seconds)), 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _preview_stream_label(stream: AudioOutputStream) -> str:
    name_l = stream.name.strip().lower()
    if name_l == "music player daemon" or stream.icon_name.strip().lower() == "mpd":
        return "mpd"
    return (stream.name or stream.display_title).strip() or f"output {stream.stream_id}"


class AudioVisualPreviewView(Box):
    """Header/preview summarizing active audio outputs and hosting sliders when expanded."""

    def __init__(
        self,
        *,
        max_width: int = 340,
        system_controls: SystemControlsView | None = None,
    ):
        super().__init__(
            name="av-preview-root",
            orientation="v",
            spacing=6,
            h_align="fill",
            v_align="center",
        )
        self._sig: tuple | None = None
        self._expanded_controls_visible = False
        self.set_size_request(min(240, max_width), -1)

        self.count_pill = UIPill("0", variant="unknown", style_classes=["av-count-pill", "notif-count-pill"])
        self.summary_lbl = UIText(
            "no active audio outputs",
            role="title",
            ellipsize=True,
            max_chars=34,
            h_expand=True,
        )

        self.summary_row = Box(
            name="av-summary-row",
            orientation="h",
            spacing=8,
            h_align="fill",
            v_align="center",
            children=[self.count_pill, self.summary_lbl],
        )
        self.add(self.summary_row)
        self.summary_row.show_all()

        self.system_controls: SystemControlsView | None = system_controls
        if self.system_controls is not None:
            self.system_controls.set_no_show_all(True)
            self.system_controls.hide()
            self.add(self.system_controls)
        self.show()

    def set_expanded(self, expanded: bool) -> None:
        """Show the brightness & volume sliders in the header only while expanded."""
        want = bool(expanded)
        if want == self._expanded_controls_visible:
            return
        self._expanded_controls_visible = want
        if self.system_controls is None:
            return
        if want:
            self.system_controls.set_no_show_all(False)
            self.system_controls.show_all()
            self.system_controls.show()
            self.system_controls.set_no_show_all(True)
        else:
            self.system_controls.hide()

    def refresh(self, streams: Sequence[AudioOutputStream]) -> bool:
        active = tuple(s for s in streams if s.is_running)
        sig = (
            len(active),
            tuple((s.stream_id, s.name, s.description, s.icon_name) for s in active),
        )
        if sig == self._sig:
            return False
        self._sig = sig

        count = len(active)
        self.count_pill.set_text(str(count))
        if count == 0:
            self.count_pill.set_variant("unknown")
            self.summary_lbl.set_label("no active audio outputs")
            self.summary_lbl.set_tooltip_text(None)
            return True

        self.count_pill.set_variant("active")
        labels = [_preview_stream_label(s) for s in active]
        self.summary_lbl.set_label(", ".join(labels))
        self.summary_lbl.set_tooltip_text("\n".join(labels))
        return True


class SystemControlsView(Box):
    """Display brightness and system volume sliders displayed in the expanded header."""

    def __init__(
        self,
        *,
        has_backlight: bool,
        initial_brightness: int | None,
        on_set_brightness: Callable[[int], None],
        initial_volume: tuple[int, bool] | None,
        on_set_volume: Callable[[int], None],
        on_toggle_mute: Callable[[], None],
        initial_theme_mode: str = "light",
        on_toggle_theme: Callable[[], None] | None = None,
    ):
        super().__init__(
            name="av-system-controls",
            orientation="v",
            spacing=6,
            h_align="fill",
        )
        self._on_set_brightness = on_set_brightness
        self._on_set_volume = on_set_volume
        self._on_toggle_mute = on_toggle_mute
        self._on_toggle_theme = on_toggle_theme
        self._theme_mode = "dark" if str(initial_theme_mode).strip().lower() == "dark" else "light"

        self.brightness_row: Box | None = None
        self.brightness_slider: UISlider | None = None
        self.brightness_pct_lbl: UIText | None = None
        if has_backlight:
            pct = 100 if initial_brightness is None else max(0, min(100, int(initial_brightness)))
            is_dark = self._theme_mode == "dark"
            self.brightness_slider = UISlider(
                orientation="h",
                value=float(pct),
                min_value=0.0,
                max_value=100.0,
                step=5.0,
                colors=SliderColors(fill_color="#EA9D34"),
                icon="\uf186" if is_dark else "\uf185",
                icon_tooltip="switch to light mode" if is_dark else "switch to dark mode",
                icon_accessible_name="toggle dark and light mode",
                on_icon_click=self._handle_theme_toggle_click,
                on_change=lambda v: self._handle_brightness_slider(v),
                on_release=lambda v: self._handle_brightness_slider(v),
                scale_name="display-brightness-slider",
                accessible_name="display brightness",
            )
            self.brightness_pct_lbl = UIText(f"{pct}%", role="muted", tabular=True, xalign=1.0)
            self.brightness_pct_lbl.set_size_request(38, -1)
            self.brightness_row = Box(
                name="brightness-slider-row",
                orientation="h",
                spacing=6,
                v_align="center",
                children=[self.brightness_slider, self.brightness_pct_lbl],
            )
            self.add(self.brightness_row)

        vol_pct = 0 if initial_volume is None else max(0, min(100, int(initial_volume[0])))
        vol_muted = False if initial_volume is None else bool(initial_volume[1])
        self.volume_slider = UISlider(
            orientation="h",
            value=float(vol_pct),
            min_value=0.0,
            max_value=100.0,
            step=5.0,
            dimmed=vol_muted,
            icon="\uf026" if vol_muted else "\uf028",
            icon_tooltip="unmute system audio" if vol_muted else "mute system audio",
            on_icon_click=self._handle_mute_click,
            on_change=lambda v: self._handle_volume_slider(v),
            on_release=lambda v: self._handle_volume_slider(v),
            scale_name="system-volume-slider",
            accessible_name="system volume",
        )
        self.volume_pct_lbl = UIText(f"{vol_pct}%", role="muted", tabular=True, xalign=1.0)
        self.volume_pct_lbl.set_size_request(38, -1)
        self.volume_row = Box(
            name="system-volume-row",
            orientation="h",
            spacing=6,
            v_align="center",
            children=[self.volume_slider, self.volume_pct_lbl],
        )
        self.add(self.volume_row)
        self.show_all()

    def update_brightness_color(self, hex_color: str) -> None:
        """Update the brightness slider fill accent color."""
        if self.brightness_slider is not None:
            norm = hex_color if str(hex_color).startswith("#") else f"#{hex_color}"
            self.brightness_slider.set_colors(SliderColors(fill_color=norm))

    def update_theme_mode(self, mode: str) -> None:
        """Update the brightness icon to reflect active light (sun) or dark (moon) mode."""
        norm = "dark" if str(mode).strip().lower() == "dark" else "light"
        self._theme_mode = norm
        if self.brightness_slider is not None:
            is_dark = norm == "dark"
            self.brightness_slider.set_icon(
                "\uf186" if is_dark else "\uf185",
                tooltip="switch to light mode" if is_dark else "switch to dark mode",
            )

    def _handle_theme_toggle_click(self) -> None:
        if self._on_toggle_theme is not None:
            self._on_toggle_theme()

    def _handle_brightness_slider(self, value: float) -> None:
        pct = max(0, min(100, int(round(value))))
        if self.brightness_pct_lbl is not None:
            self.brightness_pct_lbl.set_label(f"{pct}%")
        self._on_set_brightness(pct)

    def _handle_volume_slider(self, value: float) -> None:
        pct = max(0, min(100, int(round(value))))
        self.volume_pct_lbl.set_label(f"{pct}%")
        self._on_set_volume(pct)

    def _handle_mute_click(self) -> None:
        self._on_toggle_mute()

    def update_brightness(self, percentage: int) -> None:
        clamped = max(0, min(100, int(percentage)))
        if self.brightness_slider is not None:
            self.brightness_slider.set_value(float(clamped))
        if self.brightness_pct_lbl is not None:
            self.brightness_pct_lbl.set_label(f"{clamped}%")

    def update_volume(self, percentage: int, muted: bool = False) -> None:
        clamped = max(0, min(100, int(percentage)))
        self.volume_slider.set_value(float(clamped))
        self.volume_slider.set_dimmed(bool(muted))
        self.volume_slider.set_icon(
            "\uf026" if muted else "\uf028",
            tooltip="unmute system audio" if muted else "mute system audio",
        )
        self.volume_pct_lbl.set_label(f"{clamped}%")


DISPLAY_PREVIEW_HEIGHT = 80
DISPLAY_PREVIEW_MIN_WIDTH = 50
DISPLAY_PREVIEW_MAX_WIDTH = 148


def _display_preview_size(out: OutputInfo) -> tuple[int, int]:
    """Compute compact thumbnail `(width, height)` preserving display aspect ratio."""
    w = int(out.width or 0)
    h = int(out.height or 0)
    if "90" in (out.transform or "") or "270" in (out.transform or ""):
        w, h = h, w
    aspect = (float(w) / float(h)) if (w > 0 and h > 0) else (16.0 / 10.0)
    target_w = max(
        DISPLAY_PREVIEW_MIN_WIDTH,
        min(DISPLAY_PREVIEW_MAX_WIDTH, int(round(DISPLAY_PREVIEW_HEIGHT * aspect))),
    )
    return (target_w, DISPLAY_PREVIEW_HEIGHT)


class _DisplayRecordingCard(UICard):
    """Per-display card inside Visual Display with live display render and recording controls."""

    def __init__(
        self,
        out: OutputInfo,
        *,
        on_record: Callable[[str], None],
        on_open: Callable[[], None] | None,
        on_delete: Callable[[], None] | None,
        on_dismiss: Callable[[], None] | None,
        initial_pixbuf: Any = None,
        max_width: int | None = None,
    ):
        self.output_name = out.name
        self._on_record = on_record
        self._on_open = on_open
        self._on_delete = on_delete
        self._on_dismiss = on_dismiss
        self._mode: str = "idle"
        self._thumb_size = _display_preview_size(out)

        self.preview_thumb = UIMediaImage(
            width=self._thumb_size[0],
            height=self._thumb_size[1],
            border_radius=8,
            fit="cover",
            draw_frame=True,
            placeholder_text="",
            style_classes=["win-preview-thumb", "display-preview-thumb"],
        )
        self._mockup_title_lbl: UIText | None = None
        self._mockup_res_lbl: UIText | None = None
        self.preview_mockup = self._build_display_mockup(out)
        if self.preview_thumb.overlay is not None:
            self.preview_thumb.overlay.add_overlay(self.preview_mockup)
            self.preview_thumb.overlay.set_overlay_pass_through(self.preview_mockup, True)
        self.update_preview(initial_pixbuf)

        self.rec_dot = ColorDot("#B4637A", diameter=8, name="recording-dot")
        self.rec_dot.set_no_show_all(True)
        self.rec_dot.hide()

        self.status_lbl = UIText(
            "idle",
            role="muted",
            ellipsize=True,
            max_chars=24,
            tabular=True,
            h_expand=True,
        )
        self.primary_btn = UIButton(
            label="record",
            variant="compact",
            accessible_name=f"record {out.name}",
            on_clicked=lambda *_: self._handle_primary_click(),
        )
        self.delete_btn = UIButton(
            label=TRASH_ICON,
            variant="compact",
            style_classes=["danger"],
            tooltip="delete recording",
            accessible_name="delete recording",
            on_clicked=lambda *_: self._on_delete() if self._on_delete else None,
        )
        self.delete_btn.set_no_show_all(True)
        self.delete_btn.hide()

        self.dismiss_btn = UIButton(
            label=DISMISS_ICON,
            variant="compact",
            style_classes=["danger"],
            tooltip="dismiss",
            accessible_name="dismiss finished recording",
            on_clicked=lambda *_: self._on_dismiss() if self._on_dismiss else None,
        )
        self.dismiss_btn.set_no_show_all(True)
        self.dismiss_btn.hide()

        self.rec_row = Box(
            name="recording-row",
            orientation="h",
            spacing=6,
            v_align="center",
            children=[
                self.rec_dot,
                self.status_lbl,
                self.primary_btn,
                self.delete_btn,
                self.dismiss_btn,
            ],
        )

        self.specs_row = Box(
            name="display-specs-row",
            orientation="h",
            spacing=4,
            h_align="start",
            v_align="center",
        )
        self._populate_spec_pills(out)

        pill = UIPill("ACTIVE", variant="online") if out.is_focused else None
        super().__init__(
            variant="media",
            orientation="h",
            title=out.name,
            subtitle=self._format_hardware_subtitle(out),
            leading=self.preview_thumb,
            pill=pill,
            body=[self.specs_row, self.rec_row],
            max_width=max_width,
            max_height=DISPLAY_PREVIEW_HEIGHT,
            scrollable_when_capped=False,
            spacing=8,
            style_classes=["audio-stream-card", "display-info-card"],
        )
        self.title_label.set_max_width_chars(24)
        self.subtitle_label.set_max_width_chars(26)
        self.subtitle_label.show()

    def _build_display_mockup(self, out: OutputInfo) -> Box:
        """Build compact display mockup shown until the first screencopy frame arrives."""
        frame = Box(
            name="display-preview-mockup",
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
            spacing=3,
            style_classes=["win-mockup-titlebar", "display-mockup-titlebar"],
            v_align="center",
        )
        self._mockup_title_lbl = UIText(
            out.name,
            ellipsize=True,
            h_expand=True,
            style_classes=["win-mockup-bar-title"],
        )
        titlebar.add(self._mockup_title_lbl)
        for variant in ("max", "min", "close"):
            dot = Box(style_classes=["win-mockup-dot", variant], v_align="center")
            dot.set_size_request(5, 5)
            titlebar.add(dot)
        frame.add(titlebar)

        res_text = f"{out.width}×{out.height}" if (out.width and out.height) else "display"
        self._mockup_res_lbl = UIText(
            res_text,
            ellipsize=True,
            h_align="center",
            style_classes=["win-mockup-meta"],
        )
        body = Box(
            orientation="v",
            spacing=1,
            style_classes=["win-mockup-body", "display-mockup-body"],
            h_expand=True,
            v_expand=True,
            h_align="fill",
            v_align="center",
            children=[self._mockup_res_lbl],
        )
        frame.add(body)
        frame.show_all()
        frame.set_no_show_all(True)
        return frame

    def update_preview(self, pixbuf: Any) -> None:
        """Apply live display pixbuf or show the compact mockup while awaiting capture."""
        if pixbuf is not None:
            self.preview_thumb.canvas.set_mockup_mode(False)
            self.preview_mockup.hide()
            self.preview_thumb.set_pixbuf(pixbuf, fit="cover")
        else:
            self.preview_thumb.canvas.set_mockup_mode(True, header_height=18)
            self.preview_thumb.set_pixbuf(None)
            self.preview_thumb.placeholder_label.hide()
            self.preview_mockup.show()

    @staticmethod
    def _format_hardware_subtitle(out: OutputInfo) -> str:
        hw = f"{out.make} {out.model}".strip()
        if hw:
            return hw
        return "primary display output" if out.is_focused else "wayland display output"

    def _populate_spec_pills(self, out: OutputInfo) -> None:
        clear_container(self.specs_row)
        chips: list[tuple[str, str]] = []
        if out.width and out.height:
            chips.append((f"{out.width}×{out.height}", "unknown"))
        if out.refresh_hz > 0:
            hz_str = f"{out.refresh_hz:.0f} Hz" if abs(out.refresh_hz - round(out.refresh_hz)) < 0.05 else f"{out.refresh_hz:.1f} Hz"
            chips.append((hz_str, "unknown"))
        if out.scale:
            chips.append((f"{out.scale:g}×", "unknown"))
        if out.vrr_enabled:
            chips.append(("VRR", "active"))
        if out.transform and out.transform != "Normal":
            chips.append((out.transform, "unknown"))
        if not chips:
            chips.append(("auto mode", "unknown"))
        for text, variant in chips:
            self.specs_row.add(UIPill(text, variant=variant))
        self.specs_row.show_all()

    def update_output(self, out: OutputInfo) -> None:
        new_size = _display_preview_size(out)
        if new_size != self._thumb_size:
            self._thumb_size = new_size
            self.preview_thumb.set_image_size(new_size[0], new_size[1])
        if self._mockup_title_lbl is not None:
            self._mockup_title_lbl.set_label(out.name)
        if self._mockup_res_lbl is not None:
            self._mockup_res_lbl.set_label(
                f"{out.width}×{out.height}" if (out.width and out.height) else "display"
            )
        self.title_label.set_label(out.name)
        self.subtitle_label.set_label(self._format_hardware_subtitle(out))
        self.subtitle_label.show()
        self._populate_spec_pills(out)
        clear_container(self.pill_slot)
        if out.is_focused:
            self.pill_slot.add(UIPill("ACTIVE", variant="online"))
            self.pill_slot.show_all()
        else:
            self.pill_slot.hide()

    def _handle_primary_click(self) -> None:
        if self._mode == "finished" and self._on_open is not None:
            self._on_open()
        else:
            self._on_record(self.output_name)

    def sync_recording_state(
        self,
        *,
        is_recording_here: bool,
        is_countdown_here: bool,
        is_finished_here: bool,
        any_busy: bool,
        recorder_available: bool,
        elapsed_s: int,
        countdown_s: int,
        recording_path: str | None,
        finished_path: str | None,
        error: str | None,
    ) -> None:
        if is_recording_here:
            self._mode = "recording"
            self.primary_btn.set_sensitive(True)
            self.primary_btn.set_label("stop")
            self.primary_btn.set_tooltip_text("stop display recording")
            self.primary_btn.set_state_classes(["danger"])
            self.status_lbl.set_label(f"recording • {_format_elapsed(elapsed_s)}")
            self.status_lbl.set_tooltip_text(recording_path or "")
            self.delete_btn.hide()
            self.dismiss_btn.hide()
            self.rec_dot.show()
        elif is_countdown_here:
            self._mode = "countdown"
            self.primary_btn.set_sensitive(True)
            self.primary_btn.set_label("cancel")
            self.primary_btn.set_tooltip_text("cancel recording countdown")
            self.primary_btn.set_state_classes(["danger"])
            self.status_lbl.set_label(f"starting in {countdown_s}s...")
            self.status_lbl.set_tooltip_text(None)
            self.delete_btn.hide()
            self.dismiss_btn.hide()
            self.rec_dot.hide()
        elif is_finished_here and finished_path is not None:
            self._mode = "finished"
            filename = Path(finished_path).name
            self.primary_btn.set_sensitive(True)
            self.primary_btn.set_label("open")
            self.primary_btn.set_tooltip_text(f"open {filename}")
            self.primary_btn.set_state_classes(["selected"])
            self.status_lbl.set_label(filename)
            self.status_lbl.set_tooltip_text(str(finished_path))
            self.delete_btn.show()
            self.dismiss_btn.show()
            self.rec_dot.hide()
        else:
            self._mode = "idle"
            self.primary_btn.set_sensitive(recorder_available and not any_busy)
            self.primary_btn.set_label("record")
            self.primary_btn.set_tooltip_text(f"record {self.output_name}")
            self.primary_btn.set_state_classes([])
            self.delete_btn.hide()
            self.dismiss_btn.hide()
            self.rec_dot.hide()
            if error:
                self.status_lbl.set_label(error)
                self.status_lbl.set_tooltip_text(error)
            elif not recorder_available:
                self.status_lbl.set_label("wl-screenrec unavailable")
                self.status_lbl.set_tooltip_text(None)
            else:
                self.status_lbl.set_label("ready to record")
                self.status_lbl.set_tooltip_text(None)


class VisualDisplaySectionView(UIDropdownList):
    """Collapsible Visual Display section: per-display cards with live render and recording controls."""

    def __init__(
        self,
        *,
        on_toggle_recording: Callable[[str | None], None],
        on_open_recording: Callable[[], None] | None = None,
        on_delete_recording: Callable[[], None] | None = None,
        on_dismiss_recording: Callable[[], None] | None = None,
        preview_service: WindowPreviewService | None = None,
        max_width: int | None = None,
        default_collapsed: bool = False,
        on_collapsed_changed: Callable[[], None] | None = None,
    ):
        self._on_toggle_recording = on_toggle_recording
        self._on_open_recording = on_open_recording
        self._on_delete_recording = on_delete_recording
        self._on_dismiss_recording = on_dismiss_recording
        self._preview_service = preview_service
        self._max_width = max_width
        self._blink_id: int | None = None
        self._blink_on: bool = True
        self._recording_active: bool = False
        self._outputs_sig: tuple[str, ...] | None = None
        self._rec_dot_color: str = "#B4637A"
        self.display_cards: dict[str, _DisplayRecordingCard] = {}

        if self._preview_service is not None:
            self._preview_service.subscribe_output(self._on_output_preview_updated)

        self.body_box = Box(name="visual-display-body", orientation="v", spacing=6)

        super().__init__(
            name="visual-display-section",
            title_text="VISUAL DISPLAY",
            collapse_label="visual display",
            body_widget=self.body_box,
            default_collapsed=default_collapsed,
            on_collapsed_changed=on_collapsed_changed,
        )
        if self._preview_service is not None:
            self.connect("destroy", lambda *_: self._unsubscribe_previews())
        self._reveal_section()

    def _unsubscribe_previews(self) -> None:
        if self._preview_service is not None:
            self._preview_service.unsubscribe_output(self._on_output_preview_updated)

    def _on_output_preview_updated(self, output_name: str) -> None:
        if self._preview_service is None:
            return
        if card := self.display_cards.get(output_name):
            card.update_preview(self._preview_service.get_output_preview(output_name))

    def active_output_names(self) -> tuple[str, ...]:
        return self._outputs_sig or ()

    def set_max_width(self, max_width: int) -> None:
        self._max_width = max_width
        for card in self.display_cards.values():
            card._max_width = max_width
            card.queue_resize()

    def first_record_button(self) -> UIButton | None:
        for card in self.display_cards.values():
            return card.primary_btn
        return None

    def _start_blink(self) -> None:
        if self._blink_id is not None:
            return
        self._blink_on = True
        for card in self.display_cards.values():
            card.rec_dot.set_opacity(1.0)
        self._blink_id = GLib.timeout_add(500, self._on_blink_tick)

    def _stop_blink(self) -> None:
        if self._blink_id is not None:
            try:
                GLib.source_remove(self._blink_id)
            except Exception:
                pass
            self._blink_id = None
        for card in self.display_cards.values():
            card.rec_dot.hide()

    def _on_blink_tick(self) -> bool:
        if not self._recording_active:
            self._blink_id = None
            for card in self.display_cards.values():
                card.rec_dot.hide()
            return False
        self._blink_on = not self._blink_on
        opacity = 1.0 if self._blink_on else 0.15
        for card in self.display_cards.values():
            if card.rec_dot.get_visible():
                card.rec_dot.set_opacity(opacity)
        return True

    def _resolve_target_output(
        self,
        outputs: Sequence[Any],
        explicit: str | None,
    ) -> str | None:
        names = [o.name for o in outputs]
        if not names:
            return None
        if explicit and explicit in names:
            return explicit
        focused = next((o.name for o in outputs if o.is_focused), None)
        return focused or names[0]

    def refresh_display(self, snap: DisplaySnapshot) -> None:
        names_sig = tuple(o.name for o in snap.outputs)
        if names_sig != self._outputs_sig:
            self._outputs_sig = names_sig
            self.display_cards.clear()
            clear_container(self.body_box)
            if not snap.outputs:
                self.body_box.add(UIText("no outputs detected", role="muted"))
            else:
                for out in snap.outputs:
                    initial_pb = (
                        self._preview_service.get_output_preview(out.name)
                        if self._preview_service is not None
                        else None
                    )
                    card = _DisplayRecordingCard(
                        out,
                        on_record=lambda name: self._on_toggle_recording(name),
                        on_open=self._on_open_recording,
                        on_delete=self._on_delete_recording,
                        on_dismiss=self._on_dismiss_recording,
                        initial_pixbuf=initial_pb,
                        max_width=self._max_width,
                    )
                    card.rec_dot.set_color(self._rec_dot_color)
                    self.display_cards[out.name] = card
                    self.body_box.add(card)
            self.body_box.show_all()
        else:
            for out in snap.outputs:
                if card := self.display_cards.get(out.name):
                    card.update_output(out)

        countdown_s = int(getattr(snap, "countdown_s", 0) or 0)
        finished_path = getattr(snap, "finished_recording_path", None)
        self._recording_active = bool(snap.recording)
        any_busy = bool(snap.recording or countdown_s > 0)

        active_target = (
            self._resolve_target_output(snap.outputs, getattr(snap, "recording_output", None))
            if any_busy
            else None
        )
        finished_target = (
            self._resolve_target_output(snap.outputs, getattr(snap, "finished_recording_output", None))
            if (not any_busy and finished_path)
            else None
        )

        for out in snap.outputs:
            card = self.display_cards.get(out.name)
            if card is None:
                continue
            card.sync_recording_state(
                is_recording_here=bool(snap.recording and active_target == out.name),
                is_countdown_here=bool(not snap.recording and countdown_s > 0 and active_target == out.name),
                is_finished_here=bool(not any_busy and finished_path and finished_target == out.name),
                any_busy=any_busy,
                recorder_available=snap.recorder_available,
                elapsed_s=snap.recording_elapsed_s,
                countdown_s=countdown_s,
                recording_path=snap.recording_path,
                finished_path=finished_path,
                error=snap.error,
            )

        if snap.recording:
            self._start_blink()
        else:
            self._stop_blink()
        self._reveal_section()

    def shutdown(self) -> None:
        self._stop_blink()
        self._unsubscribe_previews()


class AudioVisualModule(EdgeWidgetModule):
    """Standalone Audio/Visual widget module (right of center)."""

    module_id = "audio-visual"
    has_preview = True
    expandable = True

    def __init__(
        self,
        *,
        mpris_service: MprisService | None = None,
        mpd_service: MpdService | None = None,
        audio_outputs_service: AudioOutputsService | None = None,
        feedback: FeedbackWatcher | None = None,
        notif_service: NotificationService | None = None,
        preview_service: WindowPreviewService | None = None,
        on_toggle_theme: Callable[[], None] | None = None,
    ):
        self._ctx: ModuleContext | None = None
        self.mpris_service = mpris_service
        self.mpd_service = mpd_service
        self.audio_outputs_service = audio_outputs_service
        self.feedback = feedback
        self.notif_service = notif_service
        self._preview_service = preview_service
        self._on_toggle_theme = on_toggle_theme
        self._theme_mode = "light"
        self._is_expanded = False
        self.display_service: DisplayService | None = None

        self.preview_view: AudioVisualPreviewView | None = None
        self.system_controls_view: SystemControlsView | None = None
        self.player_view: PlayerSectionView | None = None
        self.mpd_view: PlayerSectionView | None = None
        self.play_controls_view: PlayControlsSectionView | None = None
        self.audio_divider: UIDivider | None = None
        self.audio_outputs_view: AudioOutputsSectionView | None = None
        self.visual_divider: UIDivider | None = None
        self.visual_display_view: VisualDisplaySectionView | None = None
        self.sections_box: Box | None = None

    def bind_services(
        self,
        *,
        mpris_service: MprisService | None = None,
        mpd_service: MpdService | None = None,
        audio_outputs_service: AudioOutputsService | None = None,
        feedback: FeedbackWatcher | None = None,
        notif_service: NotificationService | None = None,
    ) -> None:
        self.mpris_service = mpris_service
        self.mpd_service = mpd_service
        self.audio_outputs_service = audio_outputs_service
        self.feedback = feedback
        if notif_service is not None:
            self.notif_service = notif_service
        self.sync_sections()

    def set_theme_toggle_callback(self, callback: Callable[[], None] | None) -> None:
        """Bind a theme toggle callback invoked by the brightness icon button."""
        self._on_toggle_theme = callback
        if self.system_controls_view is not None:
            self.system_controls_view._on_toggle_theme = callback

    def _handle_theme_toggle(self) -> None:
        if self._on_toggle_theme is not None:
            self._on_toggle_theme()

    def _ensure_system_controls(self) -> SystemControlsView:
        if self.system_controls_view is None:
            has_bl = self.feedback.has_backlight if self.feedback is not None else False
            init_bl = self.feedback.get_brightness() if self.feedback is not None else None
            init_vol = self._get_system_volume()
            self.system_controls_view = SystemControlsView(
                has_backlight=has_bl,
                initial_brightness=init_bl,
                on_set_brightness=lambda pct: self.feedback.set_brightness(pct) if self.feedback else None,
                initial_volume=init_vol,
                on_set_volume=self._set_system_volume,
                on_toggle_mute=self._toggle_system_mute,
                initial_theme_mode=self._theme_mode,
                on_toggle_theme=self._handle_theme_toggle,
            )
        return self.system_controls_view

    def build_preview(self, ctx: ModuleContext) -> AudioVisualPreviewView:
        self._ctx = ctx
        controls = self._ensure_system_controls()
        self.preview_view = AudioVisualPreviewView(
            max_width=ctx.tab_config.max_preview_width,
            system_controls=controls,
        )
        self.preview_view.set_expanded(False)
        self.refresh_preview()
        return self.preview_view

    def build_expanded(self, ctx: ModuleContext) -> Box:
        self._ctx = ctx
        cfg = ctx.config
        inner_w = max(240, ctx.tab_config.max_expanded_width - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))

        self.player_view = PlayerSectionView(
            on_previous=lambda: self.mpris_service.previous() if self.mpris_service else None,
            on_play_pause=lambda: self.mpris_service.play_pause() if self.mpris_service else None,
            on_next=lambda: self.mpris_service.next() if self.mpris_service else None,
            on_seek=lambda frac: self.mpris_service.seek_to_fraction(frac) if self.mpris_service else None,
            on_toggle_mute=self._toggle_mpris_mute,
            on_set_volume=self._set_mpris_volume,
            on_art_click=self._focus_mpris_player_window,
            on_select_source=lambda bus_name: self.mpris_service.select_player(bus_name) if self.mpris_service else None,
            card_style_class="audio-stream-card",
            max_width=inner_w,
        )
        self.player_view.set_no_show_all(True)

        self.mpd_view = PlayerSectionView(
            on_previous=lambda: self.mpd_service.previous() if self.mpd_service else None,
            on_play_pause=lambda: self.mpd_service.play_pause() if self.mpd_service else None,
            on_next=lambda: self.mpd_service.next() if self.mpd_service else None,
            on_seek=lambda frac: self.mpd_service.seek_to_fraction(frac) if self.mpd_service else None,
            on_toggle_mute=self._toggle_mpd_mute,
            on_set_volume=self._set_mpd_volume,
            on_art_click=None,
            card_style_class="audio-stream-card",
            max_width=inner_w,
        )
        self.mpd_view.set_no_show_all(True)
        self.mpd_view.hide()

        self.play_controls_view = PlayControlsSectionView(
            player_view=self.player_view,
            mpd_view=self.mpd_view,
            default_collapsed=not cfg.audio_visual_sections.play_controls_default_open,
            on_collapsed_changed=self._on_section_collapsed_changed,
        )

        self.audio_divider = UIDivider(orientation="h", name="audio-divider", no_show_all=True)

        self.audio_outputs_view = AudioOutputsSectionView(
            on_toggle_mute=lambda sid: self.audio_outputs_service.toggle_mute(sid) if self.audio_outputs_service else None,
            on_set_volume=lambda sid, pct: self.audio_outputs_service.set_volume(sid, pct) if self.audio_outputs_service else None,
            on_focus_stream=self._focus_audio_stream_window,
            can_focus_stream=self._can_focus_audio_stream,
            on_collapsed_changed=self._on_section_collapsed_changed,
            default_collapsed=not cfg.audio_visual_sections.audio_outputs_default_open,
            max_width=inner_w,
        )

        self.visual_divider = UIDivider(orientation="h", name="visual-divider", no_show_all=True)

        self._ensure_system_controls()

        self.display_service = DisplayService(
            ctx.niri,
            recording_config=cfg.recording,
            on_change=self._on_display_changed,
            on_recording_finished=self._on_recording_finished,
        )
        self.visual_display_view = VisualDisplaySectionView(
            on_toggle_recording=lambda out_name: self.display_service.toggle_recording(out_name)
            if self.display_service
            else None,
            on_open_recording=lambda: self.display_service.open_finished_recording() if self.display_service else None,
            on_delete_recording=lambda: self.display_service.delete_finished_recording() if self.display_service else None,
            on_dismiss_recording=lambda: self.display_service.dismiss_finished_recording() if self.display_service else None,
            preview_service=self._preview_service,
            max_width=inner_w,
            default_collapsed=not cfg.audio_visual_sections.visual_display_default_open,
            on_collapsed_changed=self._on_section_collapsed_changed,
        )

        self.sections_box = Box(
            name="av-expanded-sections",
            orientation="v",
            spacing=6,
            children=[
                self.play_controls_view,
                self.audio_divider,
                self.audio_outputs_view,
                self.visual_divider,
                self.visual_display_view,
            ],
        )
        self.sections_box.set_size_request(inner_w, -1)
        self.sync_sections()
        return self.sections_box

    def _sync_live_previews(self) -> None:
        if self._preview_service is None:
            return
        if (
            self._is_expanded
            and self.visual_display_view is not None
            and self.visual_display_view.get_visible()
            and not self.visual_display_view.collapsed
        ):
            self._preview_service.set_live_outputs(self.visual_display_view.active_output_names())
        else:
            self._preview_service.set_live_outputs(())

    def describe_snapshot(self, snapshot: Any, prev_mode: str | None) -> ModePresentation:
        pres = super().describe_snapshot(snapshot, prev_mode)
        mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
        is_expanded = mode_val == "expanded"
        self._is_expanded = is_expanded
        if self.preview_view is not None:
            self.preview_view.set_expanded(is_expanded)
        self._sync_live_previews()
        return ModePresentation(
            stack_child=pres.stack_child,
            expanded=pres.expanded,
            style_classes=pres.style_classes,
            bottom_radius=pres.bottom_radius,
            border_width=pres.border_width,
            padding=pres.padding,
            top_click_above_child=(not is_expanded),
            keyboard_mode=pres.keyboard_mode,
            enable_1s_tick=is_expanded,
            clear_focus=pres.clear_focus,
        )

    def refresh_preview(self) -> None:
        if self.preview_view is None:
            return
        active_streams = self.audio_outputs_service.get_streams() if self.audio_outputs_service is not None else ()
        if self.preview_view.refresh(active_streams) and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def _on_display_changed(self, snap: DisplaySnapshot) -> None:
        if self.visual_display_view is not None:
            self.visual_display_view.refresh_display(snap)
            self._sync_live_previews()
            if self._ctx is not None:
                self._ctx.schedule_size_sync()

    def _on_recording_finished(self, out_path: Path) -> None:
        if self._ctx is None or not self._ctx.config.recording.notify_on_finish:
            return
        rec_cfg = self._ctx.config.recording
        parent_dir = out_path.parent

        def _open_parent() -> None:
            open_path_with_program(rec_cfg.open_directory_command, parent_dir)

        summary = "screen recording saved"
        body = f"{out_path.name}\n{parent_dir}"
        if self.notif_service is not None and self.notif_service.should_popup():
            self.notif_service.push_local_notification(
                app_name="screen recording",
                summary=summary,
                body=body,
                app_icon="video-x-generic",
                action_label="open folder",
                on_action=_open_parent,
            )
            return

        sent = send_dbus_action_notification(
            app_name="screen recording",
            summary=summary,
            body=body,
            action_id="open_folder",
            action_label="open folder",
            on_action=_open_parent,
        )
        if not sent and self.notif_service is not None:
            self.notif_service.push_local_notification(
                app_name="screen recording",
                summary=summary,
                body=body,
                app_icon="video-x-generic",
                action_label="open folder",
                on_action=_open_parent,
            )

    def _get_system_volume(self) -> tuple[int, bool] | None:
        if self.feedback is not None:
            return self.feedback.get_volume()
        backend = getattr(self.audio_outputs_service, "_audio", None) if self.audio_outputs_service else None
        if backend is not None and hasattr(backend, "get_speaker_state"):
            return backend.get_speaker_state()
        return None

    def _set_system_volume(self, pct: int) -> None:
        if self.feedback is not None and self.feedback.set_volume(pct):
            return
        backend = getattr(self.audio_outputs_service, "_audio", None) if self.audio_outputs_service else None
        if backend is not None and hasattr(backend, "set_speaker_volume"):
            backend.set_speaker_volume(pct)

    def _toggle_system_mute(self) -> None:
        if self.feedback is not None and self.feedback.toggle_mute():
            if (vol := self.feedback.get_volume()) is not None:
                self.on_volume_changed(vol[0], vol[1])
            return
        backend = getattr(self.audio_outputs_service, "_audio", None) if self.audio_outputs_service else None
        if backend is not None and hasattr(backend, "toggle_speaker_mute"):
            if backend.toggle_speaker_mute() and (vol := backend.get_speaker_state()) is not None:
                self.on_volume_changed(vol[0], vol[1])

    def on_brightness_changed(self, pct: int) -> None:
        if self.system_controls_view is not None:
            self.system_controls_view.update_brightness(pct)

    def on_volume_changed(self, pct: int, muted: bool = False) -> None:
        if self.system_controls_view is not None:
            self.system_controls_view.update_volume(pct, muted)

    def _audio_stream_for_mpris(
        self,
        state: MprisState,
        streams: tuple[AudioOutputStream, ...] | None = None,
    ) -> AudioOutputStream | None:
        if not state.has_player or self.audio_outputs_service is None:
            return None
        pool = self.audio_outputs_service.get_all_streams() if streams is None else streams
        return find_matching_audio_stream(
            pool,
            app_name=state.player_name,
            desktop_entry=state.desktop_entry,
            bus_name=state.bus_name,
            title=state.title,
        )

    def _audio_stream_for_mpd(
        self,
        state: MpdState,
        streams: tuple[AudioOutputStream, ...] | None = None,
    ) -> AudioOutputStream | None:
        if not state.active or self.audio_outputs_service is None:
            return None
        pool = self.audio_outputs_service.get_all_streams() if streams is None else streams
        return find_matching_audio_stream(
            pool,
            is_mpd=True,
            app_name="Music Player Daemon",
            title=state.title,
        )

    def _toggle_mpris_mute(self) -> None:
        if self.mpris_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpris(self.mpris_service.get_state())
        if stream is not None:
            self.audio_outputs_service.toggle_mute(stream.stream_id)

    def _set_mpris_volume(self, pct: float) -> None:
        if self.mpris_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpris(self.mpris_service.get_state())
        if stream is not None:
            self.audio_outputs_service.set_volume(stream.stream_id, pct)

    def _toggle_mpd_mute(self) -> None:
        if self.mpd_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpd(self.mpd_service.get_state())
        if stream is not None:
            self.audio_outputs_service.toggle_mute(stream.stream_id)

    def _set_mpd_volume(self, pct: float) -> None:
        if self.mpd_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpd(self.mpd_service.get_state())
        if stream is not None:
            self.audio_outputs_service.set_volume(stream.stream_id, pct)

    def _focus_mpris_player_window(self) -> None:
        if self.mpris_service is None or self._ctx is None:
            return
        st = self.mpris_service.get_state()
        if not st.has_player:
            return
        self._ctx.niri.focus_player_window(
            app_name=st.player_name,
            desktop_entry=st.desktop_entry,
            bus_name=st.bus_name,
            pid=st.pid,
            title=st.title,
        )

    def _can_focus_audio_stream(self, stream: AudioOutputStream) -> bool:
        if self._ctx is None:
            return False
        return self._ctx.niri.can_focus_player_window(
            app_name=stream.name,
            desktop_entry=stream.application_id,
            title=stream.description,
        )

    def _focus_audio_stream_window(self, stream: AudioOutputStream) -> None:
        if self._ctx is None:
            return
        self._ctx.niri.focus_player_window(
            app_name=stream.name,
            desktop_entry=stream.application_id,
            title=stream.description,
        )

    def set_theme_colors(
        self,
        *,
        brightness_hex: str | None = None,
        urgent_hex: str | None = None,
        mode: str | None = None,
    ) -> None:
        """Apply active theme accent colors and mode icon to dynamic controls and recording indicator."""
        if mode is not None:
            self._theme_mode = "dark" if str(mode).strip().lower() == "dark" else "light"
            if self.system_controls_view is not None:
                self.system_controls_view.update_theme_mode(self._theme_mode)
        if brightness_hex and self.system_controls_view is not None:
            self.system_controls_view.update_brightness_color(brightness_hex)
        if urgent_hex and self.visual_display_view is not None:
            norm = urgent_hex if str(urgent_hex).startswith("#") else f"#{urgent_hex}"
            self.visual_display_view._rec_dot_color = norm
            for card in self.visual_display_view.display_cards.values():
                card.rec_dot.set_color(norm)

    @staticmethod
    def _paused_output_stream_ids(
        mpris_state: MprisState,
        mpris_stream: AudioOutputStream | None,
        mpd_state: MpdState,
        mpd_stream: AudioOutputStream | None,
    ) -> frozenset[int]:
        paused_ids: set[int] = set()
        if mpris_state.has_player and mpris_state.playback_status != "Playing" and mpris_stream is not None:
            paused_ids.add(mpris_stream.stream_id)
        if mpd_state.active and mpd_state.playback_status != "Playing" and mpd_stream is not None:
            paused_ids.add(mpd_stream.stream_id)
        return frozenset(paused_ids)

    def _on_section_collapsed_changed(self) -> None:
        self._sync_live_previews()
        if self._ctx is not None:
            self._ctx.schedule_size_sync()

    def sync_sections(self) -> None:
        self.refresh_preview()
        if (
            self.player_view is None
            or self.mpd_view is None
            or self.audio_outputs_view is None
            or self.audio_divider is None
            or self.visual_divider is None
            or self.visual_display_view is None
        ):
            return

        mpris_state = self.mpris_service.get_state() if self.mpris_service is not None else MprisState()
        mpd_state = self.mpd_service.get_state() if self.mpd_service is not None else MpdState()
        all_streams = self.audio_outputs_service.get_all_streams() if self.audio_outputs_service is not None else ()
        active_streams = self.audio_outputs_service.get_streams() if self.audio_outputs_service is not None else ()

        mpris_stream = self._audio_stream_for_mpris(mpris_state, all_streams)
        mpd_stream = self._audio_stream_for_mpd(mpd_state, all_streams)
        paused_ids = self._paused_output_stream_ids(mpris_state, mpris_stream, mpd_state, mpd_stream)

        self.player_view.refresh(
            mpris_state,
            audio_stream=mpris_stream,
        )
        self.mpd_view.refresh(
            mpd_state,
            audio_stream=mpd_stream,
        )
        self.audio_outputs_view.refresh(active_streams, paused_stream_ids=paused_ids)

        show_mpd = mpd_state.active
        show_mpris = mpris_state.has_player or (not show_mpd and not active_streams)
        if self.play_controls_view is not None:
            self.play_controls_view.sync_visibility(show_mpris=show_mpris, show_mpd=show_mpd)

        has_pc = show_mpris or show_mpd
        has_audio = bool(active_streams)
        self.audio_divider.set_visible(has_pc and has_audio)
        self.visual_divider.set_visible(has_pc or has_audio)

        if self.display_service is not None:
            self.visual_display_view.refresh_display(self.display_service.snapshot())
            self._sync_live_previews()
        if self.system_controls_view is not None:
            if self.feedback is not None and (pct := self.feedback.get_brightness()) is not None:
                self.system_controls_view.update_brightness(pct)
            if (vol := self._get_system_volume()) is not None:
                self.system_controls_view.update_volume(vol[0], vol[1])

        if self._ctx is not None:
            self._ctx.schedule_size_sync()

    def on_before_preview(self) -> None:
        if self.audio_outputs_service is not None:
            self.audio_outputs_service.refresh_active()
        self.refresh_preview()

    def on_before_expand(self) -> None:
        if self.audio_outputs_service is not None:
            self.audio_outputs_service.refresh_active()
        if self.display_service is not None:
            self.display_service.refresh_outputs(emit=False)
        self.sync_sections()

    def on_focus_first(self) -> None:
        if (
            self.play_controls_view is not None
            and self.play_controls_view.get_visible()
            and not self.play_controls_view.collapsed
        ):
            if self.player_view is not None and self.player_view.get_visible() and self.player_view.play_btn.get_sensitive():
                self.player_view.play_btn.grab_focus()
                return
            if self.mpd_view is not None and self.mpd_view.get_visible() and self.mpd_view.play_btn.get_sensitive():
                self.mpd_view.play_btn.grab_focus()
                return
        if self.visual_display_view is not None and (btn := self.visual_display_view.first_record_button()) is not None:
            btn.grab_focus()

    def on_apply_constraints(self, safe_max_w: int, _safe_max_h: int) -> None:
        if self._ctx is None or self.audio_outputs_view is None:
            return
        cfg = self._ctx.config
        inner_w = max(240, safe_max_w - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))
        if self.sections_box is not None:
            self.sections_box.set_size_request(inner_w, -1)
        self.audio_outputs_view.set_max_width(inner_w)
        if self.visual_display_view is not None:
            self.visual_display_view.set_max_width(inner_w)
        if self.player_view is not None:
            self.player_view.card._max_width = inner_w
        if self.mpd_view is not None:
            self.mpd_view.card._max_width = inner_w

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if self.audio_outputs_view is None or self.audio_outputs_view.scroll is None:
            return
        has_audio_list = self.audio_outputs_view.get_visible() and not self.audio_outputs_view.collapsed
        if not has_audio_list:
            self.audio_outputs_view.scroll.set_bounds(min_height=0, max_height=0)
            return
        nat_pc = (
            self.play_controls_view.get_preferred_height()[1]
            if self.play_controls_view is not None and self.play_controls_view.get_visible()
            else 0
        )
        nat_vis = (
            self.visual_display_view.get_preferred_height()[1]
            if self.visual_display_view is not None and self.visual_display_view.get_visible()
            else 0
        )
        nat_hdr = self.audio_outputs_view.header_row.get_preferred_height()[1]
        avail = max(80, safe_available_h - (nat_pc + nat_vis + nat_hdr + 18))
        aud_w = self.audio_outputs_view.list_box.get_allocated_width()
        aud_mw = aud_w if aud_w >= 240 else self.audio_outputs_view.scroll.get_max_content_width()
        aud_nat_h = self.audio_outputs_view.list_box.get_preferred_height_for_width(aud_mw)[1]
        target_h = max(1, min(aud_nat_h, min(220, avail)))
        self.audio_outputs_view.scroll.set_bounds(min_height=target_h, max_height=target_h)

    def on_tick_1s(self) -> None:
        if self.audio_outputs_service is not None:
            self.audio_outputs_service.refresh_active()
            all_streams = self.audio_outputs_service.get_all_streams()
            active_streams = self.audio_outputs_service.get_streams()
            if self.preview_view is not None and self.preview_view.refresh(active_streams) and self._ctx is not None:
                self._ctx.schedule_size_sync()
            mpris_st = self.mpris_service.refresh_position() if self.mpris_service is not None else MprisState()
            mpd_st = self.mpd_service.refresh_position() if self.mpd_service is not None else MpdState()
            mpris_stream = self._audio_stream_for_mpris(mpris_st, all_streams)
            mpd_stream = self._audio_stream_for_mpd(mpd_st, all_streams)
            if self.player_view is not None and self.player_view.get_visible() and self.mpris_service is not None:
                self.player_view.refresh(mpris_st, audio_stream=mpris_stream)
            if self.mpd_view is not None and self.mpd_view.get_visible() and self.mpd_service is not None:
                self.mpd_view.refresh(mpd_st, audio_stream=mpd_stream)
            if self.audio_outputs_view is not None:
                paused_ids = self._paused_output_stream_ids(mpris_st, mpris_stream, mpd_st, mpd_stream)
                self.audio_outputs_view.refresh(active_streams, paused_stream_ids=paused_ids)

    def on_collapse_to_bump(self) -> None:
        self._is_expanded = False
        self._sync_live_previews()

    def shutdown(self) -> None:
        self._is_expanded = False
        self._sync_live_previews()
        if self.visual_display_view is not None:
            self.visual_display_view.shutdown()
        if self.display_service is not None:
            self.display_service.shutdown()
