"""Theme color resolution, CSS rendering, and live system light/dark detection."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from .config import DEFAULT_LIGHT_PALETTE, IslandConfig

STYLE_TEMPLATE_PATH = Path(__file__).with_name("style.css.in")

_FALLBACK_COLOR_TOKENS: dict[str, str] = {
    "hover": "base04",
    "active": "base02",
    "urgent": "base01",
    "info": "base02",
    "brightness": "base03",
}


def normalize_hex(raw: Any, default: str = "000000") -> str:
    """Strip `#` and whitespace and return a 6-character hex string if valid."""
    cleaned = str(raw or "").strip().lstrip("#").replace(" ", "")
    if len(cleaned) == 6 and all(c in "0123456789abcdefABCDEF" for c in cleaned):
        return cleaned.upper()
    return default


def hex_to_rgb_str(raw_hex: Any, default: str = "250, 244, 237") -> str:
    """Convert a 6-digit hex color to comma-separated `r, g, b` string."""
    h = normalize_hex(raw_hex, default="")
    if len(h) != 6:
        return default
    return f"{int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}"


def resolve_slider_thumb_hex(palette: dict[str, str]) -> str | None:
    """Return `bg00` in light palettes and `fg00` in dark palettes (without leading `#`)."""
    if "bg00" not in palette and "fg00" not in palette:
        return None
    bg_raw = palette.get("bg00", "FAF4ED").strip().lstrip("#")
    fg_raw = palette.get("fg00", "575279").strip().lstrip("#")
    if len(bg_raw) != 6 or len(fg_raw) != 6:
        return None
    try:
        bg_luma = 299 * int(bg_raw[0:2], 16) + 587 * int(bg_raw[2:4], 16) + 114 * int(bg_raw[4:6], 16)
        fg_luma = 299 * int(fg_raw[0:2], 16) + 587 * int(fg_raw[2:4], 16) + 114 * int(fg_raw[4:6], 16)
    except ValueError:
        return None
    return fg_raw if bg_luma < fg_luma else bg_raw


def resolve_semantic_colors(
    palette: dict[str, str],
    colors: dict[str, str] | None = None,
) -> dict[str, str]:
    """Resolve `hover`, `active`, `urgent`, `info`, and `brightness` hex colors (without `#`)."""
    merged_palette = {**DEFAULT_LIGHT_PALETTE, **palette}
    overrides = colors or {}
    resolved: dict[str, str] = {}
    for key, fallback_token in _FALLBACK_COLOR_TOKENS.items():
        raw = overrides.get(key)
        fallback = merged_palette.get(fallback_token, DEFAULT_LIGHT_PALETTE[fallback_token])
        resolved[key] = normalize_hex(raw if raw else fallback, default=fallback)
    return resolved


def render_stylesheet(cfg: IslandConfig, mode: str) -> str:
    """Render `style.css.in` for `'light'` or `'dark'` using `cfg` palette, colors, and layout."""
    theme = cfg.theme_for_mode(mode)
    palette = {**DEFAULT_LIGHT_PALETTE, **theme.palette}
    sem = resolve_semantic_colors(palette, theme.colors)
    bg00 = normalize_hex(palette.get("bg00"), default=DEFAULT_LIGHT_PALETTE["bg00"])
    bg01 = normalize_hex(palette.get("bg01"), default=DEFAULT_LIGHT_PALETTE["bg01"])
    bg02 = normalize_hex(palette.get("bg02"), default=DEFAULT_LIGHT_PALETTE["bg02"])
    fg00 = normalize_hex(palette.get("fg00"), default=DEFAULT_LIGHT_PALETTE["fg00"])
    fg01 = normalize_hex(palette.get("fg01"), default=DEFAULT_LIGHT_PALETTE["fg01"])
    fg02 = normalize_hex(palette.get("fg02"), default=DEFAULT_LIGHT_PALETTE["fg02"])
    grey00 = normalize_hex(palette.get("grey00"), default=DEFAULT_LIGHT_PALETTE["grey00"])
    grey02 = normalize_hex(palette.get("grey02"), default=DEFAULT_LIGHT_PALETTE["grey02"])
    slider_thumb = resolve_slider_thumb_hex(palette) or bg00

    replacements = {
        "@bg00@": bg00,
        "@bg01@": bg01,
        "@bg02@": bg02,
        "@bg00_rgb@": hex_to_rgb_str(bg00),
        "@bg02_rgb@": hex_to_rgb_str(bg02),
        "@fg00@": fg00,
        "@fg01@": fg01,
        "@fg02@": fg02,
        "@slider_thumb@": slider_thumb,
        "@grey00@": grey00,
        "@grey02@": grey02,
        "@grey02_rgb@": hex_to_rgb_str(grey02),
        "@base01@": sem["urgent"],
        "@base02@": sem["active"],
        "@base03@": sem["brightness"],
        "@base04@": sem["info"],
        "@base04_rgb@": hex_to_rgb_str(sem["info"]),
        "@base05@": sem["hover"],
        "@base05_rgb@": hex_to_rgb_str(sem["hover"]),
        "@shell_opacity@": str(cfg.opacity),
        "@compact_content_height@": str(cfg.compact_content_height),
        "@expanded_header_padding_y@": str(cfg.expanded_header_padding_y),
        "@expanded_padding@": str(cfg.expanded_padding),
        "@button_padding_y@": str(cfg.button_padding_y),
        "@button_padding_x@": str(cfg.button_padding_x),
        "@card_padding@": str(cfg.card_padding),
        "@transition_ms@": str(cfg.transition_ms),
        "@border_width@": str(cfg.border_width),
        "@card_radius@": "10",
        "@btn_radius@": "8",
    }
    rendered = STYLE_TEMPLATE_PATH.read_text(encoding="utf-8")
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)
    return rendered


def build_override_css(cfg: IslandConfig, mode: str, *, reduced_motion: bool = False) -> str:
    """Build runtime layout, opacity, and palette-dependent CSS overrides for `mode`."""
    theme = cfg.theme_for_mode(mode)
    t_ms = 0 if reduced_motion else cfg.transition_ms
    bw = cfg.border_width
    eh_y = cfg.expanded_header_padding_y
    ep = cfg.expanded_padding
    bp_y = cfg.button_padding_y
    bp_x = cfg.button_padding_x

    bg_rgb = hex_to_rgb_str(theme.palette.get("bg00", "FAF4ED"))
    thumb_hex = resolve_slider_thumb_hex(theme.palette)
    slider_thumb_css = (
        f"scale.card-slider slider, scale.ui-slider slider, "
        f"scale#music-seek slider, scale#audio-stream-vol slider "
        f"{{ background-color: #{thumb_hex}; }}\n"
        if thumb_hex
        else ""
    )
    per_shell_opacity_css = ""
    for wid, tc in (
        ("island", cfg.center),
        ("notifications", cfg.notifications),
        ("audio-visual", cfg.audio_visual),
        ("columns", cfg.columns),
        ("workspaces", cfg.workspaces),
        ("services", cfg.services),
        ("calendar", cfg.calendar_tab),
    ):
        if tc.opacity is not None:
            per_shell_opacity_css += f"#{wid}-shell {{ background-color: rgba({bg_rgb}, {tc.opacity}); }}\n"

    return (
        f"#compact-pill {{ min-height: {cfg.compact_content_height}px; }}\n"
        f"#island-shell, .edge-tab-shell, .island-shell {{ background-color: rgba({bg_rgb}, {cfg.opacity}); border-width: 0; padding: 0; transition: background-color {t_ms}ms ease, border-color {t_ms}ms ease, color {t_ms}ms ease; }}\n"
        f"{per_shell_opacity_css}"
        f".widget-expanded-panel.edge-top {{ margin-top: {eh_y}px; padding-top: {ep}px; border-top-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-bottom {{ margin-bottom: {eh_y}px; padding-bottom: {ep}px; border-bottom-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-left {{ margin-left: {ep}px; padding-left: {ep}px; border-left-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-right {{ margin-right: {ep}px; padding-right: {ep}px; border-right-width: {bw}px; }}\n"
        f".ws-flyout-bar {{ margin-left: {ep}px; }}\n"
        f".action-btn, .svc-btn, .win-btn, .ws-btn, .cal-day-btn, #music-art-box, .audio-art-box {{ transition: background-color {t_ms}ms ease, border-color {t_ms}ms ease, color {t_ms}ms ease; }}\n"
        f".collapse-icon-btn, .audio-mute-btn, .section-header-row .panel-header {{ transition: color {t_ms}ms ease; }}\n"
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
        f"{slider_thumb_css}"
    )


def _read_gsettings_color_scheme() -> str | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src is None or src.lookup("org.gnome.desktop.interface", True) is None:
            return None
        settings = Gio.Settings.new("org.gnome.desktop.interface")
        val = str(settings.get_string("color-scheme") or "").strip().lower()
        if val == "prefer-dark":
            return "dark"
        if val == "prefer-light":
            return "light"
    except Exception:
        return None
    return None


def _read_portal_color_scheme() -> str | None:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Settings",
            "Read",
            GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")),
            GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE,
            500,
            None,
        )
        inner = res.get_child_value(0).get_variant()
        if inner.get_type_string() == "v":
            inner = inner.get_variant()
        code = int(inner.unpack())
        if code == 1:
            return "dark"
        if code == 2:
            return "light"
    except Exception:
        return None
    return None


def _read_gtk_prefer_dark() -> str | None:
    try:
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None and bool(gtk_settings.get_property("gtk-application-prefer-dark-theme")):
            return "dark"
    except Exception:
        return None
    return None


def detect_system_color_scheme() -> str:
    """Detect desktop `'dark'` or `'light'` preference via GSettings, portal, or GTK."""
    return (
        _read_gsettings_color_scheme()
        or _read_portal_color_scheme()
        or _read_gtk_prefer_dark()
        or "light"
    )


def resolve_active_mode(configured_scheme: str, system_scheme: str | None = None) -> str:
    """Resolve the active mode (`'light'` or `'dark'`) from `configured_scheme`."""
    norm = str(configured_scheme or "auto").strip().lower()
    if norm in ("light", "dark"):
        return norm
    sys_mode = str(system_scheme or detect_system_color_scheme()).strip().lower()
    return "dark" if sys_mode == "dark" else "light"


class SystemColorSchemeMonitor:
    """Watches desktop color-scheme settings and notifies when light/dark mode changes."""

    def __init__(self, on_mode_changed: Callable[[str], None]):
        self._on_mode_changed = on_mode_changed
        self._gsettings: Gio.Settings | None = None
        self._gsettings_hid: int | None = None
        self._gtk_settings: Gtk.Settings | None = None
        self._gtk_hid: int | None = None
        self._dbus: Gio.DBusConnection | None = None
        self._dbus_sub_id: int | None = None
        self._last_mode: str = detect_system_color_scheme()

    @property
    def current_mode(self) -> str:
        return self._last_mode

    def start(self) -> None:
        try:
            src = Gio.SettingsSchemaSource.get_default()
            if src is not None and src.lookup("org.gnome.desktop.interface", True) is not None:
                self._gsettings = Gio.Settings.new("org.gnome.desktop.interface")
                self._gsettings_hid = self._gsettings.connect(
                    "changed::color-scheme",
                    self._on_gsettings_changed,
                )
        except Exception:
            self._gsettings = None

        try:
            self._dbus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._dbus_sub_id = self._dbus.signal_subscribe(
                "org.freedesktop.portal.Desktop",
                "org.freedesktop.portal.Settings",
                "SettingChanged",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.appearance",
                Gio.DBusSignalFlags.NONE,
                self._on_portal_setting_changed,
            )
        except Exception:
            self._dbus = None
            self._dbus_sub_id = None

        try:
            gtk_settings = Gtk.Settings.get_default()
            if gtk_settings is not None:
                self._gtk_settings = gtk_settings
                self._gtk_hid = gtk_settings.connect(
                    "notify::gtk-application-prefer-dark-theme",
                    self._on_gtk_setting_changed,
                )
        except Exception:
            self._gtk_settings = None

    def _emit_mode(self, mode: str) -> None:
        norm = "dark" if mode == "dark" else "light"
        if norm != self._last_mode:
            self._last_mode = norm
            GLib.idle_add(lambda: (self._on_mode_changed(norm), False)[1])

    def _on_gsettings_changed(self, settings: Gio.Settings, _key: str) -> None:
        val = str(settings.get_string("color-scheme") or "").strip().lower()
        if val == "prefer-dark":
            self._emit_mode("dark")
        elif val == "prefer-light":
            self._emit_mode("light")
        else:
            self._emit_mode(detect_system_color_scheme())

    def _on_portal_setting_changed(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
    ) -> None:
        try:
            namespace, key, val = params.unpack()
            if namespace == "org.freedesktop.appearance" and key == "color-scheme":
                code = int(val)
                if code == 1:
                    self._emit_mode("dark")
                elif code == 2:
                    self._emit_mode("light")
        except Exception:
            pass

    def _on_gtk_setting_changed(self, *_args: Any) -> None:
        self._emit_mode(detect_system_color_scheme())

    def shutdown(self) -> None:
        if self._gsettings is not None and self._gsettings_hid is not None:
            try:
                self._gsettings.disconnect(self._gsettings_hid)
            except Exception:
                pass
        self._gsettings = None
        self._gsettings_hid = None

        if self._gtk_settings is not None and self._gtk_hid is not None:
            try:
                self._gtk_settings.disconnect(self._gtk_hid)
            except Exception:
                pass
        self._gtk_settings = None
        self._gtk_hid = None

        if self._dbus is not None and self._dbus_sub_id is not None:
            try:
                self._dbus.signal_unsubscribe(self._dbus_sub_id)
            except Exception:
                pass
        self._dbus = None
        self._dbus_sub_id = None
