"""Top-edge Calendar widget module: current/next preview + smooth-scrolling week grid & upcoming events."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.button import Button
from fabric.widgets.scrolledwindow import ScrolledWindow

from ..services.calendar import (
    CalendarEvent,
    CalendarProvider,
    CalendarSnapshot,
    week_monday_for,
)
from .helpers import CenteredButton, CenteredLabel, clear_box, make_label, set_accessible_name
from .module_base import ModePresentation, ModuleContext
from .modules import _enable_native_smooth_scroll
from .shell import EdgeWidgetModule

WEEKDAY_LABELS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


def _parse_hex_rgb(hex_color: str) -> tuple[float, float, float]:
    cleaned = (hex_color or "#408FF4").strip().lstrip("#")
    if len(cleaned) != 6:
        return (0.25, 0.56, 0.96)
    try:
        r = int(cleaned[0:2], 16) / 255.0
        g = int(cleaned[2:4], 16) / 255.0
        b = int(cleaned[4:6], 16) / 255.0
        return (r, g, b)
    except ValueError:
        return (0.25, 0.56, 0.96)


class _ColorDot(Gtk.DrawingArea):
    """Crisp anti-aliased colored dot for preview rows, tags, and legend items."""

    def __init__(self, hex_color: str, *, diameter: int = 8):
        super().__init__()
        self._rgb = _parse_hex_rgb(hex_color)
        self._diameter = max(4, int(diameter))
        self.set_size_request(self._diameter + 2, self._diameter + 2)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cx = alloc.width * 0.5
        cy = alloc.height * 0.5
        rad = min(alloc.width, alloc.height, float(self._diameter)) * 0.5
        cr.set_source_rgb(*self._rgb)
        cr.arc(cx, cy, max(1.5, rad), 0.0, 2.0 * math.pi)
        cr.fill()
        return False


class _ColorAccentBar(Gtk.DrawingArea):
    """Vertical rounded color stripe indicating the event's calendar category."""

    def __init__(self, hex_color: str, *, width: int = 4):
        super().__init__()
        self._rgb = _parse_hex_rgb(hex_color)
        self.set_size_request(width, 18)
        self.set_vexpand(True)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 0 or h <= 0:
            return False
        r = min(w * 0.5, 2.5)
        cr.set_source_rgb(*self._rgb)
        cr.arc(w - r, r, r, -0.5 * math.pi, 0.0)
        cr.arc(w - r, h - r, r, 0.0, 0.5 * math.pi)
        cr.arc(r, h - r, r, 0.5 * math.pi, math.pi)
        cr.arc(r, r, r, math.pi, 1.5 * math.pi)
        cr.close_path()
        cr.fill()
        return False


class CalendarDayButton(Button):
    """Day cell button drawing Cairo indicator dots directly so 100% of its surface is clickable."""

    def __init__(
        self,
        day: date,
        dot_colors: tuple[str, ...],
        *,
        style_classes: list[str],
        on_clicked: Callable[[], None],
    ):
        self._day = day
        self._dot_rgbs: tuple[tuple[float, float, float], ...] = tuple(
            _parse_hex_rgb(c) for c in dot_colors[:4]
        )
        self._num_lbl = CenteredLabel(f"{day.day:02d}", center_vertical=True)
        self._num_lbl.get_style_context().add_class("cal-day-num")
        self._num_lbl.get_style_context().add_class("tabular")
        self._num_lbl.set_margin_bottom(6)
        super().__init__(
            child=self._num_lbl,
            style_classes=style_classes,
            h_align="fill",
            v_align="fill",
            on_clicked=lambda *_: on_clicked(),
        )
        self.set_size_request(30, 30)
        self.set_can_focus(True)
        self.set_focus_on_click(False)

    def set_dot_colors(self, dot_colors: tuple[str, ...]) -> None:
        parsed = tuple(_parse_hex_rgb(c) for c in dot_colors[:4])
        if parsed != self._dot_rgbs:
            self._dot_rgbs = parsed
            self.queue_draw()

    def do_draw(self, cr: cairo.Context) -> bool:
        Button.do_draw(self, cr)
        if not self._dot_rgbs:
            return False
        alloc = self.get_allocation()
        n = len(self._dot_rgbs)
        radius = 2.0
        gap = 2.4
        total_w = n * (2.0 * radius) + max(0, n - 1) * gap
        start_x = (alloc.width - total_w) * 0.5 + radius
        cy = alloc.height - 7.5
        for idx, rgb in enumerate(self._dot_rgbs):
            cx = start_x + idx * (2.0 * radius + gap)
            cr.save()
            cr.set_source_rgb(*rgb)
            cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
            cr.fill()
            cr.restore()
        return False


