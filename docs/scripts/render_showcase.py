#!/usr/bin/env python3
"""Render 1-1 GTK3/Cairo showcase PNGs of real Fabric Island widgets with sanitized sample data."""

from __future__ import annotations

import math
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import IslandConfig, RemoteHostConfig
from src.services.audio import AudioOutputStream
from src.services.battery import BatteryInfo
from src.services.calendar import CalendarConfig, CalendarEvent, CalendarSnapshot, week_monday_for
from src.services.display import DisplaySnapshot, OutputInfo as DisplayOutputInfo
from src.services.mpd import MpdState
from src.services.mpris import MprisSourceSummary, MprisState
from src.services.niri import (
    ColumnsSnapshot,
    NiriIntegration,
    NiriState,
    OutputInfo,
    WindowInfo,
    WorkspaceInfo,
)
from src.services.notifications import NotificationRecord
from src.services.services import (
    BluetoothStatus,
    NetworkStatus,
    RemoteHostStatus,
    ServicesSnapshot,
    WireGuardPeerInfo,
    WireGuardStatus,
)
from src.state import TabCoordinator
from src.ui.audio_visual_tab import AudioVisualModule
from src.ui.calendar_tab import CalendarModule
from src.ui.columns_tab import ColumnsModule
from src.ui.island import DynamicIslandWindow
from src.ui.notifications_tab import NotificationsModule
from src.ui.services_tab import ServicesModule
from src.ui.shell import GLibTimerScheduler, IslandModuleWindow
from src.ui.workspaces_tab import WorkspacesModule

LIGHT_PALETTE = {
    "bg00": "FAF4ED",
    "bg01": "FFFAF3",
    "bg02": "F2E9E1",
    "fg00": "575279",
    "fg01": "9893A5",
    "fg02": "393552",
    "grey00": "DFDAD9",
    "grey01": "F4EDE8",
    "grey02": "CECACD",
    "base01": "A01A40",
    "base02": "4C9344",
    "base03": "EFAE23",
    "base04": "408FF4",
    "base05": "6352BF",
}

DARK_PALETTE = {
    "bg00": "393552",
    "bg01": "443F5E",
    "bg02": "575279",
    "fg00": "FAF4ED",
    "fg01": "DFDAD9",
    "fg02": "FFFAF3",
    "grey00": "6C668E",
    "grey01": "4B4666",
    "grey02": "9893A5",
    "base01": "D83F5D",
    "base02": "89BA40",
    "base03": "F9CD3D",
    "base04": "7DD1F7",
    "base05": "BB8ECF",
}

DEFAULT_PALETTE = LIGHT_PALETTE
_ACTIVE_PROVIDER: Gtk.CssProvider | None = None
_ACTIVE_PALETTE: dict[str, str] = LIGHT_PALETTE


def _hex_rgb(h: str) -> str:
    h = h.strip().lstrip("#")
    return f"{int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}"


def _hex_rgba_tuple(h: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = h.strip().lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
        alpha,
    )


