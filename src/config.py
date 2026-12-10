"""Typed configuration loading for the Fabric dynamic island and modular edge widgets."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .services.calendar import CalendarConfig

DEFAULT_COMPACT_HEIGHT = 28
DEFAULT_MAX_EXPANDED_WIDTH = 500
DEFAULT_TRANSITION_MS = 250
DEFAULT_BORDER_WIDTH = 3
DEFAULT_FLARE_RADIUS = 14
DEFAULT_BUMP_WIDTH = 75
DEFAULT_BUMP_DEPTH = 5
DEFAULT_COMPACT_PADDING_Y = 6
DEFAULT_COMPACT_PADDING_X = 10
DEFAULT_EXPANDED_HEADER_PADDING_Y = 6
DEFAULT_EXPANDED_PADDING = 10
DEFAULT_BUTTON_PADDING_Y = 4
DEFAULT_BUTTON_PADDING_X = 8
DEFAULT_CARD_PADDING = 8
DEFAULT_CARD_CONTAINER_PADDING = 0
DEFAULT_OPACITY = 0.94
DEFAULT_BUMP_HOVER_PADDING = 8
DEFAULT_HOVER_DELAY_MS = 120
DEFAULT_LEAVE_DELAY_MS = 200
DEFAULT_EDGE_MARGIN = 12
DEFAULT_FLOATING = True
DEFAULT_FLOATING_GAP = 4
DEFAULT_RECORDING_FILENAME_FORMAT = "Recording from %Y-%m-%d %H-%M-%S"
DEFAULT_RECORDING_EXTENSION = "ogv"
DEFAULT_RECORDING_COUNTDOWN_S = 3
DEFAULT_RECORDING_OPEN_COMMAND = "xdg-open"
DEFAULT_RECORDING_NOTIFY_ON_FINISH = True
DEFAULT_RECORDING_OPEN_DIR_COMMAND = "xdg-open"
DEFAULT_ELLIPSIZED_TEXT_SCROLL = "hover"
VALID_ELLIPSIZED_SCROLL_MODES = ("always", "hover", "never")
DEFAULT_COLOR_SCHEME = "auto"
VALID_COLOR_SCHEMES = ("auto", "light", "dark")
VALID_SEMANTIC_COLOR_KEYS = ("hover", "active", "urgent", "info", "brightness", "bump")

DEFAULT_LIGHT_PALETTE: dict[str, str] = {
    "bg00": "FAF4ED",
    "bg01": "FFFAF3",
    "bg02": "F2E9E1",
    "fg00": "575279",
    "fg01": "797593",
    "fg02": "393552",
    "grey00": "DFDAD9",
    "grey01": "F4EDE8",
    "grey02": "CECACD",
    "base00": "FAF4ED",
    "base01": "B4637A",
    "base02": "286983",
    "base03": "EA9D34",
    "base04": "56949F",
    "base05": "907AA9",
    "base06": "D7827E",
    "base07": "575279",
    "base08": "797593",
    "base09": "D7827E",
    "base10": "286983",
    "base11": "EA9D34",
    "base12": "56949F",
    "base13": "907AA9",
    "base14": "D7827E",
    "base15": "575279",
}

DEFAULT_DARK_PALETTE: dict[str, str] = {
    "bg00": "232136",
    "bg01": "2A273F",
    "bg02": "393552",
    "fg00": "E0DEF4",
    "fg01": "908CAA",
    "fg02": "FAF4ED",
    "grey00": "44415A",
    "grey01": "2A283E",
    "grey02": "56526E",
    "base00": "232136",
    "base01": "EB6F92",
    "base02": "3E8FB0",
    "base03": "F6C177",
    "base04": "9CCFD8",
    "base05": "C4A7E7",
    "base06": "EA9A97",
    "base07": "E0DEF4",
    "base08": "908CAA",
    "base09": "EA9A97",
    "base10": "3E8FB0",
    "base11": "F6C177",
    "base12": "9CCFD8",
    "base13": "C4A7E7",
    "base14": "EA9A97",
    "base15": "E0DEF4",
}

VALID_EDGES = ("top", "bottom", "left", "right")
VALID_BUMP_DIRECTIONS = ("left", "right", "up", "down")


@dataclass(frozen=True)
class BumpPositionConfig:
    """Calculated bump placement along the attached screen edge using anchor, direction, and percent."""

    anchor: str = "top left"
    direction: str = "right"  # "left" | "right" | "up" | "down"
    percent: float = 0.0


@dataclass(frozen=True)
class ThemeModeConfig:
    """Resolved palette and semantic accent color overrides for light or dark mode."""

    palette: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LIGHT_PALETTE))
    colors: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RemoteHostConfig:
    """Configured remote WireGuard/SSH host entry."""

    name: str
    address: str


@dataclass(frozen=True)
class EdgeTabConfig:
    """Placement, bump sizing, and expansion bounds for any edge-attached widget module."""

    enabled: bool = True
    edge: str = "top"  # "top" | "bottom" | "left" | "right"
    anchor: str = "top left"
    margin_top: int = 0
    margin_right: int = 0
    margin_bottom: int = 0
    margin_left: int = 0
    bump_width: int = DEFAULT_BUMP_WIDTH
    bump_depth: int = DEFAULT_BUMP_DEPTH
    hover_padding: int = DEFAULT_BUMP_HOVER_PADDING
    hover_delay_ms: int = DEFAULT_HOVER_DELAY_MS
    leave_delay_ms: int = DEFAULT_LEAVE_DELAY_MS
    max_preview_width: int = 360
    max_preview_height: int = 320
    max_expanded_width: int = 400
    max_expanded_height: int = 520
    opacity: float | None = None
    edge_margin: int | None = None
    floating: bool | None = None
    floating_gap: int | None = None
    bump_position: BumpPositionConfig | None = None

    def bump_pixel_size(self) -> tuple[int, int]:
        """Return `(width_px, height_px)` accounting for horizontal vs. vertical edge orientation."""
        if self.edge in ("left", "right"):
            return (self.bump_depth, self.bump_width)
        return (self.bump_width, self.bump_depth)

    def is_floating(self, config: IslandConfig) -> bool:
        """Return whether non-bump states float near the edge rather than attaching flush."""
        return self.floating if self.floating is not None else config.floating

    def effective_floating_gap(self, config: IslandConfig) -> int:
        """Return gap in pixels between screen edge and floating non-bump shell."""
        raw = self.floating_gap if self.floating_gap is not None else config.floating_gap
        return max(0, int(raw))


WidgetPlacementConfig = EdgeTabConfig


def default_center_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the center widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top",
        margin_top=0,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=480,
        max_preview_height=560,
        max_expanded_width=DEFAULT_MAX_EXPANDED_WIDTH,
        max_expanded_height=760,
    )


def default_notifications_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the notifications widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top left",
        margin_top=0,
        margin_right=0,
        margin_bottom=0,
        margin_left=360,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=360,
        max_preview_height=120,
        max_expanded_width=480,
        max_expanded_height=560,
    )


def default_audio_visual_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the audio-visual widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top right",
        margin_top=0,
        margin_right=360,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=360,
        max_preview_height=120,
        max_expanded_width=480,
        max_expanded_height=640,
    )


def default_columns_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the columns widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top left",
        margin_top=0,
        margin_right=0,
        margin_bottom=0,
        margin_left=48,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=360,
        max_preview_height=180,
        max_expanded_width=400,
        max_expanded_height=520,
    )


def default_workspaces_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the workspaces widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="left",
        anchor="top left",
        margin_top=48,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=96,
        max_preview_height=420,
        max_expanded_width=380,
        max_expanded_height=560,
    )


def default_services_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the services widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top right",
        margin_top=0,
        margin_right=48,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=300,
        max_preview_height=120,
        max_expanded_width=400,
        max_expanded_height=560,
    )


def default_calendar_tab_config() -> EdgeTabConfig:
    """Return default placement and size settings for the calendar widget."""
    return EdgeTabConfig(
        enabled=True,
        edge="right",
        anchor="top right",
        margin_top=48,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_depth=DEFAULT_BUMP_DEPTH,
        max_preview_width=440,
        max_preview_height=160,
        max_expanded_width=720,
        max_expanded_height=460,
    )


@dataclass(frozen=True)
class AudioVisualSectionsConfig:
    """Default expand/collapse states for Audio/Visual widget sections."""

    play_controls_default_open: bool = True
    audio_outputs_default_open: bool = False
    visual_display_default_open: bool = True


CenterSectionsConfig = AudioVisualSectionsConfig


@dataclass(frozen=True)
class RecordingConfig:
    """Screen recording destination, naming, countdown, opener, and notification settings."""

    directory: str | None = None
    filename_format: str = DEFAULT_RECORDING_FILENAME_FORMAT
    extension: str = DEFAULT_RECORDING_EXTENSION
    countdown_seconds: int = DEFAULT_RECORDING_COUNTDOWN_S
    open_command: str = DEFAULT_RECORDING_OPEN_COMMAND
    notify_on_finish: bool = DEFAULT_RECORDING_NOTIFY_ON_FINISH
    open_directory_command: str = DEFAULT_RECORDING_OPEN_DIR_COMMAND


@dataclass(frozen=True)
class EventDurations:
    """Default temporary and idle durations (compact_idle_ms in ms, popups in seconds)."""

    notification: float = 5.0
    music: float = 3.0
    volume: float = 1.5
    brightness: float = 1.5
    compact_idle_ms: int = 5000

    @property
    def compact_idle(self) -> float:
        """Compact idle timeout in seconds."""
        return max(0.05, float(self.compact_idle_ms) / 1000.0)

    def for_kind(self, kind: str) -> float:
        """Return configured timeout in seconds for a temporary event kind."""
        mapping = {
            "notification": self.notification,
            "music": self.music,
            "volume": self.volume,
            "brightness": self.brightness,
            "compact_idle": self.compact_idle,
        }
        return max(0.05, float(mapping.get(kind, self.notification)))


@dataclass(frozen=True)
class IslandConfig:
    """Runtime configuration for the dynamic island and edge widget modules."""

    durations: EventDurations = field(default_factory=EventDurations)
    notification_history_limit: int = 50
    max_popup_notifications: int = 4
    notification_mode: str = "auto"  # "auto" | "daemon" | "monitor"
    suppress_popups_when_external_daemon: bool = True
    reduced_motion: bool | None = None
    battery_warning_threshold: int = 20
    battery_critical_threshold: int = 10
    compact_height: int = DEFAULT_COMPACT_HEIGHT
    compact_padding_y: int = DEFAULT_COMPACT_PADDING_Y
    compact_padding_x: int = DEFAULT_COMPACT_PADDING_X
    expanded_header_padding_y: int = DEFAULT_EXPANDED_HEADER_PADDING_Y
    expanded_padding: int = DEFAULT_EXPANDED_PADDING
    button_padding_y: int = DEFAULT_BUTTON_PADDING_Y
    button_padding_x: int = DEFAULT_BUTTON_PADDING_X
    card_padding: int = DEFAULT_CARD_PADDING
    card_container_padding: int = DEFAULT_CARD_CONTAINER_PADDING
    max_expanded_width: int = DEFAULT_MAX_EXPANDED_WIDTH
    margin_top: int = 0
    transition_ms: int = DEFAULT_TRANSITION_MS
    border_width: int = DEFAULT_BORDER_WIDTH
    flare_radius: int = DEFAULT_FLARE_RADIUS
    bump_width: int = DEFAULT_BUMP_WIDTH
    bump_depth: int = DEFAULT_BUMP_DEPTH
    bump_hover_padding: int = DEFAULT_BUMP_HOVER_PADDING
    hover_delay_ms: int = DEFAULT_HOVER_DELAY_MS
    leave_delay_ms: int = DEFAULT_LEAVE_DELAY_MS
    opacity: float = DEFAULT_OPACITY
    edge_margin: int = DEFAULT_EDGE_MARGIN
    floating: bool = DEFAULT_FLOATING
    floating_gap: int = DEFAULT_FLOATING_GAP
    exclude_self_host: bool = True
    ellipsized_text_scroll: str = DEFAULT_ELLIPSIZED_TEXT_SCROLL
    audio_visual_sections: AudioVisualSectionsConfig = field(default_factory=AudioVisualSectionsConfig)
    color_scheme: str = DEFAULT_COLOR_SCHEME
    palette: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LIGHT_PALETTE))
    colors: dict[str, str] = field(default_factory=dict)
    light: ThemeModeConfig = field(
        default_factory=lambda: ThemeModeConfig(palette=dict(DEFAULT_LIGHT_PALETTE))
    )
    dark: ThemeModeConfig = field(
        default_factory=lambda: ThemeModeConfig(palette=dict(DEFAULT_DARK_PALETTE))
    )
    center: EdgeTabConfig = field(default_factory=default_center_tab_config)
    notifications: EdgeTabConfig = field(default_factory=default_notifications_tab_config)
    audio_visual: EdgeTabConfig = field(default_factory=default_audio_visual_tab_config)
    columns: EdgeTabConfig = field(default_factory=default_columns_tab_config)
    workspaces: EdgeTabConfig = field(default_factory=default_workspaces_tab_config)
    services: EdgeTabConfig = field(default_factory=default_services_tab_config)
    calendar_tab: EdgeTabConfig = field(default_factory=default_calendar_tab_config)
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    recording: RecordingConfig = field(default_factory=RecordingConfig)
    remote_hosts: tuple[RemoteHostConfig, ...] = ()

    @property
    def center_sections(self) -> AudioVisualSectionsConfig:
        """Backwards-compatible alias for `audio_visual_sections`."""
        return self.audio_visual_sections

    def theme_for_mode(self, mode: str) -> ThemeModeConfig:
        """Return resolved palette and semantic colors for `'light'` or `'dark'`."""
        return self.dark if str(mode).strip().lower() == "dark" else self.light

    @property
    def compact_content_height(self) -> int:
        """Content height after subtracting compact vertical padding and bottom border."""
        return max(10, self.compact_height - 2 * self.compact_padding_y - self.border_width)

    @property
    def compact_shell_padding_x(self) -> int:
        """CSS horizontal padding for compact mode, including top flare overhang."""
        return self.flare_radius + self.compact_padding_x

    @property
    def expanded_bottom_padding(self) -> int:
        """Bottom padding inside top-attached shells, compensating for border-top-width: 0."""
        return max(0, self.expanded_padding - self.border_width)

    @property
    def expanded_menu_bottom_padding(self) -> int:
        """Bottom padding inside the expanded center island, balanced against the top header."""
        return min(self.expanded_header_padding_y, self.expanded_bottom_padding)

    @property
    def expanded_shell_padding_x(self) -> int:
        """CSS horizontal padding for expanded/popup modes, including top flare overhang."""
        return self.flare_radius + self.expanded_padding

    def expanded_content_width(self, max_width: int | None = None) -> int:
        """Usable width inside an expanded shell, accounting for flare, padding, and borders."""
        outer_width = self.center.max_expanded_width if max_width is None else max_width
        return max(260, outer_width - 2 * (self.expanded_shell_padding_x + self.border_width))

    def notification_content_width(self, max_width: int | None = None) -> int:
        """Usable list width inside the padded, bordered notification viewport."""
        return max(
            260,
            self.expanded_content_width(max_width)
            - 2 * (self.card_container_padding + self.border_width),
        )

    def notification_card_width(self) -> int:
        """Shared target width for notification cards in both center popups and notifications tab."""
        return max(
            280,
            self.notification_content_width(self.notifications.max_expanded_width) - 8,
        )


def _clamp_positive(value: Any, default: float) -> float:
    try:
        parsed = float(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


def _clamp_opacity(value: Any, default: float | None) -> float | None:
    if value is None:
        return default
    try:
        parsed = float(value)
        return max(0.0, min(1.0, parsed))
    except (TypeError, ValueError):
        return default


def _clamp_int(value: Any, default: int, minimum: int = 1) -> int:
    try:
        parsed = int(value)
        return parsed if parsed >= minimum else default
    except (TypeError, ValueError):
        return default


def _first_present(d: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in d and d[key] is not None:
            return d[key]
    return None


def _parse_bump_position(raw: Any, *, edge: str, anchor: str) -> BumpPositionConfig | None:
    if not isinstance(raw, dict):
        return None
    raw_dir = str(raw.get("direction") or "").strip().lower()
    if raw_dir not in VALID_BUMP_DIRECTIONS:
        return None
    try:
        pct = float(raw.get("percent"))
    except (TypeError, ValueError):
        return None
    pct = max(0.0, min(100.0, pct))
    raw_anchor = raw.get("anchor")
    anchor_str = str(raw_anchor).strip().lower() if raw_anchor is not None and str(raw_anchor).strip() else anchor
    if not anchor_str:
        anchor_str = edge
    return BumpPositionConfig(anchor=anchor_str, direction=raw_dir, percent=pct)


def _strip_cidr(address: str) -> str:
    return address.split("/", 1)[0].strip()


def _normalize_edge(raw_edge: Any, default_edge: str) -> str:
    edge = str(raw_edge or default_edge).strip().lower()
    return edge if edge in VALID_EDGES else default_edge


def _normalize_anchor(raw_anchor: Any, *, edge: str, default_anchor: str, edge_overridden: bool) -> str:
    if raw_anchor is not None and str(raw_anchor).strip():
        return str(raw_anchor).strip().lower()
    if edge_overridden:
        return edge
    return default_anchor


def _parse_edge_tab(
    raw_section: Any,
    defaults: EdgeTabConfig,
    *,
    global_bump_width: int | None = None,
    global_bump_depth: int | None = None,
    global_hover_padding: int,
    global_hover_delay: int,
    global_leave_delay: int,
) -> EdgeTabConfig:
    d = raw_section if isinstance(raw_section, dict) else {}
    enabled_raw = d.get("enabled")
    enabled = enabled_raw if isinstance(enabled_raw, bool) else defaults.enabled
    edge = _normalize_edge(d.get("edge"), defaults.edge)
    edge_overridden = d.get("edge") is not None and edge != defaults.edge
    anchor = _normalize_anchor(
        d.get("anchor"),
        edge=edge,
        default_anchor=defaults.anchor,
        edge_overridden=edge_overridden,
    )
    fallback_bw = defaults.bump_width if global_bump_width is None else global_bump_width
    fallback_bd = defaults.bump_depth if global_bump_depth is None else global_bump_depth
    raw_bump_width = _first_present(d, "bumpWidth", "bump-width", "bump_width")
    raw_bump_depth = _first_present(d, "bumpDepth", "bump-depth", "bump_depth", "bumpHeight")
    raw_bump_pos = _first_present(d, "bumpPosition", "bump-position", "bump_position")
    bump_pos = (
        _parse_bump_position(raw_bump_pos, edge=edge, anchor=anchor)
        if raw_bump_pos is not None
        else defaults.bump_position
    )
    return EdgeTabConfig(
        enabled=enabled,
        edge=edge,
        anchor=anchor,
        margin_top=_clamp_int(d.get("marginTop"), defaults.margin_top, minimum=0),
        margin_right=_clamp_int(d.get("marginRight"), defaults.margin_right, minimum=0),
        margin_bottom=_clamp_int(d.get("marginBottom"), defaults.margin_bottom, minimum=0),
        margin_left=_clamp_int(d.get("marginLeft"), defaults.margin_left, minimum=0),
        bump_width=_clamp_int(raw_bump_width, fallback_bw, minimum=2),
        bump_depth=_clamp_int(raw_bump_depth, fallback_bd, minimum=2),
        hover_padding=_clamp_int(d.get("hoverPadding"), global_hover_padding, minimum=0),
        hover_delay_ms=_clamp_int(d.get("hoverDelayMs"), global_hover_delay, minimum=0),
        leave_delay_ms=_clamp_int(d.get("leaveDelayMs"), global_leave_delay, minimum=0),
        max_preview_width=_clamp_int(
            d.get("maxPreviewWidth"), defaults.max_preview_width, minimum=40
        ),
        max_preview_height=_clamp_int(
            d.get("maxPreviewHeight"), defaults.max_preview_height, minimum=40
        ),
        max_expanded_width=_clamp_int(
            d.get("maxExpandedWidth"), defaults.max_expanded_width, minimum=200
        ),
        max_expanded_height=_clamp_int(
            d.get("maxExpandedHeight"), defaults.max_expanded_height, minimum=160
        ),
        opacity=_clamp_opacity(d.get("opacity"), defaults.opacity),
        edge_margin=(
            _clamp_int(d.get("edgeMargin"), 0, minimum=0)
            if d.get("edgeMargin") is not None
            else defaults.edge_margin
        ),
        floating=d.get("floating") if isinstance(d.get("floating"), bool) else defaults.floating,
        floating_gap=(
            _clamp_int(d.get("floatingGap"), 0, minimum=0)
            if d.get("floatingGap") is not None
            else defaults.floating_gap
        ),
        bump_position=bump_pos,
    )


def _parse_str_tuple(raw_val: Any) -> tuple[str, ...]:
    if not isinstance(raw_val, (list, tuple)):
        return ()
    return tuple(str(x).strip() for x in raw_val if str(x).strip())


def _normalize_hex_token(raw: Any) -> str:
    return str(raw).strip().lstrip("#").replace(" ", "")


def _parse_palette_dict(raw_val: Any) -> dict[str, str]:
    if not isinstance(raw_val, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw_val.items():
        if v is None:
            continue
        key = str(k).strip().lower()
        val = _normalize_hex_token(v)
        if key and val:
            out[key] = val
    return out


def _parse_colors_dict(raw_val: Any) -> dict[str, str]:
    if not isinstance(raw_val, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw_val.items():
        if v is None:
            continue
        key = str(k).strip().lower()
        val = str(v).strip().lstrip("#") if key == "bump" else _normalize_hex_token(v)
        if key in VALID_SEMANTIC_COLOR_KEYS and val:
            out[key] = val
    return out


def _resolve_mode_theme(
    mode: str,
    base_palette: dict[str, str],
    base_colors: dict[str, str],
    raw_mode: Any,
) -> ThemeModeConfig:
    mode_dict = raw_mode if isinstance(raw_mode, dict) else {}
    mode_palette = _parse_palette_dict(mode_dict.get("palette"))
    mode_colors = _parse_colors_dict(mode_dict.get("colors"))
    base_customized = bool(base_palette) and base_palette != {
        k.lower(): v for k, v in DEFAULT_LIGHT_PALETTE.items()
    }
    if mode == "dark":
        if not mode_palette and base_customized:
            eff_palette = {**DEFAULT_LIGHT_PALETTE, **base_palette}
        else:
            eff_palette = {**DEFAULT_DARK_PALETTE, **mode_palette}
    else:
        eff_palette = {**DEFAULT_LIGHT_PALETTE, **base_palette, **mode_palette}
    eff_colors = {**base_colors, **mode_colors}
    return ThemeModeConfig(palette=eff_palette, colors=eff_colors)


def _parse_calendar_config(raw_section: Any, raw_palette: Any) -> CalendarConfig:
    d = raw_section if isinstance(raw_section, dict) else {}
    pal = {str(k).strip().lower(): str(v).strip() for k, v in raw_palette.items()} if isinstance(raw_palette, dict) else {}

    raw_colors = d.get("categoryColors")
    cat_colors: dict[str, str] = {}
    if isinstance(raw_colors, dict):
        for k, v in raw_colors.items():
            key = str(k).strip()
            val = str(v).strip()
            if key and val:
                cat_colors[key] = val

    ignore_raw = d.get("ignoreHiddenDirs")
    ignore_hidden = ignore_raw if isinstance(ignore_raw, bool) else True

    return CalendarConfig(
        directory=str(d.get("directory") or "~/.calendar"),
        ignore_hidden_dirs=ignore_hidden,
        include_dirs=_parse_str_tuple(d.get("includeDirs")),
        exclude_dirs=_parse_str_tuple(d.get("excludeDirs")),
        category_colors=cat_colors,
        default_color=str(d.get("defaultColor") or "base04"),
        upcoming_days=_clamp_int(d.get("upcomingDays"), 30, minimum=1),
        upcoming_limit=_clamp_int(d.get("upcomingLimit"), 25, minimum=1),
        refresh_interval_s=_clamp_int(d.get("refreshIntervalSeconds"), 60, minimum=5),
        palette=pal,
    )


def _parse_recording_config(raw_section: Any) -> RecordingConfig:
    d = raw_section if isinstance(raw_section, dict) else {}
    dir_raw = d.get("directory")
    directory = str(dir_raw).strip() if isinstance(dir_raw, str) and dir_raw.strip() else None

    fmt_raw = d.get("filenameFormat")
    filename_format = (
        str(fmt_raw).strip()
        if isinstance(fmt_raw, str) and fmt_raw.strip()
        else DEFAULT_RECORDING_FILENAME_FORMAT
    )

    ext_raw = d.get("extension")
    ext_clean = str(ext_raw).strip().lstrip(".") if isinstance(ext_raw, str) else ""
    extension = ext_clean or DEFAULT_RECORDING_EXTENSION

    open_raw = d.get("openCommand")
    open_command = (
        str(open_raw).strip()
        if isinstance(open_raw, str) and open_raw.strip()
        else DEFAULT_RECORDING_OPEN_COMMAND
    )

    notify_raw = d.get("notifyOnFinish")
    notify_on_finish = notify_raw if isinstance(notify_raw, bool) else DEFAULT_RECORDING_NOTIFY_ON_FINISH

    dir_cmd_raw = d.get("openDirectoryCommand")
    open_dir_command = (
        str(dir_cmd_raw).strip()
        if isinstance(dir_cmd_raw, str) and dir_cmd_raw.strip()
        else DEFAULT_RECORDING_OPEN_DIR_COMMAND
    )

    return RecordingConfig(
        directory=directory,
        filename_format=filename_format,
        extension=extension,
        countdown_seconds=_clamp_int(
            d.get("countdownSeconds"), DEFAULT_RECORDING_COUNTDOWN_S, minimum=0
        ),
        open_command=open_command,
        notify_on_finish=notify_on_finish,
        open_directory_command=open_dir_command,
    )


def _parse_remote_hosts(raw_hosts: Any) -> tuple[RemoteHostConfig, ...]:
    if not isinstance(raw_hosts, list):
        return ()
    result: list[RemoteHostConfig] = []
    for item in raw_hosts:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        addr = _strip_cidr(str(item.get("address") or ""))
        if name and addr:
            result.append(RemoteHostConfig(name=name, address=addr))
    return tuple(result)


def load_config(config_path: str | None = None) -> IslandConfig:
    """Load configuration from explicit path, env var, XDG config, or defaults."""
    candidates: list[Path] = []
    if config_path:
        candidates.append(Path(config_path))
    if env_path := os.environ.get("FABRIC_ISLAND_CONFIG"):
        candidates.append(Path(env_path))
    xdg_config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    candidates.append(Path(xdg_config) / "fabric-island" / "config.json")

    raw: dict[str, Any] = {}
    for path in candidates:
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
                    break
            except Exception:
                continue

    raw_durations = raw.get("durations") if isinstance(raw.get("durations"), dict) else {}
    durations = EventDurations(
        notification=_clamp_positive(raw_durations.get("notification"), 5.0),
        music=_clamp_positive(raw_durations.get("music"), 3.0),
        volume=_clamp_positive(raw_durations.get("volume"), 1.5),
        brightness=_clamp_positive(raw_durations.get("brightness"), 1.5),
        compact_idle_ms=_clamp_int(raw_durations.get("compactIdle"), 5000, minimum=50),
    )

    mode = str(raw.get("notificationMode", "auto")).lower()
    if mode not in ("auto", "daemon", "monitor"):
        mode = "auto"

    reduced_raw = raw.get("reducedMotion")
    reduced_motion = reduced_raw if isinstance(reduced_raw, bool) else None

    suppress_raw = raw.get("suppressPopupsWhenExternalDaemon")
    suppress_external = suppress_raw if isinstance(suppress_raw, bool) else True

    warn_threshold = _clamp_int(raw.get("batteryWarningThreshold"), 20, minimum=1)
    crit_threshold = min(
        warn_threshold,
        _clamp_int(raw.get("batteryCriticalThreshold"), 10, minimum=1),
    )

    hover_padding = _clamp_int(
        raw.get("bumpHoverPadding"), DEFAULT_BUMP_HOVER_PADDING, minimum=0
    )
    hover_delay = _clamp_int(raw.get("hoverDelayMs"), DEFAULT_HOVER_DELAY_MS, minimum=0)
    leave_delay = _clamp_int(raw.get("leaveDelayMs"), DEFAULT_LEAVE_DELAY_MS, minimum=0)

    max_expanded_width = _clamp_int(
        raw.get("maxExpandedWidth"), DEFAULT_MAX_EXPANDED_WIDTH, minimum=280
    )
    margin_top = _clamp_int(raw.get("marginTop"), 0, minimum=0)
    bump_width = _clamp_int(
        _first_present(raw, "bumpWidth", "bump-width", "bump_width"),
        DEFAULT_BUMP_WIDTH,
        minimum=2,
    )
    bump_depth = _clamp_int(
        _first_present(raw, "bumpDepth", "bump-depth", "bump_depth", "bumpHeight"),
        DEFAULT_BUMP_DEPTH,
        minimum=2,
    )

    base_center_defaults = default_center_tab_config()
    center_defaults = EdgeTabConfig(
        enabled=base_center_defaults.enabled,
        edge=base_center_defaults.edge,
        anchor=base_center_defaults.anchor,
        margin_top=margin_top,
        margin_right=base_center_defaults.margin_right,
        margin_bottom=base_center_defaults.margin_bottom,
        margin_left=base_center_defaults.margin_left,
        bump_width=bump_width,
        bump_depth=bump_depth,
        hover_padding=hover_padding,
        hover_delay_ms=hover_delay,
        leave_delay_ms=leave_delay,
        max_preview_width=base_center_defaults.max_preview_width,
        max_preview_height=base_center_defaults.max_preview_height,
        max_expanded_width=max_expanded_width,
        max_expanded_height=base_center_defaults.max_expanded_height,
    )
    center_cfg = _parse_edge_tab(
        raw.get("center"),
        center_defaults,
        global_bump_width=bump_width,
        global_bump_depth=bump_depth,
        global_hover_padding=hover_padding,
        global_hover_delay=hover_delay,
        global_leave_delay=leave_delay,
    )

    raw_av = raw.get("audioVisual") if isinstance(raw.get("audioVisual"), dict) else (
        raw.get("audio-visual") if isinstance(raw.get("audio-visual"), dict) else {}
    )
    raw_center = raw.get("center") if isinstance(raw.get("center"), dict) else {}
    raw_sections = (
        raw_av.get("sections")
        if isinstance(raw_av.get("sections"), dict)
        else (raw_center.get("sections") if isinstance(raw_center.get("sections"), dict) else {})
    )

    def _section_open(key: str, default_open: bool) -> bool:
        sec = raw_sections.get(key)
        if isinstance(sec, dict) and isinstance(sec.get("defaultOpen"), bool):
            return sec["defaultOpen"]
        return default_open

    av_sections = AudioVisualSectionsConfig(
        play_controls_default_open=_section_open("playControls", True),
        audio_outputs_default_open=_section_open("audioOutputs", False),
        visual_display_default_open=_section_open("visualDisplay", True),
    )

    raw_scheme = _first_present(raw, "colorScheme", "color-scheme", "color_scheme")
    scheme_str = str(raw_scheme or DEFAULT_COLOR_SCHEME).strip().lower()
    color_scheme = scheme_str if scheme_str in VALID_COLOR_SCHEMES else DEFAULT_COLOR_SCHEME

    base_palette = _parse_palette_dict(raw.get("palette"))
    base_colors = _parse_colors_dict(raw.get("colors"))
    light_theme = _resolve_mode_theme("light", base_palette, base_colors, raw.get("light"))
    dark_theme = _resolve_mode_theme("dark", base_palette, base_colors, raw.get("dark"))
    palette = dark_theme.palette if color_scheme == "dark" else light_theme.palette
    opacity_val = _clamp_opacity(raw.get("opacity"), DEFAULT_OPACITY)
    assert opacity_val is not None
    exclude_self_raw = raw.get("excludeSelfHost")
    exclude_self_host = exclude_self_raw if isinstance(exclude_self_raw, bool) else True

    scroll_raw = str(raw.get("ellipsizedTextScroll") or DEFAULT_ELLIPSIZED_TEXT_SCROLL).strip().lower()
    scroll_mode = scroll_raw if scroll_raw in VALID_ELLIPSIZED_SCROLL_MODES else DEFAULT_ELLIPSIZED_TEXT_SCROLL

    return IslandConfig(
        durations=durations,
        notification_history_limit=_clamp_int(raw.get("notificationHistoryLimit"), 50, minimum=1),
        max_popup_notifications=_clamp_int(raw.get("maxPopupNotifications"), 4, minimum=1),
        notification_mode=mode,
        suppress_popups_when_external_daemon=suppress_external,
        reduced_motion=reduced_motion,
        battery_warning_threshold=warn_threshold,
        battery_critical_threshold=crit_threshold,
        compact_height=_clamp_int(raw.get("compactHeight"), DEFAULT_COMPACT_HEIGHT, minimum=16),
        compact_padding_y=_clamp_int(
            raw.get("compactPaddingY"), DEFAULT_COMPACT_PADDING_Y, minimum=0
        ),
        compact_padding_x=_clamp_int(
            raw.get("compactPaddingX"), DEFAULT_COMPACT_PADDING_X, minimum=0
        ),
        expanded_header_padding_y=_clamp_int(
            raw.get("expandedHeaderPaddingY"), DEFAULT_EXPANDED_HEADER_PADDING_Y, minimum=0
        ),
        expanded_padding=_clamp_int(
            raw.get("expandedPadding"), DEFAULT_EXPANDED_PADDING, minimum=0
        ),
        button_padding_y=_clamp_int(
            raw.get("buttonPaddingY"), DEFAULT_BUTTON_PADDING_Y, minimum=0
        ),
        button_padding_x=_clamp_int(
            raw.get("buttonPaddingX"), DEFAULT_BUTTON_PADDING_X, minimum=0
        ),
        card_padding=_clamp_int(raw.get("cardPadding"), DEFAULT_CARD_PADDING, minimum=0),
        card_container_padding=_clamp_int(
            raw.get("cardContainerPadding"), DEFAULT_CARD_CONTAINER_PADDING, minimum=0
        ),
        max_expanded_width=center_cfg.max_expanded_width,
        margin_top=center_cfg.margin_top,
        transition_ms=_clamp_int(raw.get("transitionMs"), DEFAULT_TRANSITION_MS, minimum=0),
        border_width=_clamp_int(raw.get("borderWidth"), DEFAULT_BORDER_WIDTH, minimum=1),
        flare_radius=_clamp_int(raw.get("flareRadius"), DEFAULT_FLARE_RADIUS, minimum=2),
        bump_width=bump_width,
        bump_depth=bump_depth,
        bump_hover_padding=hover_padding,
        hover_delay_ms=hover_delay,
        leave_delay_ms=leave_delay,
        opacity=opacity_val,
        edge_margin=_clamp_int(raw.get("edgeMargin"), DEFAULT_EDGE_MARGIN, minimum=0),
        floating=raw.get("floating") if isinstance(raw.get("floating"), bool) else DEFAULT_FLOATING,
        floating_gap=_clamp_int(raw.get("floatingGap"), DEFAULT_FLOATING_GAP, minimum=0),
        exclude_self_host=exclude_self_host,
        ellipsized_text_scroll=scroll_mode,
        audio_visual_sections=av_sections,
        color_scheme=color_scheme,
        palette=palette,
        colors=base_colors,
        light=light_theme,
        dark=dark_theme,
        center=center_cfg,
        notifications=_parse_edge_tab(
            raw.get("notifications"),
            default_notifications_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        audio_visual=_parse_edge_tab(
            raw.get("audioVisual") if raw.get("audioVisual") is not None else raw.get("audio-visual"),
            default_audio_visual_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        columns=_parse_edge_tab(
            raw.get("columns"),
            default_columns_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        workspaces=_parse_edge_tab(
            raw.get("workspaces"),
            default_workspaces_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        services=_parse_edge_tab(
            raw.get("services"),
            default_services_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        calendar_tab=_parse_edge_tab(
            raw.get("calendar"),
            default_calendar_tab_config(),
            global_bump_width=bump_width,
            global_bump_depth=bump_depth,
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        calendar=_parse_calendar_config(raw.get("calendar"), palette),
        recording=_parse_recording_config(
            raw.get("recording")
            if isinstance(raw.get("recording"), dict)
            else raw_av.get("recording", {})
        ),
        remote_hosts=_parse_remote_hosts(raw.get("remoteHosts")),
    )