def format_duration_brief(ev: CalendarEvent) -> str:
    """Format an event's duration concisely (e.g. `1h 30m` or `45m`)."""
    if ev.all_day or ev.end <= ev.start:
        return ""
    mins = int((ev.end - ev.start).total_seconds() // 60)
    if mins <= 0:
        return ""
    if mins < 60:
        return f"{mins}m"
    hrs, rem = divmod(mins, 60)
    if hrs >= 24:
        days, rem_h = divmod(hrs, 24)
        return f"{days}d {rem_h}h" if rem_h else f"{days}d"
    return f"{hrs}h {rem}m" if rem else f"{hrs}h"


def format_event_time_span(
    ev: CalendarEvent,
    *,
    now: datetime,
    include_date: bool = True,
    include_duration: bool = False,
) -> str:
    """Format an event's start/end time concisely with relative day labels."""
    today = now.date()
    ev_date = ev.start.date()
    if ev_date == today:
        day_str = "Today"
    elif ev_date == today + timedelta(days=1):
        day_str = "Tomorrow"
    elif ev_date == today - timedelta(days=1):
        day_str = "Yesterday"
    else:
        day_str = ev.start.strftime("%a, %b %d")

    if ev.all_day:
        time_str = "All day"
    elif ev.end > ev.start and ev.end.date() == ev.start.date():
        time_str = f"{ev.start.strftime('%H:%M')}–{ev.end.strftime('%H:%M')}"
    elif ev.end > ev.start:
        time_str = f"{ev.start.strftime('%H:%M')} → {ev.end.strftime('%b %d %H:%M')}"
    else:
        time_str = ev.start.strftime("%H:%M")

    if include_duration and (dur := format_duration_brief(ev)):
        time_str = f"{time_str} ({dur})"

    if include_date:
        return f"{day_str} • {time_str}"
    return time_str


def format_relative_countdown(ev: CalendarEvent, *, now: datetime) -> str:
    """Short relative offset string for the preview's next event."""
    if ev.all_day:
        if ev.start.date() == now.date():
            return "Today"
        if ev.start.date() == now.date() + timedelta(days=1):
            return "Tomorrow"
        return ev.start.strftime("%a %b %d")
    delta_s = int((ev.start - now).total_seconds())
    if delta_s <= 60:
        return "now"
    if delta_s < 3600:
        return f"in {delta_s // 60}m"
    if delta_s < 86400 and ev.start.date() == now.date():
        hrs = delta_s // 3600
        mins = (delta_s % 3600) // 60
        return f"in {hrs}h {mins}m" if mins else f"in {hrs}h"
    return format_event_time_span(ev, now=now, include_date=True)


def format_window_month_title(win_start: date, win_end: date) -> str:
    """Format the visible 4-week range title cleanly (e.g., `Nov – Dec 2026` or `December 2026`)."""
    if win_start.year == win_end.year:
        if win_start.month == win_end.month:
            return win_start.strftime("%B %Y")
        return f"{win_start.strftime('%b')} – {win_end.strftime('%b %Y')}"
    return f"{win_start.strftime('%b %Y')} – {win_end.strftime('%b %Y')}"


class CalendarPreviewView(Box):
    """Preview view displaying current/next events (enriched inline in header while expanded)."""

    def __init__(self):
        super().__init__(
            name="calendar-preview-root",
            orientation="v",
            spacing=3,
            h_align="fill",
            v_align="center",
        )
        self._sig: tuple | None = None
        self._expanded: bool = False
        self._selected_event: CalendarEvent | None = None
        self._last_snap: CalendarSnapshot | None = None
        self.set_size_request(330, -1)

    def set_expanded(self, expanded: bool, *, selected_event: CalendarEvent | None = None) -> None:
        """Toggle inline header event details when the calendar panel is expanded."""
        exp_flag = bool(expanded)
        sel_ev = selected_event if exp_flag else None
        sel_key = _event_key(sel_ev) if sel_ev is not None else None
        prev_key = _event_key(self._selected_event) if self._selected_event is not None else None
        if exp_flag == self._expanded and sel_key == prev_key:
            return
        self._expanded = exp_flag
        self._selected_event = sel_ev
        if self._last_snap is not None:
            self.refresh(self._last_snap)

    @staticmethod
    def _format_inline_detail(ev: CalendarEvent) -> str:
        parts: list[str] = []
        if ev.all_day:
            parts.append("All day")
        elif dur := format_duration_brief(ev):
            parts.append(dur)
        if ev.location:
            parts.append(f"\uf041 {ev.location}")
        if ev.description:
            parts.append(" ".join(ev.description.split()))
        return " • ".join(parts)

    def _build_event_row(
        self,
        *,
        badge: str | None,
        badge_class: str | None,
        ev: CalendarEvent,
        time_text: str,
        expanded: bool = False,
    ) -> Box:
        row = Box(orientation="h", spacing=6, v_align="center", style_classes=["cal-preview-row"])
        row.add(_ColorDot(ev.color, diameter=8))

        if badge:
            pill = make_label(badge, css_class="state-pill")
            if badge_class:
                pill.get_style_context().add_class(badge_class)
            row.add(pill)

        detail = self._format_inline_detail(ev) if expanded else ""
        if detail:
            title_group = Box(orientation="h", spacing=6, v_align="center", h_expand=True)
            title_group.add(
                make_label(
                    ev.summary,
                    css_class="cal-preview-title",
                    ellipsize=True,
                    max_chars=26,
                )
            )
            title_group.add(
                make_label(
                    detail,
                    css_class="cal-preview-detail",
                    ellipsize=True,
                    max_chars=44,
                    h_expand=True,
                )
            )
            row.add(title_group)

            cal_tag = Box(orientation="h", spacing=4, v_align="center", style_classes=["cal-tag-pill"])
            cal_tag.add(_ColorDot(ev.color, diameter=6))
            cal_tag.add(make_label(ev.calendar, css_class="cal-tag-lbl"))
            row.add(cal_tag)
        else:
            title = make_label(
                ev.summary,
                css_class="cal-preview-title",
                ellipsize=True,
                max_chars=38,
                h_expand=True,
            )
            row.add(title)

        meta = make_label(
            time_text,
            css_class="cal-preview-meta",
            tabular=True,
            ellipsize=True,
            max_chars=28 if expanded else 18,
            xalign=1.0,
        )
        row.add(meta)
        return row

    def refresh(self, snap: CalendarSnapshot) -> bool:
        self._last_snap = snap
        cur_ev = snap.current_events[0] if snap.current_events else None
        extra_cur = max(0, len(snap.current_events) - 1)
        nxt_ev = snap.next_event
        sel_ev = self._selected_event if self._expanded else None
        sel_key = _event_key(sel_ev) if sel_ev is not None else None
        cur_key = _event_key(cur_ev) if cur_ev is not None else None
        nxt_key = _event_key(nxt_ev) if nxt_ev is not None else None
        show_extra_sel = sel_ev is not None and sel_key not in (cur_key, nxt_key)
        sig = (
            snap.now.date(),
            snap.now.hour,
            snap.now.minute,
            self._expanded,
            sel_key,
            (cur_ev.uid, cur_ev.summary, cur_ev.color, cur_ev.start, cur_ev.end, cur_ev.location, cur_ev.description, extra_cur) if cur_ev else None,
            (nxt_ev.uid, nxt_ev.summary, nxt_ev.color, nxt_ev.start, nxt_ev.end, nxt_ev.location, nxt_ev.description) if nxt_ev else None,
        )
        if sig == self._sig:
            return False
        self._sig = sig
        clear_box(self)

        if cur_ev is None and nxt_ev is None and not show_extra_sel:
            header = Box(orientation="h", spacing=6, v_align="center")
            header.add(
                make_label(
                    snap.now.strftime("%a, %b %d"),
                    css_class="panel-title",
                    h_expand=True,
                )
            )
            header.add(make_label("No upcoming events", css_class="panel-muted", xalign=1.0))
            self.add(header)
            self.show_all()
            return True

        if cur_ev is not None:
            span = format_event_time_span(cur_ev, now=snap.now, include_date=False)
            if extra_cur > 0:
                span = f"{span} (+{extra_cur})"
            self.add(
                self._build_event_row(
                    badge="NOW",
                    badge_class="online",
                    ev=cur_ev,
                    time_text=span,
                    expanded=self._expanded,
                )
            )
        elif not show_extra_sel:
            idle_row = Box(orientation="h", spacing=6, v_align="center", style_classes=["cal-preview-row"])
            idle_row.add(make_label(snap.now.strftime("%a, %b %d"), css_class="panel-header", h_expand=True))
            idle_row.add(make_label("Free now", css_class="panel-muted", xalign=1.0))
            self.add(idle_row)

        if nxt_ev is not None:
            meta_txt = (
                format_event_time_span(nxt_ev, now=snap.now, include_date=True)
                if self._expanded
                else format_relative_countdown(nxt_ev, now=snap.now)
            )
            self.add(
                self._build_event_row(
                    badge=None,
                    badge_class=None,
                    ev=nxt_ev,
                    time_text=meta_txt,
                    expanded=self._expanded,
                )
            )

        if show_extra_sel and sel_ev is not None:
            self.add(
                self._build_event_row(
                    badge=None,
                    badge_class=None,
                    ev=sel_ev,
                    time_text=format_event_time_span(sel_ev, now=snap.now, include_date=True),
                    expanded=True,
                )
            )

        self.show_all()
        return True


def _event_key(ev: CalendarEvent) -> tuple[str, datetime, str]:
    """Stable identifier for one event occurrence across rebuilds."""
    return (ev.uid, ev.start, ev.calendar)


class CalendarExpandedView(Box):
    """Expanded calendar panel: smooth-scrolling Monday-start grid on left + upcoming events on right."""

    ROW_HEIGHT_EST = 34
    ROW_SPACING = 3
    COL_SPACING = 3
    VISIBLE_WEEKS = 4

    def __init__(
        self,
        *,
        on_shift_weeks: Callable[[int], None],
        on_reset_today: Callable[[], None],
        on_extend_range: Callable[[int, int], None] | None = None,
        on_layout_changed: Callable[[], None] | None = None,
        on_selection_changed: Callable[[CalendarEvent | None], None] | None = None,
        max_width: int = 626,
        max_height: int = 360,
    ):
        super().__init__(
            name="calendar-expanded-section",
            orientation="h",
            spacing=10,
            h_align="fill",
            v_align="start",
        )
        self._on_shift_weeks = on_shift_weeks
        self._on_reset_today = on_reset_today
        self._on_extend_range = on_extend_range
        self._on_layout_changed = on_layout_changed
        self._on_selection_changed = on_selection_changed
        self._max_width = max(360, int(max_width))
        self._max_height = max(180, int(max_height))
        self._selected_date: date | None = None
        self._focused_date: date | None = None
        self._selected_event_key: tuple[str, datetime, str] | None = None
        self._selected_event: CalendarEvent | None = None
        self._last_snap: CalendarSnapshot | None = None
        self._day_buttons: dict[date, CalendarDayButton] = {}
        self._week_mondays: list[date] = []
        self._default_top_row_idx: int = 0
        self._needs_default_scroll: bool = True
        self._extending_range: bool = False
        self._grid_sig: tuple | None = None
        self._events_sig: tuple | None = None

        # ---- Left Pane: Smooth-scrolling calendar grid ----
        self.grid_pane = Box(
            name="calendar-grid-pane",
            orientation="v",
            spacing=5,
            h_align="start",
            v_align="start",
        )

        self.month_label = make_label(
            "",
            name="calendar-month-title",
            css_class="panel-title",
            h_expand=True,
        )
        self.prev_week_btn = CenteredButton(
            label="‹",
            style_classes=["action-btn", "compact-ctrl"],
            on_clicked=lambda *_: self._scroll_by_weeks(-1),
        )
        self.today_btn = CenteredButton(
            label="Today",
            style_classes=["action-btn", "compact-ctrl"],
            on_clicked=lambda *_: self._handle_today_click(),
        )
        self.next_week_btn = CenteredButton(
            label="›",
            style_classes=["action-btn", "compact-ctrl"],
            on_clicked=lambda *_: self._scroll_by_weeks(1),
        )
        set_accessible_name(self.prev_week_btn, "Previous week")
        set_accessible_name(self.today_btn, "Jump to current week")
        set_accessible_name(self.next_week_btn, "Next week")

        grid_header = Box(
            orientation="h",
            spacing=4,
            v_align="center",
            children=[self.month_label, self.prev_week_btn, self.today_btn, self.next_week_btn],
        )
        self.grid_pane.add(grid_header)

        self._col_size_groups: list[Gtk.SizeGroup] = [
            Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in range(7)
        ]

        self.weekday_grid = Gtk.Grid()
        self.weekday_grid.set_name("calendar-weekday-grid")
        self.weekday_grid.set_column_homogeneous(True)
        self.weekday_grid.set_column_spacing(self.COL_SPACING)
        for idx, wd in enumerate(WEEKDAY_LABELS):
            lbl = make_label(wd, css_class="cal-weekday-lbl", xalign=0.5, h_expand=True)
            lbl.set_hexpand(True)
            lbl.set_halign(Gtk.Align.FILL)
            if idx >= 5:
                lbl.get_style_context().add_class("weekend")
            self._col_size_groups[idx].add_widget(lbl)
            self.weekday_grid.attach(lbl, idx, 0, 1, 1)

        self.weekday_wrap = Box(orientation="h", spacing=0, children=[self.weekday_grid])
        self.weekday_grid.show_all()
        self.grid_pane.add(self.weekday_wrap)

        self.weeks_grid = Gtk.Grid()
        self.weeks_grid.set_name("calendar-weeks-grid")
        self.weeks_grid.set_column_homogeneous(True)
        self.weeks_grid.set_row_homogeneous(True)
        self.weeks_grid.set_column_spacing(self.COL_SPACING)
        self.weeks_grid.set_row_spacing(self.ROW_SPACING)

        four_week_h = self.VISIBLE_WEEKS * self.ROW_HEIGHT_EST + (self.VISIBLE_WEEKS - 1) * self.ROW_SPACING
        self.grid_scroll = ScrolledWindow(
            name="calendar-grid-scroll",
            min_content_size=(260, four_week_h),
            max_content_size=(310, four_week_h),
            style_classes=["fabric-scroll"],
            propagate_width=True,
            propagate_height=False,
            kinetic_scroll=False,
            overlay_scroll=False,
            h_scrollbar_policy="never",
            v_scrollbar_policy="automatic",
            child=self.weeks_grid,
        )
        _enable_native_smooth_scroll(self.grid_scroll, self.weeks_grid)
        vadj = self.grid_scroll.get_vadjustment()
        if vadj is not None:
            vadj.connect("value-changed", self._on_grid_vadj_changed)
        self.grid_pane.add(self.grid_scroll)

        self.legend_box = Box(
            name="calendar-legend-row",
            orientation="h",
            spacing=8,
            h_align="start",
            v_align="center",
        )
        self.legend_box.set_no_show_all(True)
        self.legend_box.hide()
        self.grid_pane.add(self.legend_box)

        self.add(self.grid_pane)

        # ---- Center Vertical Divider ----
        self.pane_divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.pane_divider.set_name("calendar-pane-divider")
        self.pane_divider.show()
        self.add(self.pane_divider)

        # ---- Right Pane: Upcoming (or selected day) Events List ----
        self.events_pane = Box(
            name="calendar-events-pane",
            orientation="v",
            spacing=5,
            h_expand=True,
            v_align="fill",
        )

        self.events_header_label = make_label(
            "Upcoming Events",
            name="calendar-events-title",
            css_class="panel-header",
            h_expand=True,
        )
        self.clear_filter_btn = CenteredButton(
            label="Upcoming",
            style_classes=["action-btn", "compact-ctrl"],
            on_clicked=lambda *_: self.select_date(None),
        )
        self.clear_filter_btn.set_no_show_all(True)
        self.clear_filter_btn.hide()
        set_accessible_name(self.clear_filter_btn, "Show all upcoming events")

        self.events_header = Box(
            orientation="h",
            spacing=6,
            v_align="center",
            children=[self.events_header_label, self.clear_filter_btn],
        )
        self.events_pane.add(self.events_header)

        self.events_list_box = Box(orientation="v", spacing=4)
        self._events_pane_width = self._compute_events_width()
        self.events_scroll = ScrolledWindow(
            name="calendar-events-scroll",
            min_content_size=(self._events_pane_width, 120),
            max_content_size=(self._events_pane_width, 260),
            style_classes=["fabric-scroll"],
            propagate_width=False,
            propagate_height=False,
            kinetic_scroll=False,
            overlay_scroll=False,
            h_scrollbar_policy="never",
            v_scrollbar_policy="automatic",
            child=self.events_list_box,
        )
        self.events_scroll.set_size_request(self._events_pane_width, 160)
        _enable_native_smooth_scroll(self.events_scroll, self.events_list_box)
        self.events_pane.add(self.events_scroll)
        self.add(self.events_pane)

    @property
    def selected_date(self) -> date | None:
        return self._selected_date

    @property
    def focused_date(self) -> date | None:
        return self._focused_date

    @property
    def selected_event(self) -> CalendarEvent | None:
        return self._selected_event

    def _compute_events_width(self) -> int:
        grid_w = max(255, self.grid_pane.get_preferred_width()[1])
        return max(180, self._max_width - grid_w - 22)

    def _sync_events_width(self) -> None:
        ew = self._compute_events_width()
        if ew != self._events_pane_width:
            self._events_pane_width = ew
        # Reset min width before max width to prevent GTK min > max critical assertions.
        self.events_scroll.set_min_content_width(1)
        self.events_scroll.set_max_content_width(ew)
        self.events_scroll.set_min_content_width(ew)

    def _sync_events_height(self, safe_available_h: int | None = None) -> None:
        """Match the right-hand event pane height strictly to the left calendar grid pane."""
        grid_h = max(140, self.grid_pane.get_preferred_height()[1])
        hdr_h = max(16, self.events_header.get_preferred_height()[1]) + 5
        cap = max(80, grid_h - hdr_h)
        if safe_available_h is not None:
            cap = max(80, min(cap, safe_available_h - hdr_h, self._max_height - hdr_h))
        self.events_scroll.set_min_content_height(1)
        self.events_scroll.set_max_content_height(cap)
        self.events_scroll.set_min_content_height(cap)
        self.events_scroll.set_size_request(self._events_pane_width, cap)

    def _sync_weekday_scrollbar_gutter(self) -> None:
        vsb = self.grid_scroll.get_vscrollbar()
        gutter = 0
        if vsb is not None and vsb.get_visible():
            gutter = max(0, vsb.get_preferred_width()[1])
        self.weekday_grid.set_margin_right(gutter)

    def _row_stride(self) -> float:
        total_rows = max(1, len(self._week_mondays))
        _mn, grid_h = self.weeks_grid.get_preferred_height()
        if grid_h <= 10:
            return float(self.ROW_HEIGHT_EST + self.ROW_SPACING)
        return (grid_h + self.ROW_SPACING) / float(total_rows)

    def _sync_grid_viewport_height(self) -> None:
        stride = self._row_stride()
        four_h = max(110, int(round(self.VISIBLE_WEEKS * stride - self.ROW_SPACING)))
        self.grid_scroll.set_min_content_height(1)
        self.grid_scroll.set_max_content_height(four_h)
        self.grid_scroll.set_min_content_height(four_h)
        self._sync_weekday_scrollbar_gutter()
        self._sync_events_width()
        self._sync_events_height()

    def scroll_to_default_week(self) -> None:
        """Scroll so row 0 of viewport is 1 week prior to today (4 weeks total visible)."""
        vadj = self.grid_scroll.get_vadjustment()
        if vadj is None or not self._week_mondays:
            return
        self._sync_grid_viewport_height()
        target_y = max(0.0, self._default_top_row_idx * self._row_stride())
        upper = max(0.0, vadj.get_upper() - vadj.get_page_size())
        vadj.set_value(min(target_y, upper) if upper > 0.0 else target_y)
        self._needs_default_scroll = False
        self._update_visible_week_metadata()

    def scroll_to_date(self, target: date) -> None:
        """Ensure `target`'s week row is visible in the calendar viewport."""
        target_monday = week_monday_for(target)
        if not self._week_mondays:
            return
        if target_monday not in self._week_mondays and self._on_extend_range is not None:
            if target_monday < self._week_mondays[0]:
                delta_w = ((self._week_mondays[0] - target_monday).days // 7) + 4
                self._extending_range = True
                self._on_extend_range(delta_w, 0)
                self._extending_range = False
            elif target_monday > self._week_mondays[-1]:
                delta_w = ((target_monday - self._week_mondays[-1]).days // 7) + 4
                self._extending_range = True
                self._on_extend_range(0, delta_w)
                self._extending_range = False

        if target_monday not in self._week_mondays:
            return
        idx = self._week_mondays.index(target_monday)
        vadj = self.grid_scroll.get_vadjustment()
        if vadj is None:
            return
        stride = self._row_stride()
        cur_top = vadj.get_value()
        page_h = max(stride, vadj.get_page_size())
        row_top = idx * stride
        row_bot = row_top + stride - self.ROW_SPACING
        upper = max(0.0, vadj.get_upper() - page_h)
        if row_top < cur_top:
            vadj.set_value(max(0.0, row_top))
        elif row_bot > cur_top + page_h:
            vadj.set_value(min(upper, max(0.0, row_bot - page_h)) if upper > 0.0 else max(0.0, row_bot - page_h))
        self._update_visible_week_metadata()

    def _scroll_by_weeks(self, delta: int) -> None:
        vadj = self.grid_scroll.get_vadjustment()
        if vadj is None or not self._week_mondays:
            self._on_shift_weeks(delta)
            return
        stride = self._row_stride()
        cur = vadj.get_value()
        upper = max(0.0, vadj.get_upper() - vadj.get_page_size())
        if delta < 0 and cur <= stride * 0.5 and self._on_extend_range is not None:
            self._extending_range = True
            self._on_extend_range(8, 0)
            self._extending_range = False
            vadj.set_value(max(0.0, cur + 8 * stride + delta * stride))
            return
        if delta > 0 and upper > 0.0 and cur >= upper - stride * 0.5 and self._on_extend_range is not None:
            self._extending_range = True
            self._on_extend_range(0, 8)
            self._extending_range = False
            upper = max(0.0, vadj.get_upper() - vadj.get_page_size())
        new_y = max(0.0, min(upper, cur + delta * stride)) if upper > 0.0 else max(0.0, cur + delta * stride)
        vadj.set_value(new_y)
        self._on_shift_weeks(delta)

    def _on_grid_vadj_changed(self, vadj: Gtk.Adjustment) -> None:
        if self._needs_default_scroll and vadj.get_upper() > vadj.get_page_size() > 1:
            GLib.idle_add(self._apply_pending_default_scroll)
            return
        self._update_visible_week_metadata()

    def _apply_pending_default_scroll(self) -> bool:
        if self._needs_default_scroll:
            self.scroll_to_default_week()
        return False

    def _update_visible_week_metadata(self) -> None:
        if not self._week_mondays or self._last_snap is None:
            return
        vadj = self.grid_scroll.get_vadjustment()
        stride = self._row_stride()
        if vadj is not None and stride > 1.0:
            top_idx = max(
                0,
                min(len(self._week_mondays) - self.VISIBLE_WEEKS, int(round(vadj.get_value() / stride))),
            )
        else:
            top_idx = self._default_top_row_idx

        vis_start = self._week_mondays[top_idx]
        vis_end = self._week_mondays[min(len(self._week_mondays) - 1, top_idx + self.VISIBLE_WEEKS - 1)] + timedelta(days=6)
        self.month_label.set_label(format_window_month_title(vis_start, vis_end))
        at_default = top_idx == self._default_top_row_idx and self._selected_date is None
        self.today_btn.set_sensitive(not at_default)

    def focus_first(self) -> None:
        if self._last_snap is not None:
            today = self._last_snap.now.date()
            if btn := self._day_buttons.get(today):
                btn.grab_focus()
                return
        self.today_btn.grab_focus()

    def set_bounds(self, *, max_width: int, max_height: int) -> None:
        self._max_width = max(360, int(max_width))
        self._max_height = max(180, int(max_height))
        self._sync_events_width()
        self._sync_events_height()

    def update_dynamic_height(self, safe_available_h: int) -> None:
        self._sync_grid_viewport_height()
        self._sync_events_height(safe_available_h)

    def _handle_today_click(self) -> None:
        self._selected_date = None
        self._focused_date = None
        self._selected_event_key = None
        self._selected_event = None
        self._needs_default_scroll = True
        self._on_reset_today()
        self.scroll_to_default_week()
        if self._on_selection_changed is not None:
            self._on_selection_changed(None)

    def clear_selection(self) -> None:
        """Reset any filtered day, focused date, or selected event card."""
        changed = (
            self._selected_date is not None
            or self._focused_date is not None
            or self._selected_event_key is not None
        )
        self._selected_date = None
        self._focused_date = None
        self._selected_event_key = None
        self._selected_event = None
        if changed and self._last_snap is not None:
            self.refresh(self._last_snap, force=True)
        if self._on_selection_changed is not None:
            self._on_selection_changed(None)

    def select_event(self, ev: CalendarEvent) -> None:
        """Highlight a single event card, focus its start day on the grid, and show its details in the header."""
        key = _event_key(ev)
        if key == self._selected_event_key:
            self._selected_event_key = None
            self._selected_event = None
            self._focused_date = self._selected_date
        else:
            self._selected_event_key = key
            self._selected_event = ev
            target_day = ev.start.date()
            self._focused_date = target_day
            self.scroll_to_date(target_day)
        if self._last_snap is not None:
            self.refresh(self._last_snap, force=True)
            if self._on_selection_changed is not None:
                self._on_selection_changed(self._selected_event)
            if self._on_layout_changed is not None:
                self._on_layout_changed()

    def focus_event_date(self, day: date) -> None:
        """Select a date on the calendar grid and scroll to reveal its week."""
        self._focused_date = day
        self.scroll_to_date(day)
        if self._last_snap is not None:
            self.refresh(self._last_snap, force=True)
            if self._on_layout_changed is not None:
                self._on_layout_changed()

    def select_date(self, day: date | None) -> None:
        if day == self._selected_date:
            self._selected_date = None
            self._focused_date = None
        else:
            self._selected_date = day
            self._focused_date = day
        self._selected_event_key = None
        self._selected_event = None
        if self._last_snap is not None:
            self.refresh(self._last_snap, force=True)
            if self._on_selection_changed is not None:
                self._on_selection_changed(None)
            if self._on_layout_changed is not None:
                self._on_layout_changed()

    def _rebuild_grid(self, snap: CalendarSnapshot) -> None:
        today = snap.now.date()
        default_top_monday = week_monday_for(today) - timedelta(weeks=1)
        focal_month = (default_top_monday + timedelta(days=10)).month

        week_mondays: list[date] = []
        cursor = snap.scroll_start
        while cursor <= snap.scroll_end:
            week_mondays.append(cursor)
            cursor += timedelta(days=7)

        self._week_mondays = week_mondays
        try:
            self._default_top_row_idx = week_mondays.index(default_top_monday)
        except ValueError:
            self._default_top_row_idx = 0

        grid_sig = (
            snap.scroll_start,
            snap.scroll_end,
            today,
            self._focused_date,
            tuple(
                (
                    d,
                    tuple(dict.fromkeys(ev.color for ev in snap.events_by_date.get(d, ()))),
                )
                for m in week_mondays
                for d in (m + timedelta(days=i) for i in range(7))
            ),
            tuple(sorted(snap.calendar_colors.items())),
        )
        if grid_sig == self._grid_sig:
            self._update_visible_week_metadata()
            return

        structure_same = (
            self._grid_sig is not None
            and self._grid_sig[0] == snap.scroll_start
            and self._grid_sig[1] == snap.scroll_end
            and self._grid_sig[2] == today
        )
        self._grid_sig = grid_sig

        if structure_same and len(self._day_buttons) == len(week_mondays) * 7:
            for d, btn in self._day_buttons.items():
                day_events = snap.events_by_date.get(d, ())
                dot_colors = tuple(dict.fromkeys(ev.color for ev in day_events))
                btn.set_dot_colors(dot_colors)
                ctx = btn.get_style_context()
                ctx.remove_class("selected")
                ctx.remove_class("has-events")
                if d == self._focused_date:
                    ctx.add_class("selected")
                if dot_colors:
                    ctx.add_class("has-events")
            self._update_visible_week_metadata()
            return

        clear_box(self.weeks_grid)
        self._day_buttons.clear()

        for week_idx, monday in enumerate(week_mondays):
            for day_idx in range(7):
                cur_date = monday + timedelta(days=day_idx)
                day_events = snap.events_by_date.get(cur_date, ())
                dot_colors = tuple(dict.fromkeys(ev.color for ev in day_events))

                classes = ["cal-day-btn"]
                if cur_date == today:
                    classes.append("today")
                if cur_date == self._focused_date:
                    classes.append("selected")
                if cur_date.month != focal_month:
                    classes.append("outside-month")
                if cur_date.weekday() >= 5:
                    classes.append("weekend")
                if dot_colors:
                    classes.append("has-events")

                btn = CalendarDayButton(
                    cur_date,
                    dot_colors,
                    style_classes=classes,
                    on_clicked=lambda d=cur_date: self.select_date(d),
                )
                ev_count = len(day_events)
                tip = f"{cur_date.strftime('%A, %b %d, %Y')}"
                if ev_count:
                    tip += f" ({ev_count} event{'s' if ev_count != 1 else ''})"
                btn.set_tooltip_text(tip)
                set_accessible_name(btn, tip)

                self._col_size_groups[day_idx].add_widget(btn)
                self._day_buttons[cur_date] = btn
                self.weeks_grid.attach(btn, day_idx, week_idx, 1, 1)

        self.weeks_grid.show_all()

        clear_box(self.legend_box)
        if snap.calendar_colors:
            for cal_name, hex_col in sorted(snap.calendar_colors.items(), key=lambda kv: kv[0].lower()):
                item = Box(orientation="h", spacing=4, v_align="center")
                item.add(_ColorDot(hex_col, diameter=7))
                item.add(make_label(cal_name, css_class="cal-legend-lbl"))
                self.legend_box.add(item)
            self.legend_box.show_all()
        else:
            self.legend_box.hide()

        self._sync_grid_viewport_height()
        if self._needs_default_scroll and not self._extending_range:
            GLib.idle_add(self._apply_pending_default_scroll)
        self._update_visible_week_metadata()

    def _build_event_card(self, ev: CalendarEvent, *, now: datetime, show_date: bool) -> Button:
        is_selected = _event_key(ev) == self._selected_event_key

        inner = Box(
            orientation="h",
            spacing=8,
            v_align="fill",
            h_expand=True,
        )
        inner.add(_ColorAccentBar(ev.color, width=4))

        body = Box(orientation="v", spacing=2, h_expand=True)
        top_row = Box(orientation="h", spacing=6, v_align="center")
        top_row.add(
            make_label(
                ev.summary,
                css_class="cal-event-summary",
                ellipsize=True,
                max_chars=36,
                h_expand=True,
            )
        )
        if ev.is_active_at(now):
            now_pill = make_label("NOW", css_class="state-pill")
            now_pill.get_style_context().add_class("online")
            top_row.add(now_pill)

        cal_tag = Box(orientation="h", spacing=4, v_align="center", style_classes=["cal-tag-pill"])
        cal_tag.add(_ColorDot(ev.color, diameter=6))
        cal_tag.add(make_label(ev.calendar, css_class="cal-tag-lbl"))
        top_row.add(cal_tag)
        body.add(top_row)

        meta_parts = [
            format_event_time_span(ev, now=now, include_date=show_date, include_duration=True)
        ]
        if ev.location:
            meta_parts.append(f"\uf041 {ev.location}")
        body.add(
            make_label(
                " • ".join(meta_parts),
                css_class="cal-event-meta",
                tabular=True,
                ellipsize=True,
                max_chars=46,
            )
        )
        inner.add(body)

        classes = ["cal-event-card", "cal-event-btn"]
        if is_selected:
            classes.append("focused")
        card_btn = Button(
            child=inner,
            style_classes=classes,
            h_align="fill",
            on_clicked=lambda *_, event_obj=ev: self.select_event(event_obj),
        )
        card_btn.set_can_focus(False)
        card_btn.set_focus_on_click(False)
        set_accessible_name(card_btn, f"Focus {ev.summary} on {ev.start.strftime('%b %d')}")
        return card_btn

    def _rebuild_events_list(self, snap: CalendarSnapshot) -> None:
        if self._selected_date is not None:
            events = snap.events_by_date.get(self._selected_date, ())
            self.events_header_label.set_label(self._selected_date.strftime("%a, %b %d"))
            self.clear_filter_btn.show()
            show_date = False
            empty_msg = "No events on this day"
        else:
            events = snap.upcoming_events
            self.events_header_label.set_label("Upcoming Events")
            self.clear_filter_btn.hide()
            show_date = True
            empty_msg = (
                "Calendar directory not found"
                if not snap.directory_exists
                else "No upcoming events"
            )

        events_sig = (
            self._selected_date,
            self._selected_event_key,
            snap.now.date(),
            snap.now.hour,
            snap.now.minute,
            snap.directory_exists,
            tuple(
                (
                    ev.uid,
                    ev.summary,
                    ev.calendar,
                    ev.color,
                    ev.start,
                    ev.end,
                    ev.location,
                    ev.description,
                    ev.is_active_at(snap.now),
                )
                for ev in events
            ),
        )
        if events_sig == self._events_sig:
            return
        self._events_sig = events_sig

        vadj = self.events_scroll.get_vadjustment()
        saved_y = vadj.get_value() if vadj is not None else 0.0

        clear_box(self.events_list_box)
        if not events:
            self.events_list_box.add(make_label(empty_msg, css_class="panel-muted", xalign=0.0))
        else:
            for ev in events:
                self.events_list_box.add(
                    self._build_event_card(ev, now=snap.now, show_date=show_date)
                )
        self.events_list_box.show_all()

        if vadj is not None and saved_y > 0.0:
            def _restore_events_scroll() -> bool:
                upper = max(0.0, vadj.get_upper() - vadj.get_page_size())
                vadj.set_value(min(saved_y, upper))
                return False

            GLib.idle_add(_restore_events_scroll)

    def refresh(self, snap: CalendarSnapshot, *, force: bool = False) -> bool:
        self._last_snap = snap
        if force:
            self._grid_sig = None
            self._events_sig = None
        prev_grid = self._grid_sig
        prev_ev = self._events_sig
        self._rebuild_grid(snap)
        self._rebuild_events_list(snap)
        return force or (self._grid_sig != prev_grid) or (self._events_sig != prev_ev)


class CalendarModule(EdgeWidgetModule):
    """Modular Calendar widget populating the shared IslandModuleWindow."""

    module_id = "calendar"
    expandable = True
    expand_below_preview = True

    def __init__(self):
        self._ctx: ModuleContext | None = None
        self.provider: CalendarProvider | None = None
        self.preview_view: CalendarPreviewView | None = None
        self.expanded_view: CalendarExpandedView | None = None

    def _on_calendar_changed(self, snap: CalendarSnapshot) -> None:
        changed = False
        if self.preview_view is not None:
            changed = self.preview_view.refresh(snap) or changed
        if self.expanded_view is not None:
            changed = self.expanded_view.refresh(snap) or changed
        if changed and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def _on_shift_weeks(self, delta: int) -> None:
        if self.provider is not None:
            self.provider.shift_weeks(delta)

    def _on_reset_today(self) -> None:
        if self.provider is not None:
            self.provider.set_week_offset(0)

    def _on_extend_range(self, before: int, after: int) -> None:
        if self.provider is not None:
            self.provider.extend_range(before=before, after=after)

    def build_preview(self, ctx: ModuleContext) -> CalendarPreviewView:
        self._ctx = ctx
        self.provider = CalendarProvider(
            ctx.config.calendar,
            on_change=self._on_calendar_changed,
        )
        self.preview_view = CalendarPreviewView()
        self.preview_view.refresh(self.provider.snapshot())
        self.provider.start()
        return self.preview_view

    def build_expanded(self, ctx: ModuleContext) -> CalendarExpandedView:
        self._ctx = ctx
        tc = ctx.tab_config
        cfg = ctx.config
        self.expanded_view = CalendarExpandedView(
            on_shift_weeks=self._on_shift_weeks,
            on_reset_today=self._on_reset_today,
            on_extend_range=self._on_extend_range,
            on_layout_changed=ctx.schedule_size_sync,
            on_selection_changed=self._on_selection_changed,
            max_width=tc.max_expanded_width - 2 * (cfg.expanded_shell_padding_x + cfg.border_width),
            max_height=max(180, tc.max_expanded_height - 90),
        )
        if self.provider is not None:
            self.expanded_view.refresh(self.provider.snapshot())
        return self.expanded_view

    def _on_selection_changed(self, selected_event: CalendarEvent | None) -> None:
        if self.preview_view is not None:
            self.preview_view.set_expanded(True, selected_event=selected_event)

    def describe_snapshot(self, snapshot: Any, prev_mode: str | None) -> ModePresentation:
        pres = super().describe_snapshot(snapshot, prev_mode)
        mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
        if self.preview_view is not None:
            sel_ev = (
                self.expanded_view.selected_event
                if (mode_val == "expanded" and self.expanded_view is not None)
                else None
            )
            self.preview_view.set_expanded(mode_val == "expanded", selected_event=sel_ev)
        return ModePresentation(
            stack_child=pres.stack_child,
            expanded=pres.expanded,
            style_classes=pres.style_classes,
            bottom_radius=pres.bottom_radius,
            border_width=pres.border_width,
            padding=pres.padding,
            top_click_above_child=True,
            keyboard_mode=pres.keyboard_mode,
            enable_1s_tick=(mode_val != "bump"),
            clear_focus=pres.clear_focus,
        )

    def get_scroll_widget(self) -> Gtk.ScrolledWindow | None:
        return self.expanded_view.events_scroll if self.expanded_view is not None else None

    def on_before_preview(self) -> None:
        if self.provider is not None:
            self.provider.refresh()

    def on_before_expand(self) -> None:
        if self.provider is not None:
            self.provider.refresh()
        if self.expanded_view is not None:
            self.expanded_view._needs_default_scroll = True
            GLib.idle_add(self.expanded_view._apply_pending_default_scroll)

    def on_collapse_to_bump(self) -> None:
        if self.expanded_view is not None:
            self.expanded_view.clear_selection()
            self.expanded_view._needs_default_scroll = True
        if self.provider is not None and self.provider.week_offset != 0:
            self.provider.set_week_offset(0)

    def on_focus_first(self) -> None:
        if self.expanded_view is not None:
            self.expanded_view.focus_first()

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if self.expanded_view is not None:
            self.expanded_view.update_dynamic_height(safe_available_h)

    def on_apply_constraints(self, safe_max_w: int, safe_max_h: int) -> None:
        if self.expanded_view is not None and self._ctx is not None:
            cfg = self._ctx.config
            inner_w = max(360, safe_max_w - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))
            inner_h = max(180, safe_max_h - 90)
            self.expanded_view.set_bounds(max_width=inner_w, max_height=inner_h)

    def on_tick_1s(self) -> None:
        if self.provider is not None and self.preview_view is not None:
            snap = self.provider.snapshot()
            now = datetime.now().astimezone()
            if (now.year, now.month, now.day, now.hour, now.minute) != (
                snap.now.year,
                snap.now.month,
                snap.now.day,
                snap.now.hour,
                snap.now.minute,
            ):
                self.provider.refresh()

    def shutdown(self) -> None:
        if self.provider is not None:
            self.provider.shutdown()