def _load_application_css(cfg: IslandConfig, palette: dict[str, str] | None = None) -> None:
    global _ACTIVE_PROVIDER, _ACTIVE_PALETTE
    p = palette or DEFAULT_PALETTE
    _ACTIVE_PALETTE = p
    css_in = (ROOT / "src" / "style.css.in").read_text(encoding="utf-8")
    replacements = {
        "@bg00@": p["bg00"],
        "@bg01@": p["bg01"],
        "@bg02@": p["bg02"],
        "@bg00_rgb@": _hex_rgb(p["bg00"]),
        "@bg02_rgb@": _hex_rgb(p["bg02"]),
        "@fg00@": p["fg00"],
        "@fg01@": p["fg01"],
        "@fg02@": p["fg02"],
        "@grey00@": p["grey00"],
        "@grey01@": p["grey01"],
        "@grey02@": p["grey02"],
        "@grey02_rgb@": _hex_rgb(p["grey02"]),
        "@base01@": p["base01"],
        "@base02@": p["base02"],
        "@base03@": p["base03"],
        "@base04@": p["base04"],
        "@base04_rgb@": _hex_rgb(p["base04"]),
        "@base05@": p["base05"],
        "@base05_rgb@": _hex_rgb(p["base05"]),
        "@shell_opacity@": str(cfg.opacity),
        "@compact_content_height@": str(cfg.compact_content_height),
        "@expanded_header_padding_y@": str(cfg.expanded_header_padding_y),
        "@expanded_padding@": str(cfg.expanded_padding),
        "@button_padding_y@": str(cfg.button_padding_y),
        "@button_padding_x@": str(cfg.button_padding_x),
        "@card_padding@": str(cfg.card_padding),
        "@transition_ms@": "0",
        "@border_width@": str(cfg.border_width),
        "@card_radius@": "10",
        "@btn_radius@": "8",
    }
    rendered = css_in
    for k, v in replacements.items():
        rendered = rendered.replace(k, v)

    bg_rgb = _hex_rgb(p["bg00"])
    bw = cfg.border_width
    eh_y = cfg.expanded_header_padding_y
    ep = cfg.expanded_padding
    bp_y = cfg.button_padding_y
    bp_x = cfg.button_padding_x
    override_css = (
        f"#compact-pill {{ min-height: {cfg.compact_content_height}px; }}\n"
        f"#island-shell, .edge-tab-shell, .island-shell {{ background-color: rgba({bg_rgb}, {cfg.opacity}); border-width: 0; padding: 0; }}\n"
        f".widget-expanded-panel.edge-top {{ margin-top: {eh_y}px; padding-top: {ep}px; border-top-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-bottom {{ margin-bottom: {eh_y}px; padding-bottom: {ep}px; border-bottom-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-left {{ margin-left: {ep}px; padding-left: {ep}px; border-left-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-right {{ margin-right: {ep}px; padding-right: {ep}px; border-right-width: {bw}px; }}\n"
        f".ws-flyout-bar {{ margin-left: {ep}px; }}\n"
        f".action-btn {{ padding: {bp_y}px {bp_x}px; }}\n"
        f".action-btn, #music-art-box, .audio-art-box, "
        f".audio-stream-card, .notif-card, .cal-event-card, "
        f".col-group.multi, .win-btn, .win-hover-preview, .win-preview-thumb, .ws-btn, "
        f".svc-btn, .svc-card, .cal-day-btn, .ui-card {{ border-width: {bw}px; }}\n"
        f".card-variant-media {{ border-width: 0px; }}\n"
        f".card-variant-media.audio-stream-card {{ border-width: {bw}px; }}\n"
        f".action-btn.compact-ctrl {{ padding: 1px 6px; min-height: 14px; }}\n"
        f".notif-card, .cal-event-card {{ padding: 5px {cfg.card_padding}px; }}\n"
        f".win-hover-preview, .svc-card, .ui-card {{ padding: {cfg.card_padding}px; }}\n"
        f".card-variant-media {{ padding: 0px; }}\n"
        f".audio-stream-card {{ padding: 6px {cfg.card_padding}px; }}\n"
        f"#mpd-divider, #audio-divider, #section-divider, #visual-divider {{ min-height: {bw}px; }}\n"
        f"#calendar-pane-divider {{ min-width: {bw}px; }}\n"
    )
    screen = Gdk.Screen.get_default()
    if _ACTIVE_PROVIDER is not None and screen is not None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _ACTIVE_PROVIDER)
    provider = Gtk.CssProvider()
    provider.load_from_data((rendered + "\n" + override_css).encode("utf-8"))
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
    _ACTIVE_PROVIDER = provider


def _flush_gtk() -> None:
    for _ in range(12):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def _render_window_to_surface(win: IslandModuleWindow, *, scale: int = 2) -> cairo.ImageSurface:
    _flush_gtk()
    win._cancel_anim_ticks()
    win._style_end_us = 0
    win._size_end_us = 0
    win._hard_cap_us = 0
    win._step_animation()
    _flush_gtk()

    off = Gtk.OffscreenWindow()
    off.set_decorated(False)
    off.set_app_paintable(True)
    vis = off.get_screen().get_rgba_visual()
    if vis is not None:
        off.set_visual(vis)

    eb = win.event_box
    win.remove(eb)
    off.add(eb)
    off.show_all()
    _flush_gtk()

    # Keep hidden widgets actually hidden if no_show_all was set on children
    alloc = off.get_allocation()
    w = max(1, alloc.width)
    h = max(1, alloc.height)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
    surf.set_device_scale(float(scale), float(scale))
    cr = cairo.Context(surf)
    off.draw(cr)

    off.remove(eb)
    win.add(eb)
    off.destroy()
    return surf


