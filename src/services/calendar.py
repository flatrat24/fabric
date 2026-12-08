"""ICS calendar discovery, recurrence expansion, and khal-compatible category color mapping."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable

import gi
from icalendar import Calendar as ICalCalendar
import recurring_ical_events

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

# Standard khal color names mapped to harmonious fallback hex values (overridden by
# active theme palette tokens when provided).
KHAL_COLOR_PALETTE_KEYS: dict[str, tuple[str, str]] = {
    "black": ("fg02", "#393552"),
    "white": ("bg01", "#FFFAF3"),
    "brown": ("base01", "#B4637A"),
    "yellow": ("base03", "#EA9D34"),
    "dark gray": ("fg00", "#575279"),
    "dark grey": ("fg00", "#575279"),
    "light gray": ("fg01", "#797593"),
    "light grey": ("fg01", "#797593"),
    "dark green": ("base02", "#286983"),
    "light green": ("base10", "#286983"),
    "dark blue": ("base04", "#56949F"),
    "light blue": ("base12", "#56949F"),
    "dark magenta": ("base05", "#907AA9"),
    "light magenta": ("base13", "#907AA9"),
    "dark cyan": ("base06", "#D7827E"),
    "light cyan": ("base14", "#D7827E"),
    "dark red": ("base01", "#B4637A"),
    "light red": ("base09", "#D7827E"),
    # Helpful non-khal aliases
    "red": ("base01", "#B4637A"),
    "green": ("base02", "#286983"),
    "blue": ("base04", "#56949F"),
    "magenta": ("base05", "#907AA9"),
    "purple": ("base05", "#907AA9"),
    "cyan": ("base06", "#D7827E"),
    "orange": ("base03", "#EA9D34"),
    "gray": ("fg01", "#797593"),
    "grey": ("fg01", "#797593"),
}

FALLBACK_PALETTE_KEYS: tuple[tuple[str, str], ...] = (
    ("base04", "#56949F"),
    ("base02", "#286983"),
    ("base05", "#907AA9"),
    ("base03", "#EA9D34"),
    ("base06", "#D7827E"),
    ("base01", "#B4637A"),
)


def _local_tz():
    return datetime.now().astimezone().tzinfo


def ensure_local_aware(dt: datetime | date, *, end_of_all_day: bool = False) -> tuple[datetime, bool]:
    """Convert an iCalendar date/datetime to a timezone-aware local datetime and all_day flag."""
    tz = _local_tz()
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            return dt.replace(tzinfo=tz), False
        return dt.astimezone(tz), False
    # Plain date -> all-day event
    d = dt
    if end_of_all_day:
        return datetime.combine(d, time(0, 0), tzinfo=tz), True
    return datetime.combine(d, time(0, 0), tzinfo=tz), True


def _normalize_hex(raw: str) -> str | None:
    cleaned = raw.strip().lstrip("#")
    if len(cleaned) == 6 and all(c in "0123456789abcdefABCDEF" for c in cleaned):
        return f"#{cleaned.upper()}"
    return None


def resolve_calendar_color(
    spec: str | None,
    *,
    palette: dict[str, str] | None = None,
    fallback_seed: str = "",
) -> str:
    """Resolve a hex color, theme palette token, or khal color name to `#RRGGBB`."""
    pal = palette or {}
    if spec:
        raw = str(spec).strip()
        if hex_val := _normalize_hex(raw):
            return hex_val
        low = raw.lower()
        if low in pal:
            if hex_val := _normalize_hex(str(pal[low])):
                return hex_val
        if low in KHAL_COLOR_PALETTE_KEYS:
            tok, default_hex = KHAL_COLOR_PALETTE_KEYS[low]
            if tok in pal:
                if hex_val := _normalize_hex(str(pal[tok])):
                    return hex_val
            return default_hex

    idx = 0
    if fallback_seed:
        digest = hashlib.sha256(fallback_seed.encode("utf-8")).digest()
        idx = digest[0] % len(FALLBACK_PALETTE_KEYS)
    tok, default_hex = FALLBACK_PALETTE_KEYS[idx]
    if tok in pal:
        if hex_val := _normalize_hex(str(pal[tok])):
            return hex_val
    return default_hex


@dataclass(frozen=True)
class CalendarConfig:
    """Configuration for calendar discovery, colors, and upcoming event display."""

    directory: str = "~/.calendar"
    ignore_hidden_dirs: bool = True
    include_dirs: tuple[str, ...] = ()
    exclude_dirs: tuple[str, ...] = ()
    category_colors: dict[str, str] = field(default_factory=dict)
    default_color: str = "base04"
    upcoming_days: int = 30
    upcoming_limit: int = 25
    refresh_interval_s: int = 60
    palette: dict[str, str] = field(default_factory=dict)

    def resolved_directory(self) -> Path:
        return Path(os.path.expandvars(self.directory)).expanduser()


@dataclass(frozen=True)
class CalendarEvent:
    """Single expanded calendar event occurrence in local time."""

    uid: str
    summary: str
    calendar: str
    color: str
    start: datetime
    end: datetime
    all_day: bool = False
    location: str = ""
    description: str = ""
    categories: tuple[str, ...] = ()

    def spans_date(self, target_date: date) -> bool:
        """True if this event occurs on `target_date` (handling exclusive midnight end)."""
        start_d = self.start.date()
        end_dt = self.end
        if end_dt <= self.start:
            end_d = start_d
        elif end_dt.time() == time(0, 0, 0) and end_dt.date() > start_d:
            end_d = end_dt.date() - timedelta(days=1)
        else:
            end_d = end_dt.date()
        return start_d <= target_date <= end_d

    def is_active_at(self, moment: datetime) -> bool:
        if self.end <= self.start:
            return self.start.date() == moment.date() if self.all_day else False
        return self.start <= moment < self.end


@dataclass(frozen=True)
class CalendarSnapshot:
    """Immutable view model for the calendar preview and scrollable week grid."""

    now: datetime
    week_offset: int
    window_start: date
    window_end: date
    scroll_start: date
    scroll_end: date
    current_events: tuple[CalendarEvent, ...]
    next_event: CalendarEvent | None
    upcoming_events: tuple[CalendarEvent, ...]
    events_by_date: dict[date, tuple[CalendarEvent, ...]]
    calendar_colors: dict[str, str]
    directory_exists: bool


def week_monday_for(target_date: date) -> date:
    """Return the Monday of the week containing `target_date`."""
    return target_date - timedelta(days=target_date.weekday())


def four_week_bounds(today: date, week_offset: int = 0) -> tuple[date, date]:
    """Return `(start_monday, end_sunday)` for 1 prior + current + 2 future weeks."""
    base_monday = week_monday_for(today) + timedelta(weeks=week_offset - 1)
    end_sunday = base_monday + timedelta(days=27)
    return base_monday, end_sunday


def _extract_text(component: Any, prop: str) -> str:
    val = component.get(prop)
    if val is None:
        return ""
    try:
        return str(val).strip()
    except Exception:
        return ""


def _extract_categories(component: Any) -> tuple[str, ...]:
    raw = component.get("CATEGORIES")
    if raw is None:
        return ()
    items = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for item in items:
        if hasattr(item, "cats"):
            for cat in item.cats:
                text = str(cat).strip()
                if text:
                    out.append(text)
        else:
            for part in str(item).split(","):
                text = part.strip()
                if text:
                    out.append(text)
    return tuple(out)


def _resolve_event_color(
    calendar_name: str,
    categories: tuple[str, ...],
    config: CalendarConfig,
) -> str:
    lowered_map = {k.strip().lower(): v for k, v in config.category_colors.items()}
    for cat in categories:
        if cat.lower() in lowered_map:
            return resolve_calendar_color(
                lowered_map[cat.lower()],
                palette=config.palette,
                fallback_seed=cat,
            )
    if calendar_name.lower() in lowered_map:
        return resolve_calendar_color(
            lowered_map[calendar_name.lower()],
            palette=config.palette,
            fallback_seed=calendar_name,
        )
    if config.default_color and calendar_name == "default":
        return resolve_calendar_color(
            config.default_color,
            palette=config.palette,
            fallback_seed=calendar_name,
        )
    return resolve_calendar_color(
        None,
        palette=config.palette,
        fallback_seed=calendar_name,
    )


def _resolve_directory_color(calendar_name: str, config: CalendarConfig) -> str:
    lowered_map = {k.strip().lower(): v for k, v in config.category_colors.items()}
    if calendar_name.lower() in lowered_map:
        return resolve_calendar_color(
            lowered_map[calendar_name.lower()],
            palette=config.palette,
            fallback_seed=calendar_name,
        )
    return resolve_calendar_color(None, palette=config.palette, fallback_seed=calendar_name)


class CalendarRepository:
    """Caches parsed `.ics` files and queries recurring events across date ranges."""

    def __init__(self, config: CalendarConfig):
        self.config = config
        self._cal_cache: dict[Path, tuple[int, int, ICalCalendar]] = {}

    def discover_calendar_dirs(self) -> tuple[bool, list[tuple[str, Path]]]:
        """Return `(root_exists, [(calendar_name, dir_path), ...])` honoring hidden/include/exclude filters."""
        root = self.config.resolved_directory()
        if not root.is_dir():
            return False, []

        include_set = {x.strip() for x in self.config.include_dirs if x.strip()}
        exclude_set = {x.strip() for x in self.config.exclude_dirs if x.strip()}
        dirs: list[tuple[str, Path]] = []

        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return True, []

        has_top_ics = False
        for entry in entries:
            if entry.is_file() and entry.suffix.lower() == ".ics":
                has_top_ics = True
                continue
            if not entry.is_dir():
                continue
            name = entry.name
            if name in exclude_set:
                continue
            if include_set:
                if name not in include_set:
                    continue
            elif self.config.ignore_hidden_dirs and name.startswith("."):
                continue
            dirs.append((name, entry))

        if has_top_ics and (not include_set or "default" in include_set) and "default" not in exclude_set:
            dirs.append(("default", root))
        return True, dirs

    def _load_ics(self, path: Path) -> ICalCalendar | None:
        try:
            st = path.stat()
        except OSError:
            self._cal_cache.pop(path, None)
            return None

        sig = (st.st_mtime_ns, st.st_size)
        cached = self._cal_cache.get(path)
        if cached is not None and cached[0] == sig[0] and cached[1] == sig[1]:
            return cached[2]

        try:
            raw = path.read_bytes()
            cal = ICalCalendar.from_ical(raw)
        except Exception:
            return None
        self._cal_cache[path] = (sig[0], sig[1], cal)
        return cal

    def query_events(self, range_start: date, range_end: date) -> tuple[bool, dict[str, str], list[CalendarEvent]]:
        """Query all expanded events overlapping `[range_start, range_end]` inclusive."""
        exists, cal_dirs = self.discover_calendar_dirs()
        if not exists:
            return False, {}, []

        tz = _local_tz()
        start_dt = datetime.combine(range_start, time(0, 0), tzinfo=tz)
        end_dt = datetime.combine(range_end + timedelta(days=1), time(0, 0), tzinfo=tz)

        cal_colors: dict[str, str] = {}
        events: list[CalendarEvent] = []
        seen_paths: set[Path] = set()

        for cal_name, cal_path in cal_dirs:
            cal_colors[cal_name] = _resolve_directory_color(cal_name, self.config)
            try:
                if cal_path == self.config.resolved_directory():
                    ics_files = sorted(p for p in cal_path.iterdir() if p.is_file() and p.suffix.lower() == ".ics")
                else:
                    ics_files = sorted(cal_path.rglob("*.ics"))
            except OSError:
                continue

            for ics_file in ics_files:
                seen_paths.add(ics_file)
                cal = self._load_ics(ics_file)
                if cal is None:
                    continue
                try:
                    occurrences = recurring_ical_events.of(cal).between(start_dt, end_dt)
                except Exception:
                    continue

                for comp in occurrences:
                    if getattr(comp, "name", "") != "VEVENT":
                        continue
                    dtstart_prop = comp.get("DTSTART")
                    if dtstart_prop is None:
                        continue
                    start_local, is_all_day = ensure_local_aware(dtstart_prop.dt)

                    dtend_prop = comp.get("DTEND")
                    if dtend_prop is not None:
                        end_local, _ = ensure_local_aware(dtend_prop.dt, end_of_all_day=is_all_day)
                    else:
                        dur_prop = comp.get("DURATION")
                        if dur_prop is not None and hasattr(dur_prop, "dt"):
                            end_local = start_local + dur_prop.dt
                        elif is_all_day:
                            end_local = start_local + timedelta(days=1)
                        else:
                            end_local = start_local

                    categories = _extract_categories(comp)
                    color = _resolve_event_color(cal_name, categories, self.config)
                    uid = _extract_text(comp, "UID") or f"{ics_file.name}:{start_local.isoformat()}"
                    summary = _extract_text(comp, "SUMMARY") or "(Untitled)"
                    location = _extract_text(comp, "LOCATION")
                    description = _extract_text(comp, "DESCRIPTION")

                    events.append(
                        CalendarEvent(
                            uid=uid,
                            summary=summary,
                            calendar=cal_name,
                            color=color,
                            start=start_local,
                            end=end_local,
                            all_day=is_all_day,
                            location=location,
                            description=description,
                            categories=categories,
                        )
                    )

        # Prune removed files from cache
        for cached_path in list(self._cal_cache):
            if cached_path not in seen_paths:
                self._cal_cache.pop(cached_path, None)

        events.sort(key=lambda ev: (ev.start, not ev.all_day, ev.summary.lower(), ev.calendar.lower()))
        return True, cal_colors, events

    def build_snapshot(
        self,
        *,
        now: datetime | None = None,
        week_offset: int = 0,
        scroll_center_offset: int = 0,
        weeks_before: int = 12,
        weeks_after: int = 24,
    ) -> CalendarSnapshot:
        """Build complete snapshot for preview (current + next) and scrollable grid + upcoming."""
        cur_now = now.astimezone(_local_tz()) if now is not None else datetime.now().astimezone()
        today = cur_now.date()
        win_start, win_end = four_week_bounds(today, week_offset)
        scroll_base = week_monday_for(today) + timedelta(weeks=scroll_center_offset)
        scroll_start = scroll_base - timedelta(weeks=max(1, weeks_before))
        scroll_end = scroll_base + timedelta(weeks=max(2, weeks_after), days=6)

        upcoming_end = today + timedelta(days=max(1, self.config.upcoming_days))
        query_start = min(win_start, scroll_start, today)
        query_end = max(win_end, scroll_end, upcoming_end)

        exists, cal_colors, all_events = self.query_events(query_start, query_end)

        current_events: list[CalendarEvent] = []
        next_event: CalendarEvent | None = None
        upcoming: list[CalendarEvent] = []

        for ev in all_events:
            if ev.is_active_at(cur_now):
                current_events.append(ev)
                upcoming.append(ev)
            elif ev.start > cur_now:
                if next_event is None:
                    next_event = ev
                if ev.start.date() <= upcoming_end:
                    upcoming.append(ev)

        by_date: dict[date, list[CalendarEvent]] = {}
        day_cursor = query_start
        while day_cursor <= query_end:
            by_date[day_cursor] = []
            day_cursor += timedelta(days=1)

        for ev in all_events:
            ev_start_d = max(query_start, ev.start.date())
            ev_end_d = min(query_end, ev.end.date())
            day_cursor = ev_start_d
            while day_cursor <= ev_end_d:
                if ev.spans_date(day_cursor):
                    by_date[day_cursor].append(ev)
                day_cursor += timedelta(days=1)

        limit = max(1, self.config.upcoming_limit)
        return CalendarSnapshot(
            now=cur_now,
            week_offset=week_offset,
            window_start=win_start,
            window_end=win_end,
            scroll_start=scroll_start,
            scroll_end=scroll_end,
            current_events=tuple(current_events),
            next_event=next_event,
            upcoming_events=tuple(upcoming[:limit]),
            events_by_date={d: tuple(evs) for d, evs in by_date.items()},
            calendar_colors=cal_colors,
            directory_exists=exists,
        )


class CalendarProvider:
    """Watches `~/.calendar` for changes and notifies listeners with updated snapshots."""

    def __init__(
        self,
        config: CalendarConfig,
        *,
        on_change: Callable[[CalendarSnapshot], None] | None = None,
    ):
        self.config = config
        self.repo = CalendarRepository(config)
        self._on_change = on_change
        self._week_offset: int = 0
        self._scroll_center_offset: int = 0
        self._weeks_before: int = 12
        self._weeks_after: int = 24
        self._timer_id: int | None = None
        self._debounce_id: int | None = None
        self._monitors: list[Gio.FileMonitor] = []
        self._snapshot: CalendarSnapshot = self.repo.build_snapshot(
            week_offset=0,
            scroll_center_offset=0,
            weeks_before=self._weeks_before,
            weeks_after=self._weeks_after,
        )

    @property
    def week_offset(self) -> int:
        return self._week_offset

    @property
    def scroll_center_offset(self) -> int:
        return self._scroll_center_offset

    def snapshot(self) -> CalendarSnapshot:
        return self._snapshot

    def set_palette(self, palette: dict[str, str]) -> CalendarSnapshot:
        """Update the active theme palette used for token/khal color resolution and refresh."""
        from dataclasses import replace

        new_pal = {str(k).strip().lower(): str(v).strip() for k, v in (palette or {}).items()}
        if new_pal != self.config.palette:
            self.config = replace(self.config, palette=new_pal)
            self.repo.config = self.config
            return self.refresh()
        return self._snapshot

    def set_week_offset(self, offset: int) -> CalendarSnapshot:
        if offset != self._week_offset:
            self._week_offset = offset
        if offset == 0:
            self._scroll_center_offset = 0
        return self.refresh()

    def shift_weeks(self, delta: int) -> CalendarSnapshot:
        return self.set_week_offset(self._week_offset + delta)

    def set_scroll_center(self, center_offset: int) -> CalendarSnapshot:
        self._scroll_center_offset = int(center_offset)
        return self.refresh()

    def shift_scroll_center(self, delta_weeks: int) -> CalendarSnapshot:
        return self.set_scroll_center(self._scroll_center_offset + int(delta_weeks))

    def extend_range(self, *, before: int = 0, after: int = 0) -> CalendarSnapshot:
        self._weeks_before += max(0, int(before))
        self._weeks_after += max(0, int(after))
        return self.refresh()

    def refresh(self) -> CalendarSnapshot:
        self._snapshot = self.repo.build_snapshot(
            week_offset=self._week_offset,
            scroll_center_offset=self._scroll_center_offset,
            weeks_before=self._weeks_before,
            weeks_after=self._weeks_after,
        )
        if self._on_change is not None:
            self._on_change(self._snapshot)
        return self._snapshot

    def _setup_monitors(self) -> None:
        self._clear_monitors()
        root = self.config.resolved_directory()
        if not root.is_dir():
            return
        paths = [root] + [p for _name, p in self.repo.discover_calendar_dirs()[1] if p != root]
        for path in paths:
            try:
                gfile = Gio.File.new_for_path(str(path))
                mon = gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                mon.connect("changed", self._on_fs_changed)
                self._monitors.append(mon)
            except Exception:
                continue

    def _clear_monitors(self) -> None:
        for mon in self._monitors:
            try:
                mon.cancel()
            except Exception:
                pass
        self._monitors.clear()

    def _on_fs_changed(self, *_args) -> None:
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
        self._debounce_id = GLib.timeout_add(250, self._commit_fs_change)

    def _commit_fs_change(self) -> bool:
        self._debounce_id = None
        self._setup_monitors()
        self.refresh()
        return False

    def start(self) -> None:
        self._setup_monitors()
        if self._timer_id is None and self.config.refresh_interval_s > 0:
            self._timer_id = GLib.timeout_add_seconds(
                max(10, int(self.config.refresh_interval_s)),
                self._on_poll_tick,
            )

    def _on_poll_tick(self) -> bool:
        self.refresh()
        return True

    def shutdown(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
            self._debounce_id = None
        self._clear_monitors()
