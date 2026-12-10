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
    "fg01": "797593",
    "fg02": "393552",
    "grey00": "DFDAD9",
    "grey01": "F4EDE8",
    "grey02": "CECACD",
    "base01": "B4637A",
    "base02": "286983",
    "base03": "EA9D34",
    "base04": "56949F",
    "base05": "907AA9",
}

DARK_PALETTE = {
    "bg00": "232136",
    "bg01": "2A273F",
    "bg02": "393552",
    "fg00": "E0DEF4",
    "fg01": "908CAA",
    "fg02": "FAF4ED",
    "grey00": "44415A",
    "grey01": "2A283E",
    "grey02": "56526E",
    "base01": "EB6F92",
    "base02": "3E8FB0",
    "base03": "F6C177",
    "base04": "9CCFD8",
    "base05": "C4A7E7",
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


def _hex_luma(h: str) -> int:
    h = h.strip().lstrip("#")
    return 299 * int(h[0:2], 16) + 587 * int(h[2:4], 16) + 114 * int(h[4:6], 16)


def _slider_thumb_hex(palette: dict[str, str]) -> str:
    bg_luma = _hex_luma(palette["bg00"])
    candidates = [palette[k].strip().lstrip("#") for k in ("fg02", "fg00") if k in palette]
    return max(candidates, key=lambda c: abs(_hex_luma(c) - bg_luma))


def _slider_thumb_hover_hex(thumb_hex: str) -> str:
    h = thumb_hex.strip().lstrip("#")
    pct = 50 if _hex_luma(h) < 128000 else 65
    r = (int(h[0:2], 16) * pct) // 100
    g = (int(h[2:4], 16) * pct) // 100
    b = (int(h[4:6], 16) * pct) // 100
    return f"{r:02X}{g:02X}{b:02X}"


def _load_application_css(cfg: IslandConfig, palette: dict[str, str] | None = None) -> None:
    global _ACTIVE_PROVIDER, _ACTIVE_PALETTE
    p = palette or DEFAULT_PALETTE
    _ACTIVE_PALETTE = p
    css_in = (ROOT / "src" / "style.css.in").read_text(encoding="utf-8")
    slider_thumb = _slider_thumb_hex(p)
    replacements = {
        "@bg00@": p["bg00"],
        "@bg01@": p["bg01"],
        "@bg02@": p["bg02"],
        "@bg00_rgb@": _hex_rgb(p["bg00"]),
        "@bg02_rgb@": _hex_rgb(p["bg02"]),
        "@fg00@": p["fg00"],
        "@fg01@": p["fg01"],
        "@fg02@": p["fg02"],
        "@slider_thumb@": slider_thumb,
        "@slider_thumb_hover@": _slider_thumb_hover_hex(slider_thumb),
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
        "@bump_rgb@": _hex_rgb(p["bg00"]),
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
        f"#audio-divider, #section-divider, #visual-divider {{ min-height: {bw}px; }}\n"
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


def _rounded_rect_path(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    rad = max(0.0, min(r, w * 0.5, h * 0.5))
    cr.new_path()
    cr.arc(x + rad, y + rad, rad, math.pi, 1.5 * math.pi)
    cr.arc(x + w - rad, y + rad, rad, 1.5 * math.pi, 2.0 * math.pi)
    cr.arc(x + w - rad, y + h - rad, rad, 0.0, 0.5 * math.pi)
    cr.arc(x + rad, y + h - rad, rad, 0.5 * math.pi, math.pi)
    cr.close_path()


_TILE_HDR_H = 30.0
_TILE_INNER_PAD = 14.0


def _tile_natural_size(surf: cairo.ImageSurface, label: str) -> tuple[int, int]:
    sw, sh = _surf_size(surf)
    min_lbl_w = max(140, len(label) * 8 + 44)
    return (
        max(sw + int(2 * _TILE_INNER_PAD), min_lbl_w),
        int(_TILE_HDR_H + 2 * _TILE_INNER_PAD + sh),
    )


def _create_sample_artwork(path: Path, palette: dict[str, str]) -> Path:
    """Create a crisp square geometric album cover PNG matching the active palette."""
    sz = 160
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, sz, sz)
    cr = cairo.Context(surf)
    cr.set_source_rgba(*_hex_rgba_tuple(palette["base05"], 1.0))
    cr.paint()

    grad = cairo.LinearGradient(0, 0, sz, sz)
    grad.add_color_stop_rgba(0.0, *_hex_rgba_tuple(palette["base04"], 0.92))
    grad.add_color_stop_rgba(0.55, *_hex_rgba_tuple(palette["base05"], 0.92))
    grad.add_color_stop_rgba(1.0, *_hex_rgba_tuple(palette["base01"], 0.92))
    cr.set_source(grad)
    cr.paint()

    cr.set_source_rgba(*_hex_rgba_tuple(palette["base03"], 0.92))
    cr.arc(sz * 0.64, sz * 0.36, 30.0, 0.0, 2.0 * math.pi)
    cr.fill()

    cr.set_source_rgba(*_hex_rgba_tuple(palette["bg00"], 0.32))
    cr.arc(sz * 0.35, sz * 0.72, 48.0, 0.0, 2.0 * math.pi)
    cr.fill()

    cr.set_source_rgba(*_hex_rgba_tuple(palette["fg02"], 0.85))
    cr.arc(sz * 0.5, sz * 0.5, 10.0, 0.0, 2.0 * math.pi)
    cr.fill()

    surf.write_to_png(str(path))
    return path


def _draw_tiled_showcase(
    out_path: Path,
    tiles: list[tuple[str, str, cairo.ImageSurface, int, int, int, int]],
    *,
    outer_pad: int = 16,
    scale: int = 2,
) -> None:
    """Render titled widget tiles neatly grouped inside a shared rounded container.

    Each tuple in `tiles` is `(label, accent_token, surface, x, y, w, h)` where `(x, y)` is
    relative to the interior origin `(outer_pad, outer_pad)`.
    """
    max_r = max(x + w for _lbl, _acc, _s, x, _y, w, _h in tiles)
    max_b = max(y + h for _lbl, _acc, _s, _x, y, _w, h in tiles)
    total_w = max(160, max_r + 2 * outer_pad)
    total_h = max(100, max_b + 2 * outer_pad)

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, total_w * scale, total_h * scale)
    surf.set_device_scale(float(scale), float(scale))
    cr = cairo.Context(surf)

    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)

    # Shared outer showcase container matching Fabric Island panel geometry
    cb = 2.0
    _rounded_rect_path(cr, cb * 0.5, cb * 0.5, total_w - cb, total_h - cb, 16.0)
    cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["bg02"], 1.0))
    cr.fill_preserve()
    cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["grey02"], 1.0))
    cr.set_line_width(cb)
    cr.stroke()

    for label, accent_token, item_surf, tx, ty, tw, th in tiles:
        x = float(outer_pad + tx)
        y = float(outer_pad + ty)
        w = float(tw)
        h = float(th)

        # Tile card surface + clip so header bar matches top rounded corners
        cr.save()
        _rounded_rect_path(cr, x + 1.0, y + 1.0, w - 2.0, h - 2.0, 12.0)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["bg01"], 1.0))
        cr.fill()

        _rounded_rect_path(cr, x + 1.0, y + 1.0, w - 2.0, h - 2.0, 12.0)
        cr.clip()

        # Header band + divider
        cr.rectangle(x, y, w, _TILE_HDR_H)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["bg00"], 0.92))
        cr.fill()

        cr.move_to(x, y + _TILE_HDR_H)
        cr.line_to(x + w, y + _TILE_HDR_H)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["grey00"], 1.0))
        cr.set_line_width(1.5)
        cr.stroke()

        # Accent indicator dot + crisp monospace tile label
        dot_x = x + 13.0
        dot_y = y + _TILE_HDR_H * 0.5
        cr.arc(dot_x, dot_y, 4.0, 0.0, 2.0 * math.pi)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE.get(accent_token, _ACTIVE_PALETTE["base04"]), 1.0))
        cr.fill()

        cr.select_font_face("monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(10.5)
        ext = cr.text_extents(label)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["fg02"], 1.0))
        tx_pos = dot_x + 10.0 - ext.x_bearing
        ty_pos = dot_y - (ext.height * 0.5 + ext.y_bearing)
        cr.move_to(tx_pos, ty_pos)
        cr.show_text(label)

        # Center 1-1 widget render inside tile content well
        sw, sh = _surf_size(item_surf)
        body_y = y + _TILE_HDR_H
        body_h = max(1.0, h - _TILE_HDR_H)
        sx = x + (w - sw) * 0.5
        sy = body_y + (body_h - sh) * 0.5
        cr.set_source_surface(item_surf, sx, sy)
        cr.paint()
        cr.restore()

        # Crisp tile outline above content
        _rounded_rect_path(cr, x + 1.0, y + 1.0, w - 2.0, h - 2.0, 12.0)
        cr.set_source_rgba(*_hex_rgba_tuple(_ACTIVE_PALETTE["grey00"], 1.0))
        cr.set_line_width(2.0)
        cr.stroke()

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