def _surf_size(surf: cairo.ImageSurface) -> tuple[int, int]:
    sx, sy = surf.get_device_scale()
    return (
        max(1, int(math.ceil(surf.get_width() / max(1.0, sx)))),
        max(1, int(math.ceil(surf.get_height() / max(1.0, sy)))),
    )


def _draw_backdrop_and_compose(
    out_path: Path,
    items: list[tuple[str, cairo.ImageSurface, int, int]],
    *,
    width: int | None = None,
    height: int | None = None,
    pad: int = 8,
    scale: int = 2,
) -> None:
    if width is None or height is None:
        max_r = 0
        max_b = 0
        for _lbl, s, ix, iy in items:
            sw, sh = _surf_size(s)
            max_r = max(max_r, ix + sw)
            max_b = max(max_b, iy + sh)
        if width is None:
            width = max(120, max_r + pad)
        if height is None:
            height = max(80, max_b + pad)

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * scale, height * scale)
    surf.set_device_scale(float(scale), float(scale))
    cr = cairo.Context(surf)

    # Transparent canvas so widgets sit directly in the theme container without nested boxes
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)

    for label, item_surf, x, y in items:
        if label:
            cr.save()
            cr.select_font_face("monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(10.0)
            ext = cr.text_extents(label)
            px = 7.0
            py = 3.0
            pw = ext.width + 2.0 * px
            ph = ext.height + 2.0 * py
            bx = float(x)
            by = float(y) - ph - 6.0
            pr = 5.0
            cr.new_path()
            cr.arc(bx + pr, by + pr, pr, math.pi, 1.5 * math.pi)
            cr.arc(bx + pw - pr, by + pr, pr, 1.5 * math.pi, 2.0 * math.pi)
            cr.arc(bx + pw - pr, by + ph - pr, pr, 0.0, 0.5 * math.pi)
            cr.arc(bx + pr, by + ph - pr, pr, 0.5 * math.pi, math.pi)
            cr.close_path()
            cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["bg01"], 0.96))
            cr.fill_preserve()
            cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["grey02"], 1.0))
            cr.set_line_width(1.5)
            cr.stroke()
            cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["fg00"], 1.0))
            cr.move_to(bx + px - ext.x_bearing, by + py - ext.y_bearing)
            cr.show_text(label)
            cr.restore()
        cr.save()
        cr.set_source_surface(item_surf, float(x), float(y))
        cr.paint()
        cr.restore()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    surf.write_to_png(str(out_path))


def _make_config(cal_dir: Path, palette: dict[str, str] | None = None) -> IslandConfig:
    pal = palette or LIGHT_PALETTE
    base = IslandConfig(
        palette=pal,
        reduced_motion=True,
        transition_ms=0,
        floating=True,
        floating_gap=8,
        remote_hosts=(
            RemoteHostConfig(name="server", address="10.0.0.10"),
            RemoteHostConfig(name="nas", address="10.0.0.20"),
        ),
        calendar=CalendarConfig(
            directory=str(cal_dir),
            category_colors={"work": "base04", "personal": "base02"},
            palette=pal,
        ),
    )
    return base


