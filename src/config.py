"""Typed configuration loading for the Fabric dynamic island and modular edge widgets."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .services.calendar import CalendarConfig

DEFAULT_TOGGLE_KEYBIND = "Mod+XF86Open"
DEFAULT_EXPAND_KEYBIND = "Mod+Shift+XF86Open"
DEFAULT_COMPACT_HEIGHT = 28
DEFAULT_MAX_EXPANDED_WIDTH = 500
DEFAULT_TRANSITION_MS = 250
DEFAULT_BORDER_WIDTH = 3
DEFAULT_FLARE_RADIUS = 14
DEFAULT_BUMP_WIDTH = 200
DEFAULT_BUMP_HEIGHT = 5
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

VALID_EDGES = ("top", "bottom", "left", "right")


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
    bump_width: int = 100
    bump_height: int = 5
    hover_padding: int = DEFAULT_BUMP_HOVER_PADDING
    hover_delay_ms: int = DEFAULT_HOVER_DELAY_MS
    leave_delay_ms: int = DEFAULT_LEAVE_DELAY_MS
    max_preview_width: int = 360
    max_preview_height: int = 320
    max_expanded_width: int = 400
    max_expanded_height: int = 520
    opacity: float | None = None


WidgetPlacementConfig = EdgeTabConfig


def default_center_tab_config() -> EdgeTabConfig:
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top",
        margin_top=0,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=DEFAULT_BUMP_WIDTH,
        bump_height=DEFAULT_BUMP_HEIGHT,
        max_preview_width=460,
        max_preview_height=260,
        max_expanded_width=DEFAULT_MAX_EXPANDED_WIDTH,
        max_expanded_height=760,
    )


def default_columns_tab_config() -> EdgeTabConfig:
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top left",
        margin_top=0,
        margin_right=0,
        margin_bottom=0,
        margin_left=48,
        bump_width=200,
        bump_height=5,
        max_preview_width=360,
        max_preview_height=180,
        max_expanded_width=400,
        max_expanded_height=520,
    )


def default_workspaces_tab_config() -> EdgeTabConfig:
    return EdgeTabConfig(
        enabled=True,
        edge="left",
        anchor="top left",
        margin_top=48,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=5,
        bump_height=200,
        max_preview_width=96,
        max_preview_height=420,
        max_expanded_width=380,
        max_expanded_height=560,
    )


def default_services_tab_config() -> EdgeTabConfig:
    return EdgeTabConfig(
        enabled=True,
        edge="top",
        anchor="top right",
        margin_top=0,
        margin_right=48,
        margin_bottom=0,
        margin_left=0,
        bump_width=200,
        bump_height=5,
        max_preview_width=300,
        max_preview_height=120,
        max_expanded_width=400,
        max_expanded_height=560,
    )


def default_calendar_tab_config() -> EdgeTabConfig:
    return EdgeTabConfig(
        enabled=True,
        edge="right",
        anchor="top right",
        margin_top=48,
        margin_right=0,
        margin_bottom=0,
        margin_left=0,
        bump_width=5,
        bump_height=200,
        max_preview_width=440,
        max_preview_height=160,
        max_expanded_width=720,
        max_expanded_height=460,
    )


@dataclass(frozen=True)
class CenterSectionsConfig:
    """Default expand/collapse states for center island sections."""

    play_controls_default_open: bool = True
    notifications_default_open: bool = True
    audio_outputs_default_open: bool = False


@dataclass(frozen=True)
class EventDurations:
    """Default temporary and idle durations in seconds."""

    notification: float = 5.0
    music: float = 3.0
    volume: float = 1.5
    brightness: float = 1.5
    compact_idle: float = 5.0

    def for_kind(self, kind: str) -> float:
        """Return configured timeout in seconds for a temporary event kind."""
        mapping = {
            "notification": self.notification,
            "music": self.music,
            "volume": self.volume,
            "brightness": self.brightness,
            "compact_idle": self.compact_idle,
        }
        return max(0.2, float(mapping.get(kind, self.notification)))


@dataclass(frozen=True)
class IslandConfig:
    """Runtime configuration for the dynamic island and edge widget modules."""

    toggle_keybind: str = DEFAULT_TOGGLE_KEYBIND
    expand_keybind: str = DEFAULT_EXPAND_KEYBIND
    durations: EventDurations = field(default_factory=EventDurations)
    notification_history_limit: int = 50
    max_popup_notifications: int = 4
    notification_mode: str = "auto"  # "auto" | "daemon" | "monitor"
    suppress_popups_when_external_daemon: bool = True
    reduced_motion: bool | None = None
    battery_warning_threshold: int = 20
    battery_critical_threshold: int = 20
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
    bump_height: int = DEFAULT_BUMP_HEIGHT
    bump_hover_padding: int = DEFAULT_BUMP_HOVER_PADDING
    hover_delay_ms: int = DEFAULT_HOVER_DELAY_MS
    leave_delay_ms: int = DEFAULT_LEAVE_DELAY_MS
    opacity: float = DEFAULT_OPACITY
    exclude_self_host: bool = True
    center_sections: CenterSectionsConfig = field(default_factory=CenterSectionsConfig)
    palette: dict[str, str] = field(default_factory=dict)
    center: EdgeTabConfig = field(default_factory=default_center_tab_config)
    columns: EdgeTabConfig = field(default_factory=default_columns_tab_config)
    workspaces: EdgeTabConfig = field(default_factory=default_workspaces_tab_config)
    services: EdgeTabConfig = field(default_factory=default_services_tab_config)
    calendar_tab: EdgeTabConfig = field(default_factory=default_calendar_tab_config)
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    remote_hosts: tuple[RemoteHostConfig, ...] = ()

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
    return EdgeTabConfig(
        enabled=enabled,
        edge=edge,
        anchor=anchor,
        margin_top=_clamp_int(d.get("marginTop"), defaults.margin_top, minimum=0),
        margin_right=_clamp_int(d.get("marginRight"), defaults.margin_right, minimum=0),
        margin_bottom=_clamp_int(d.get("marginBottom"), defaults.margin_bottom, minimum=0),
        margin_left=_clamp_int(d.get("marginLeft"), defaults.margin_left, minimum=0),
        bump_width=_clamp_int(d.get("bumpWidth"), defaults.bump_width, minimum=2),
        bump_height=_clamp_int(d.get("bumpHeight"), defaults.bump_height, minimum=2),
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
    )


def _parse_str_tuple(raw_val: Any) -> tuple[str, ...]:
    if not isinstance(raw_val, (list, tuple)):
        return ()
    return tuple(str(x).strip() for x in raw_val if str(x).strip())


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
        compact_idle=_clamp_positive(raw_durations.get("compactIdle"), 5.0),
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
        _clamp_int(raw.get("batteryCriticalThreshold"), 20, minimum=1),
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
    bump_width = _clamp_int(raw.get("bumpWidth"), DEFAULT_BUMP_WIDTH, minimum=2)
    bump_height = _clamp_int(raw.get("bumpHeight"), DEFAULT_BUMP_HEIGHT, minimum=2)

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
        bump_height=bump_height,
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
        global_hover_padding=hover_padding,
        global_hover_delay=hover_delay,
        global_leave_delay=leave_delay,
    )

    raw_center = raw.get("center") if isinstance(raw.get("center"), dict) else {}
    raw_sections = raw_center.get("sections") if isinstance(raw_center.get("sections"), dict) else {}

    def _section_open(key: str, default_open: bool) -> bool:
        sec = raw_sections.get(key)
        if isinstance(sec, dict) and isinstance(sec.get("defaultOpen"), bool):
            return sec["defaultOpen"]
        return default_open

    center_sections = CenterSectionsConfig(
        play_controls_default_open=_section_open("playControls", True),
        notifications_default_open=_section_open("notifications", True),
        audio_outputs_default_open=_section_open("audioOutputs", False),
    )

    raw_pal = raw.get("palette")
    palette = (
        {str(k).strip().lower(): str(v).strip() for k, v in raw_pal.items()}
        if isinstance(raw_pal, dict)
        else {}
    )
    opacity_val = _clamp_opacity(raw.get("opacity"), DEFAULT_OPACITY)
    assert opacity_val is not None
    exclude_self_raw = raw.get("excludeSelfHost")
    exclude_self_host = exclude_self_raw if isinstance(exclude_self_raw, bool) else True

    return IslandConfig(
        toggle_keybind=str(raw.get("toggleKeybind") or DEFAULT_TOGGLE_KEYBIND),
        expand_keybind=str(raw.get("expandKeybind") or DEFAULT_EXPAND_KEYBIND),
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
        bump_width=center_cfg.bump_width,
        bump_height=center_cfg.bump_height,
        bump_hover_padding=hover_padding,
        hover_delay_ms=hover_delay,
        leave_delay_ms=leave_delay,
        opacity=opacity_val,
        exclude_self_host=exclude_self_host,
        center_sections=center_sections,
        palette=palette,
        center=center_cfg,
        columns=_parse_edge_tab(
            raw.get("columns"),
            default_columns_tab_config(),
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        workspaces=_parse_edge_tab(
            raw.get("workspaces"),
            default_workspaces_tab_config(),
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        services=_parse_edge_tab(
            raw.get("services"),
            default_services_tab_config(),
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        calendar_tab=_parse_edge_tab(
            raw.get("calendar"),
            default_calendar_tab_config(),
            global_hover_padding=hover_padding,
            global_hover_delay=hover_delay,
            global_leave_delay=leave_delay,
        ),
        calendar=_parse_calendar_config(raw.get("calendar"), raw.get("palette")),
        remote_hosts=_parse_remote_hosts(raw.get("remoteHosts")),
    )