def _render_center_states(cfg: IslandConfig, out_dir: Path, art_path: Path) -> None:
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

        # 4. Music popup (fresh window so prior OSD state never suppresses it)
        win_mus = DynamicIslandWindow(cfg, niri=niri, scheduler=scheduler, coordinator=TabCoordinator())
        try:
            mpd_st = MpdState(
                active=True,
                playback_status="Playing",
                title="Midnight Drive",
                artist="Solar Echoes",
                artwork_path=str(art_path),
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
            assert win_mus.music_popup_view is not None
            win_mus.music_popup_view.refresh(mpd_st, source_name="MPD", audio_stream=stream)
            win_mus.state.trigger_event("music", {"source": "mpd", "state": mpd_st})
            win_mus.music_popup_view.refresh(mpd_st, source_name="MPD", audio_stream=stream)
            surf_music = _render_window_to_surface(win_mus)
        finally:
            win_mus.shutdown()

        # 5. Notification popup
        recs = _sample_notifications()[:2]
        win.state.close_popups()
        for r in reversed(recs):
            win.state.trigger_event("notification", {"record": r})
        surf_notif = _render_window_to_surface(win)

        gap = 12
        cmp_w, cmp_h = _tile_natural_size(surf_compact, "COMPACT")
        vol_w, vol_h = _tile_natural_size(surf_vol, "VOLUME OSD")
        bri_w, bri_h = _tile_natural_size(surf_bri, "BRIGHTNESS OSD")
        mus_w, mus_h = _tile_natural_size(surf_music, "MUSIC POPUP")
        not_w, not_h = _tile_natural_size(surf_notif, "NOTIFICATION POPUP")

        left_col_w = max(cmp_w, vol_w + gap + bri_w, mus_w)
        osd_pair_w = (left_col_w - gap) // 2
        bri_col_w = left_col_w - gap - osd_pair_w
        osd_h = max(vol_h, bri_h)

        left_total_h = cmp_h + gap + osd_h + gap + mus_h
        right_h = max(not_h, left_total_h)
        if left_total_h < right_h:
            mus_h += right_h - left_total_h

        y_osd = cmp_h + gap
        y_mus = y_osd + osd_h + gap
        x_right = left_col_w + gap

        _draw_tiled_showcase(
            out_dir / "center-states.png",
            [
                ("CENTER • COMPACT", "base02", surf_compact, 0, 0, left_col_w, cmp_h),
                ("VOLUME OSD", "base04", surf_vol, 0, y_osd, osd_pair_w, osd_h),
                ("BRIGHTNESS OSD", "base03", surf_bri, osd_pair_w + gap, y_osd, bri_col_w, osd_h),
                ("MUSIC POPUP", "base05", surf_music, 0, y_mus, left_col_w, mus_h),
                ("NOTIFICATION POPUP", "base01", surf_notif, x_right, 0, not_w, right_h),
            ],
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

        gap = 12
        pw, ph = _tile_natural_size(surf_prev, "NOTIFICATIONS • PREVIEW")
        ew, eh = _tile_natural_size(surf_exp, "NOTIFICATIONS • EXPANDED")
        row_h = max(ph, eh)
        _draw_tiled_showcase(
            out_dir / "notifications.png",
            [
                ("NOTIFICATIONS • PREVIEW", "base04", surf_prev, 0, 0, pw, row_h),
                ("NOTIFICATIONS • EXPANDED", "base05", surf_exp, pw + gap, 0, ew, row_h),
            ],
        )
    finally:
        win_prev.shutdown()
        win_exp.shutdown()


def _render_audio_visual(cfg: IslandConfig, out_dir: Path, art_path: Path) -> None:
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
        artwork_path=str(art_path),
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
        DisplayOutputInfo(name="eDP-1", make="BOE", model="Panel", width=2880, height=1920, refresh_hz=120.0, scale=2.0, vrr_enabled=True, is_focused=True),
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

        gap = 12
        pw, ph = _tile_natural_size(surf_prev, "AUDIO/VISUAL • PREVIEW")
        ew, eh = _tile_natural_size(surf_exp, "AUDIO/VISUAL • EXPANDED")
        row_h = max(ph, eh)
        _draw_tiled_showcase(
            out_dir / "audio-visual.png",
            [
                ("AUDIO/VISUAL • PREVIEW", "base04", surf_prev, 0, 0, pw, row_h),
                ("AUDIO/VISUAL • EXPANDED", "base05", surf_exp, pw + gap, 0, ew, row_h),
            ],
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

        gap = 12
        cw, ch = _tile_natural_size(surf_col, "COLUMNS • HOVER PREVIEW")
        ww, wh = _tile_natural_size(surf_ws, "WORKSPACES • FLYOUT")
        row_h = max(ch, wh)
        _draw_tiled_showcase(
            out_dir / "columns-workspaces.png",
            [
                ("COLUMNS • HOVER PREVIEW", "base04", surf_col, 0, 0, cw, row_h),
                ("WORKSPACES • FLYOUT", "base02", surf_ws, cw + gap, 0, ww, row_h),
            ],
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
        window_start=monday - timedelta(days=7),
        window_end=monday + timedelta(days=20),
        scroll_start=monday - timedelta(weeks=4),
        scroll_end=monday + timedelta(weeks=8, days=6),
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

        gap = 12
        sp_w, sp_h = _tile_natural_size(surf_svc_prev, "SERVICES • PREVIEW")
        se_w, se_h = _tile_natural_size(surf_svc_exp, "SERVICES • EXPANDED")
        cp_w, cp_h = _tile_natural_size(surf_cal_prev, "CALENDAR • PREVIEW")
        ce_w, ce_h = _tile_natural_size(surf_cal_exp, "CALENDAR • EXPANDED")

        col1_w = max(sp_w, se_w)
        col2_w = max(cp_w, ce_w)
        row1_h = max(sp_h, cp_h)
        row2_h = max(se_h, ce_h)

        _draw_tiled_showcase(
            out_dir / "services-calendar.png",
            [
                ("SERVICES • PREVIEW", "base04", surf_svc_prev, 0, 0, col1_w, row1_h),
                ("CALENDAR • PREVIEW", "base02", surf_cal_prev, col1_w + gap, 0, col2_w, row1_h),
                ("SERVICES • EXPANDED", "base05", surf_svc_exp, 0, row1_h + gap, col1_w, row2_h),
                ("CALENDAR • EXPANDED", "base03", surf_cal_exp, col1_w + gap, row1_h + gap, col2_w, row2_h),
            ],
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
            art_path = _create_sample_artwork(Path(tmp) / f"cover-{name}.png", palette)
            cfg = _make_config(cal_dir, palette)
            _load_application_css(cfg, palette)
            _render_center_states(cfg, out_dir, art_path)
            _render_notifications(cfg, out_dir)
            _render_audio_visual(cfg, out_dir, art_path)
            _render_columns_workspaces(cfg, out_dir)
            _render_services_calendar(cfg, out_dir, cal_dir)
            print(f"Rendered {name} showcase PNGs to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