def _sample_niri_state() -> NiriState:
    w101 = WindowInfo(id=101, title="fabric — nvim", app_id="foot", pid=None, workspace_id=1, is_focused=True, is_floating=False, is_urgent=False, col=1, row=1)
    w102 = WindowInfo(id=102, title="Documentation", app_id="librewolf", pid=None, workspace_id=1, is_focused=False, is_floating=False, is_urgent=False, col=2, row=1)
    w103 = WindowInfo(id=103, title="btop", app_id="foot", pid=None, workspace_id=1, is_focused=False, is_floating=False, is_urgent=False, col=2, row=2)
    w104 = WindowInfo(id=104, title="Notes", app_id="zathura", pid=None, workspace_id=2, is_focused=False, is_floating=False, is_urgent=False, col=1, row=1)
    wins = {101: w101, 102: w102, 103: w103, 104: w104}
    workspaces = {
        1: WorkspaceInfo(id=1, idx=1, name="code", output="eDP-1", is_focused=True, is_active=True, is_urgent=False, active_window_id=101, windows=(w101, w102, w103)),
        2: WorkspaceInfo(id=2, idx=2, name="docs", output="eDP-1", is_focused=False, is_active=False, is_urgent=False, active_window_id=104, windows=(w104,)),
        3: WorkspaceInfo(id=3, idx=3, name="media", output="eDP-1", is_focused=False, is_active=False, is_urgent=False, active_window_id=None, windows=()),
    }
    outputs = {
        "eDP-1": OutputInfo(name="eDP-1", x=0, y=0, width=1440, height=960, scale=2.0),
        "DP-1": OutputInfo(name="DP-1", x=1440, y=0, width=2560, height=1440, scale=1.5),
    }
    return NiriState(outputs=outputs, workspaces=workspaces, windows=wins, focused_output="eDP-1")


def _sample_notifications() -> list[NotificationRecord]:
    now = time.time()
    return [
        NotificationRecord(
            local_id=1,
            external_id=1,
            app_name="notify-send",
            summary="Build complete",
            body="All 75 tests passed in 4.2s.",
            urgency="normal",
            timestamp=now - 20,
            desktop_entry="foot",
        ),
        NotificationRecord(
            local_id=2,
            external_id=2,
            app_name="battery",
            summary="Low battery warning",
            body="Charge level reached 15%.",
            urgency="critical",
            timestamp=now - 180,
        ),
        NotificationRecord(
            local_id=3,
            external_id=3,
            app_name="mpd",
            summary="Now playing",
            body="Solar Echoes — Midnight Drive",
            urgency="low",
            timestamp=now - 600,
        ),
    ]


def _render_center_states(cfg: IslandConfig, out_dir: Path) -> None:
    niri = NiriIntegration(start_stream=False)
    scheduler = GLibTimerScheduler()
    coord = TabCoordinator()
    win = DynamicIslandWindow(cfg, niri=niri, scheduler=scheduler, coordinator=coord)
    try:
        sample_bat = BatteryInfo(present=True, percentage=86, state="Charging", severity="charging")
        if win.center_module.battery_service is not None:
            win.center_module.battery_service.get_battery = lambda: sample_bat  # type: ignore[method-assign]

        # 1. Compact pill
        win.state.show_compact()
        if win.compact_pill is not None:
            win.compact_pill.update_battery(sample_bat)
        surf_compact = _render_window_to_surface(win)

        # 2. Volume bar
        win.state.trigger_event("volume", {"percentage": 64, "muted": False})
        surf_vol = _render_window_to_surface(win)

        # 3. Brightness bar
        win.state.trigger_event("brightness", {"percentage": 78, "muted": False})
        surf_bri = _render_window_to_surface(win)

        # 4. Music popup
        mpd_st = MpdState(
            active=True,
            playback_status="Playing",
            title="Midnight Drive",
            artist="Solar Echoes",
            length_us=242_000_000,
            position_us=96_000_000,
        )
        stream = AudioOutputStream(
            stream_id=12,
            name="Music Player Daemon",
            description="Midnight Drive",
            application_id="mpd",
            icon_name="mpd",
            volume=72,
            muted=False,
            is_running=True,
        )
        win.state.close_popups()
        assert win.music_popup_view is not None
        win.music_popup_view.refresh(mpd_st, source_name="MPD", audio_stream=stream)
        win.state.trigger_event("music", {"source": "mpd", "state": mpd_st})
        win.music_popup_view.refresh(mpd_st, source_name="MPD", audio_stream=stream)
        surf_music = _render_window_to_surface(win)

        # 5. Notification popup
        recs = _sample_notifications()[:2]
        win.state.close_popups()
        for r in reversed(recs):
            win.state.trigger_event("notification", {"record": r})
        surf_notif = _render_window_to_surface(win)

        pad = 10
        gap_x = 22
        gap_y = 26
        y0 = 32
        # Left column: Compact, Volume + Brightness side-by-side, Music
        w_cmp, h_cmp = _surf_size(surf_compact)
        w_vol, h_vol = _surf_size(surf_vol)
        w_bri, h_bri = _surf_size(surf_bri)
        w_mus, h_mus = _surf_size(surf_music)

        y_osd = y0 + h_cmp + gap_y
        x_bri = pad + w_vol + 16
        y_mus = y_osd + max(h_vol, h_bri) + gap_y
        left_w = max(w_cmp, w_vol + 16 + w_bri, w_mus)
        x_right = pad + left_w + gap_x

        _draw_backdrop_and_compose(
            out_dir / "center-states.png",
            [
                ("CENTER • COMPACT", surf_compact, pad, y0),
                ("CENTER • VOLUME OSD", surf_vol, pad, y_osd),
                ("CENTER • BRIGHTNESS OSD", surf_bri, x_bri, y_osd),
                ("CENTER • MUSIC POPUP", surf_music, pad, y_mus),
                ("CENTER • NOTIFICATION POPUP", surf_notif, x_right, y0),
            ],
            pad=pad,
        )
    finally:
        win.shutdown()


def _render_notifications(cfg: IslandConfig, out_dir: Path) -> None:
    niri = NiriIntegration(start_stream=False)
    scheduler = GLibTimerScheduler()
    coord = TabCoordinator()
    recs = _sample_notifications()

    mod_prev = NotificationsModule()
    win_prev = IslandModuleWindow(module=mod_prev, config=cfg, tab_config=cfg.notifications, niri=niri, scheduler=scheduler, coordinator=coord)
    mod_exp = NotificationsModule()
    win_exp = IslandModuleWindow(module=mod_exp, config=cfg, tab_config=cfg.notifications, niri=niri, scheduler=scheduler, coordinator=coord)
    try:
        for mod in (mod_prev, mod_exp):
            assert mod.notif_service is not None
            mod.notif_service.history = list(recs)
            mod.refresh_from_service()
        win_prev.show_preview_from_action()
        surf_prev = _render_window_to_surface(win_prev)

        win_exp.open_expanded_from_action()
        mod_exp.refresh_from_service()
        surf_exp = _render_window_to_surface(win_exp)

        pad = 10
        w_prev, _h_prev = _surf_size(surf_prev)
        _draw_backdrop_and_compose(
            out_dir / "notifications.png",
            [
                ("NOTIFICATIONS • PREVIEW", surf_prev, pad, 32),
                ("NOTIFICATIONS • EXPANDED", surf_exp, pad + w_prev + 22, 32),
            ],
            pad=pad,
        )
    finally:
        win_prev.shutdown()
        win_exp.shutdown()


def _render_audio_visual(cfg: IslandConfig, out_dir: Path) -> None:
    niri = NiriIntegration(start_stream=False)
    niri._state = _sample_niri_state()
    scheduler = GLibTimerScheduler()
    coord = TabCoordinator()

    streams = (
        AudioOutputStream(stream_id=10, name="Firefox", description="Tutorial Stream", application_id="firefox", icon_name="firefox", volume=78, muted=False, is_running=True),
        AudioOutputStream(stream_id=12, name="Music Player Daemon", description="Midnight Drive", application_id="mpd", icon_name="mpd", volume=65, muted=False, is_running=True),
    )
    mpris_st = MprisState(
        has_player=True,
        player_name="Firefox",
        bus_name="org.mpris.MediaPlayer2.firefox",
        desktop_entry="firefox",
        playback_status="Playing",
        title="Tutorial Stream",
        artist="Audio Demo",
        length_us=310_000_000,
        position_us=112_000_000,
        can_go_previous=True,
        can_go_next=True,
        can_play=True,
        can_pause=True,
        sources=(
            MprisSourceSummary(
                bus_name="org.mpris.MediaPlayer2.firefox",
                player_name="Firefox",
                playback_status="Playing",
                title="Tutorial Stream",
                artist="Audio Demo",
                selected=True,
            ),
        ),
    )

    disp_outputs = (
        DisplayOutputInfo(name="eDP-1", make="BOE", model="Panel", width=2880, height=1920, refresh_hz=120.0, scale=2.0, is_focused=True),
        DisplayOutputInfo(name="DP-1", make="Dell", model="U2723QE", width=3840, height=2160, refresh_hz=60.0, scale=1.5, is_focused=False),
    )

    def _make_stub_services():
        class _StubMpris:
            def get_state(self) -> MprisState:
                return mpris_st

            def refresh_position(self) -> MprisState:
                return mpris_st

            def previous(self) -> None:
                pass

            def play_pause(self) -> None:
                pass

            def next(self) -> None:
                pass

            def seek_to_fraction(self, _frac: float) -> None:
                pass

            def select_player(self, _bus_name: str) -> None:
                pass

        class _StubAudioOutputs:
            def get_all_streams(self):
                return streams

            def get_streams(self):
                return streams

            def refresh_active(self) -> None:
                pass

            def toggle_mute(self, _sid: int) -> None:
                pass

            def set_volume(self, _sid: int, _pct: int) -> None:
                pass

        class _StubFeedback:
            has_backlight = True

            def get_brightness(self) -> int:
                return 78

            def set_brightness(self, _pct: int) -> None:
                pass

            def get_volume(self) -> tuple[int, bool]:
                return (64, False)

            def set_volume(self, _pct: int) -> None:
                pass

            def toggle_mute(self) -> None:
                pass

        return _StubMpris(), _StubAudioOutputs(), _StubFeedback()

    def _populate_av(mod: AudioVisualModule) -> None:
        mpris_stub, audio_stub, fb_stub = _make_stub_services()
        if mod.display_service is not None:
            mod.display_service.refresh_outputs = lambda emit=False: None  # type: ignore[method-assign]
            mod.display_service._outputs = disp_outputs
            mod.display_service.snapshot = lambda: DisplaySnapshot(  # type: ignore[method-assign]
                outputs=disp_outputs,
                recording=False,
                recording_path=None,
                recording_elapsed_s=0,
                recorder_available=True,
            )
        mod.bind_services(
            mpris_service=mpris_stub,  # type: ignore[arg-type]
            audio_outputs_service=audio_stub,  # type: ignore[arg-type]
            feedback=fb_stub,  # type: ignore[arg-type]
        )
        if mod.system_controls_view is not None:
            mod.system_controls_view.update_brightness(78)
            mod.system_controls_view.update_volume(64, False)
        mod.sync_sections()

    m0, a0, f0 = _make_stub_services()
    mod_prev = AudioVisualModule(mpris_service=m0, audio_outputs_service=a0, feedback=f0)  # type: ignore[arg-type]
    win_prev = IslandModuleWindow(module=mod_prev, config=cfg, tab_config=cfg.audio_visual, niri=niri, scheduler=scheduler, coordinator=coord)
    m1, a1, f1 = _make_stub_services()
    mod_exp = AudioVisualModule(mpris_service=m1, audio_outputs_service=a1, feedback=f1)  # type: ignore[arg-type]
    win_exp = IslandModuleWindow(module=mod_exp, config=cfg, tab_config=cfg.audio_visual, niri=niri, scheduler=scheduler, coordinator=coord)
    try:
        _populate_av(mod_prev)
        win_prev.show_preview_from_action()
        surf_prev = _render_window_to_surface(win_prev)

        _populate_av(mod_exp)
        win_exp.open_expanded_from_action()
        _populate_av(mod_exp)
        surf_exp = _render_window_to_surface(win_exp)

        pad = 10
        w_prev, _h_prev = _surf_size(surf_prev)
        _draw_backdrop_and_compose(
            out_dir / "audio-visual.png",
            [
                ("AUDIO/VISUAL • PREVIEW", surf_prev, pad, 32),
                ("AUDIO/VISUAL • EXPANDED", surf_exp, pad + w_prev + 22, 32),
            ],
            pad=pad,
        )
    finally:
        win_prev.shutdown()
        win_exp.shutdown()


def _render_columns_workspaces(cfg: IslandConfig, out_dir: Path) -> None:
    niri = NiriIntegration(start_stream=False)
    niri._state = _sample_niri_state()
    scheduler = GLibTimerScheduler()
    coord = TabCoordinator()

    col_mod = ColumnsModule()
    col_win = IslandModuleWindow(module=col_mod, config=cfg, tab_config=cfg.columns, niri=niri, scheduler=scheduler, coordinator=coord)
    ws_mod = WorkspacesModule()
    ws_win = IslandModuleWindow(module=ws_mod, config=cfg, tab_config=cfg.workspaces, niri=niri, scheduler=scheduler, coordinator=coord)
    try:
        col_mod.refresh(niri._state)
        col_win.show_preview_from_action()
        if col_mod.view is not None:
            col_mod.view.bar._on_win_enter(101)
        surf_col = _render_window_to_surface(col_win)

        ws_mod.refresh(niri._state)
        ws_win.open_expanded_from_action()
        ws_mod.refresh(niri._state)
        if ws_mod.view is not None:
            ws_mod.view._show_workspace_flyout(1)
        surf_ws = _render_window_to_surface(ws_win)

        pad = 10
        w_col, _h_col = _surf_size(surf_col)
        _draw_backdrop_and_compose(
            out_dir / "columns-workspaces.png",
            [
                ("COLUMNS • HOVER PREVIEW", surf_col, pad, 32),
                ("WORKSPACES • FLYOUT", surf_ws, pad + w_col + 22, 32),
            ],
            pad=pad,
        )
    finally:
        col_win.shutdown()
        ws_win.shutdown()


def _render_services_calendar(cfg: IslandConfig, out_dir: Path, cal_dir: Path) -> None:
    niri = NiriIntegration(start_stream=False)
    scheduler = GLibTimerScheduler()
    coord = TabCoordinator()

    svc_snap = ServicesSnapshot(
        network=NetworkStatus(
            available=True,
            wireless_enabled=True,
            connected=True,
            has_internet=True,
            connectivity="full",
            connection_type="wifi",
            connection_name="studio-net",
            ssid="studio-net",
            signal_strength=82,
            ipv4="192.168.1.42",
        ),
        bluetooth=BluetoothStatus(
            available=True,
            adapter_name="hci0",
            powered=True,
            connected_devices=("Headphones",),
        ),
        wireguard=WireGuardStatus(
            available=True,
            interface="wg0",
            is_up=True,
            address="10.0.0.2/24",
            peers=(
                WireGuardPeerInfo(
                    public_key="demo-key",
                    endpoint="10.0.0.10:51820",
                    latest_handshake_epoch=int(time.time()) - 12,
                    rx_bytes=1024,
                    tx_bytes=2048,
                ),
            ),
        ),
        hosts=(
            RemoteHostStatus(name="server", address="10.0.0.10", reachable=True, latency_ms=4.2),
            RemoteHostStatus(name="nas", address="10.0.0.20", reachable=True, latency_ms=2.8),
        ),
    )

    svc_prev_mod = ServicesModule()
    svc_prev_win = IslandModuleWindow(module=svc_prev_mod, config=cfg, tab_config=cfg.services, niri=niri, scheduler=scheduler, coordinator=coord)
    svc_exp_mod = ServicesModule()
    svc_exp_win = IslandModuleWindow(module=svc_exp_mod, config=cfg, tab_config=cfg.services, niri=niri, scheduler=scheduler, coordinator=coord)

    work_hex = f"#{_ACTIVE_PALETTE['base04']}"
    personal_hex = f"#{_ACTIVE_PALETTE['base02']}"
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    ev1 = CalendarEvent(
        uid="e1",
        summary="Team Sync",
        calendar="work",
        color=work_hex,
        start=now,
        end=now + timedelta(hours=1),
        all_day=False,
        location="Room 2",
        description="Weekly planning",
        categories=("work",),
    )
    ev2 = CalendarEvent(
        uid="e2",
        summary="Design Review",
        calendar="personal",
        color=personal_hex,
        start=now + timedelta(hours=3),
        end=now + timedelta(hours=4),
        all_day=False,
        location="",
        description="Layout feedback",
        categories=("personal",),
    )
    ev3 = CalendarEvent(
        uid="e3",
        summary="Release Prep",
        calendar="work",
        color=work_hex,
        start=now + timedelta(days=2, hours=1),
        end=now + timedelta(days=2, hours=2),
        all_day=False,
        location="",
        description="",
        categories=("work",),
    )
    today = now.date()
    monday = week_monday_for(today)
    cal_snap = CalendarSnapshot(
        now=now,
        week_offset=0,
        window_start=monday,
        window_end=monday + timedelta(days=6),
        scroll_start=monday - timedelta(days=7),
        scroll_end=monday + timedelta(days=13),
        current_events=(ev1,),
        next_event=ev2,
        upcoming_events=(ev1, ev2, ev3),
        events_by_date={
            today: (ev1, ev2),
            today + timedelta(days=2): (ev3,),
        },
        calendar_colors={"work": work_hex, "personal": personal_hex},
        directory_exists=True,
    )

    cal_prev_mod = CalendarModule()
    cal_prev_win = IslandModuleWindow(module=cal_prev_mod, config=cfg, tab_config=cfg.calendar_tab, niri=niri, scheduler=scheduler, coordinator=coord)
    cal_exp_mod = CalendarModule()
    cal_exp_win = IslandModuleWindow(module=cal_exp_mod, config=cfg, tab_config=cfg.calendar_tab, niri=niri, scheduler=scheduler, coordinator=coord)

    try:
        for mod in (svc_prev_mod, svc_exp_mod):
            if mod.provider is not None:
                mod.provider._snapshot = svc_snap
                mod.provider.snapshot = lambda: svc_snap  # type: ignore[method-assign]
                mod.provider.refresh_now = lambda: None  # type: ignore[method-assign]
        svc_prev_mod._on_services_changed(svc_snap)
        svc_prev_win.show_preview_from_action()
        surf_svc_prev = _render_window_to_surface(svc_prev_win)

        svc_exp_mod._on_services_changed(svc_snap)
        svc_exp_win.open_expanded_from_action()
        svc_exp_mod._on_services_changed(svc_snap)
        surf_svc_exp = _render_window_to_surface(svc_exp_win)

        for mod in (cal_prev_mod, cal_exp_mod):
            if mod.provider is not None:
                mod.provider.snapshot = lambda: cal_snap  # type: ignore[method-assign]
                mod.provider.refresh = lambda: None  # type: ignore[method-assign]
        cal_prev_mod._on_calendar_changed(cal_snap)
        cal_prev_win.show_preview_from_action()
        surf_cal_prev = _render_window_to_surface(cal_prev_win)

        cal_exp_mod._on_calendar_changed(cal_snap)
        cal_exp_win.open_expanded_from_action()
        cal_exp_mod._on_calendar_changed(cal_snap)
        surf_cal_exp = _render_window_to_surface(cal_exp_win)

        pad = 10
        w_sp, h_sp = _surf_size(surf_svc_prev)
        w_se, _h_se = _surf_size(surf_svc_exp)
        _w_cp, h_cp = _surf_size(surf_cal_prev)
        x_cal = pad + max(w_sp, w_se) + 22
        y_svc_exp = 32 + h_sp + 26
        y_cal_exp = 32 + h_cp + 26
        _draw_backdrop_and_compose(
            out_dir / "services-calendar.png",
            [
                ("SERVICES • PREVIEW", surf_svc_prev, pad, 32),
                ("SERVICES • EXPANDED", surf_svc_exp, pad, y_svc_exp),
                ("CALENDAR • PREVIEW", surf_cal_prev, x_cal, 32),
                ("CALENDAR • EXPANDED", surf_cal_exp, x_cal, y_cal_exp),
            ],
            pad=pad,
        )
    finally:
        svc_prev_win.shutdown()
        svc_exp_win.shutdown()
        cal_prev_win.shutdown()
        cal_exp_win.shutdown()


def main() -> int:
    base_dir = ROOT / "docs" / "static" / "images" / "showcase"
    variants = [
        ("light", LIGHT_PALETTE, base_dir),
        ("dark", DARK_PALETTE, base_dir / "dark"),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        cal_dir = Path(tmp) / "cal"
        cal_dir.mkdir(parents=True, exist_ok=True)
        for name, palette, out_dir in variants:
            cfg = _make_config(cal_dir, palette)
            _load_application_css(cfg, palette)
            _render_center_states(cfg, out_dir)
            _render_notifications(cfg, out_dir)
            _render_audio_visual(cfg, out_dir)
            _render_columns_workspaces(cfg, out_dir)
            _render_services_calendar(cfg, out_dir, cal_dir)
            print(f"Rendered {name} showcase PNGs to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
