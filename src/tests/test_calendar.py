"""Tests for CalendarRepository, khal color resolution, 4-week grid, scrolling, and CalendarModule UI."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from src.config import EdgeTabConfig, IslandConfig
from src.services.calendar import (
    CalendarConfig,
    CalendarRepository,
    four_week_bounds,
    resolve_calendar_color,
    week_monday_for,
)


def _require_gtk(testcase: unittest.TestCase):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    if not Gtk.init_check()[0]:
        testcase.skipTest("GTK display not available in sandbox")
    return Gtk


def _ics_wrap(body: str) -> str:
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Fabric//Test//EN",
            body,
            "END:VCALENDAR",
            "",
        ]
    )


class CalendarServiceTests(unittest.TestCase):
    def test_khal_color_resolution_and_theme_palette(self):
        palette = {
            "base01": "A01A40",
            "base02": "4C9344",
            "base04": "408FF4",
            "base05": "6352BF",
        }
        self.assertEqual(resolve_calendar_color("dark green", palette=palette), "#4C9344")
        self.assertEqual(resolve_calendar_color("dark blue", palette=palette), "#408FF4")
        self.assertEqual(resolve_calendar_color("dark red", palette=palette), "#A01A40")
        self.assertEqual(resolve_calendar_color("dark magenta", palette=palette), "#6352BF")
        self.assertEqual(resolve_calendar_color("#12ab34", palette=palette), "#12AB34")
        self.assertEqual(resolve_calendar_color("base02", palette=palette), "#4C9344")

    def test_four_week_monday_bounds_and_scroll_offsets(self):
        # 2026-12-02 is a Wednesday; Monday of that week is 2026-11-30
        wed = date(2026, 12, 2)
        self.assertEqual(week_monday_for(wed), date(2026, 11, 30))
        start, end = four_week_bounds(wed, week_offset=0)
        # 1 week prior = 2026-11-23; 2 weeks into future = Sunday 2026-12-20
        self.assertEqual(start, date(2026, 11, 23))
        self.assertEqual(end, date(2026, 12, 20))
        self.assertEqual(start.weekday(), 0)
        self.assertEqual(end.weekday(), 6)
        self.assertEqual((end - start).days, 27)

        start_next, end_next = four_week_bounds(wed, week_offset=1)
        self.assertEqual(start_next, date(2026, 11, 30))
        self.assertEqual(end_next, date(2026, 12, 27))

    def test_directory_discovery_hidden_dirs_recurrence_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            personal = root / "personal"
            work = root / "work"
            archive = root / ".archive"
            personal.mkdir()
            work.mkdir()
            archive.mkdir()

            now = datetime(2026, 11, 30, 10, 30).astimezone()
            # Active right now (10:00 - 11:00) in work
            (work / "standup.ics").write_text(
                _ics_wrap(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            "UID:standup-1",
                            "SUMMARY:Team Standup",
                            "DTSTART:20261130T100000",
                            "DTEND:20261130T110000",
                            "RRULE:FREQ=WEEKLY;COUNT=4",
                            "LOCATION:Room 2",
                            "END:VEVENT",
                        ]
                    )
                ),
                encoding="utf-8",
            )
            # Next event later today (13:00 - 14:00) in personal
            (personal / "dentist.ics").write_text(
                _ics_wrap(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            "UID:dentist-1",
                            "SUMMARY:Dentist",
                            "DTSTART:20261130T130000",
                            "DTEND:20261130T140000",
                            "END:VEVENT",
                        ]
                    )
                ),
                encoding="utf-8",
            )
            # Hidden .archive event should be ignored by default
            (archive / "old.ics").write_text(
                _ics_wrap(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            "UID:arch-1",
                            "SUMMARY:Archived Meeting",
                            "DTSTART:20261130T120000",
                            "DTEND:20261130T123000",
                            "END:VEVENT",
                        ]
                    )
                ),
                encoding="utf-8",
            )

            cfg = CalendarConfig(
                directory=str(root),
                ignore_hidden_dirs=True,
                category_colors={"personal": "dark green", "work": "dark blue"},
                palette={"base02": "4C9344", "base04": "408FF4"},
            )
            repo = CalendarRepository(cfg)
            snap = repo.build_snapshot(now=now, week_offset=0)

            self.assertTrue(snap.directory_exists)
            self.assertEqual(sorted(snap.calendar_colors.keys()), ["personal", "work"])
            self.assertEqual(snap.calendar_colors["personal"], "#4C9344")
            self.assertEqual(snap.calendar_colors["work"], "#408FF4")

            self.assertEqual([e.summary for e in snap.current_events], ["Team Standup"])
            self.assertIsNotNone(snap.next_event)
            assert snap.next_event is not None
            self.assertEqual(snap.next_event.summary, "Dentist")

            # Hidden .archive is excluded, while weekly recurrence populates future Mondays
            summaries = [e.summary for e in snap.upcoming_events]
            self.assertNotIn("Archived Meeting", summaries)
            self.assertIn("Dentist", summaries)
            self.assertEqual(len(snap.events_by_date[date(2026, 12, 7)]), 1)
            self.assertEqual(snap.events_by_date[date(2026, 12, 7)][0].summary, "Team Standup")

            # Including hidden dirs exposes .archive
            cfg_inc = CalendarConfig(directory=str(root), ignore_hidden_dirs=False)
            snap_inc = CalendarRepository(cfg_inc).build_snapshot(now=now, week_offset=0)
            self.assertIn(".archive", snap_inc.calendar_colors)
            self.assertIn("Archived Meeting", [e.summary for e in snap_inc.upcoming_events])


class CalendarUiTests(unittest.TestCase):
    def test_calendar_preview_expanded_day_filter_and_scroll(self):
        _require_gtk(self)
        from gi.repository import Gtk
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.calendar_tab import CalendarDayButton, CalendarModule
        from src.ui.shell import IslandModuleWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            personal = root / "personal"
            work = root / "work"
            personal.mkdir()
            work.mkdir()

            today = datetime.now().astimezone().date()
            tomorrow = today + timedelta(days=1)
            (personal / "today.ics").write_text(
                _ics_wrap(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            "UID:ev-today",
                            "SUMMARY:Personal Errand",
                            f"DTSTART;VALUE=DATE:{today.strftime('%Y%m%d')}",
                            f"DTEND;VALUE=DATE:{(today + timedelta(days=1)).strftime('%Y%m%d')}",
                            "END:VEVENT",
                        ]
                    )
                ),
                encoding="utf-8",
            )
            (work / "tomorrow.ics").write_text(
                _ics_wrap(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            "UID:ev-tom",
                            "SUMMARY:Work Review",
                            f"DTSTART:{tomorrow.strftime('%Y%m%d')}T140000",
                            f"DTEND:{tomorrow.strftime('%Y%m%d')}T150000",
                            "END:VEVENT",
                        ]
                    )
                ),
                encoding="utf-8",
            )

            cal_cfg = CalendarConfig(
                directory=str(root),
                category_colors={"personal": "dark green", "work": "dark blue"},
            )
            tab_cfg = EdgeTabConfig(edge="top", anchor="top right", margin_right=280)
            cfg = IslandConfig(reduced_motion=True, calendar_tab=tab_cfg, calendar=cal_cfg)
            niri = NiriIntegration(start_stream=False)
            mod = CalendarModule()
            win = IslandModuleWindow(module=mod, config=cfg, tab_config=tab_cfg, niri=niri)
            try:
                assert mod.expanded_view is not None
                assert mod.provider is not None

                # Scrollable grid starts on Monday and renders multi-week range with 4 weeks visible by default
                self.assertEqual(min(mod.expanded_view._day_buttons).weekday(), 0)
                self.assertGreaterEqual(len(mod.expanded_view._day_buttons), 28)
                self.assertIsInstance(mod.expanded_view._day_buttons[today], CalendarDayButton)
                # Ensure no DrawingArea child sits inside day buttons (100% surface clickable)
                self.assertFalse(
                    isinstance(mod.expanded_view._day_buttons[today].get_child(), Gtk.DrawingArea)
                )

                # Preview has current/next events and no calendar icon widget
                snap = mod.provider.snapshot()
                self.assertEqual(len(snap.current_events), 1)
                self.assertIsNotNone(snap.next_event)

                # Single-digit dates are always zero-padded to two digits.
                single_digit_day = next(d for d in mod.expanded_view._day_buttons if 1 <= d.day <= 9)
                self.assertEqual(
                    mod.expanded_view._day_buttons[single_digit_day]._num_lbl.get_label(),
                    f"{single_digit_day.day:02d}",
                )
                self.assertTrue(mod.expanded_view.weekday_grid.get_visible())
                self.assertGreater(mod.expanded_view.weekday_grid.get_preferred_height()[1], 0)
                self.assertEqual(mod.expanded_view.weeks_grid.get_halign(), Gtk.Align.START)
                self.assertEqual(mod.expanded_view.weeks_grid.get_valign(), Gtk.Align.START)
                day_btn = mod.expanded_view._day_buttons[today]
                self.assertEqual(day_btn.get_preferred_width()[1], day_btn.get_preferred_height()[1])

                # Clicking tomorrow filters right-hand event list to tomorrow only
                mod.expanded_view._day_buttons[tomorrow].clicked()
                self.assertEqual(mod.expanded_view.selected_date, tomorrow)
                self.assertEqual(mod.expanded_view.events_header_label.get_label(), tomorrow.strftime("%a, %b %d"))
                self.assertEqual(len(mod.expanded_view.events_list_box.get_children()), 1)

                # Clicking tomorrow again clears the filter back to hidden unfiltered header
                mod.expanded_view._day_buttons[tomorrow].clicked()
                self.assertIsNone(mod.expanded_view.selected_date)
                self.assertFalse(mod.expanded_view.events_header.get_visible())

                # Scrolling shifts week_offset forward cleanly while keeping pool size constant (O(1))
                pool_size_before = len(mod.expanded_view._grid_slots)
                self.assertGreater(pool_size_before, 0)
                mod.expanded_view._scroll_by_weeks(1)
                self.assertEqual(mod.provider.week_offset, 1)
                mod.provider.shift_scroll_center(8)
                self.assertEqual(mod.provider.scroll_center_offset, 8)
                self.assertEqual(len(mod.expanded_view._grid_slots), pool_size_before)

                # Opening expanded enters EXPANDED mode cleanly
                win.open_expanded_from_action()
                self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            finally:
                win.shutdown()

    def test_calendar_badges_event_focus_and_width_bounds(self):
        _require_gtk(self)
        from types import SimpleNamespace
        from gi.repository import Gtk
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.calendar_tab import CalendarModule
        from src.ui.shell import IslandModuleWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "work"
            work.mkdir()

            now = datetime.now().astimezone()
            today = now.date()
            target_day = today + timedelta(days=6)
            vevents = [
                "\r\n".join(
                    [
                        "BEGIN:VEVENT",
                        "UID:ev-now",
                        "SUMMARY:Active All-Day Sprint With A Longer Title",
                        f"DTSTART;VALUE=DATE:{today.strftime('%Y%m%d')}",
                        f"DTEND;VALUE=DATE:{(today + timedelta(days=1)).strftime('%Y%m%d')}",
                        "END:VEVENT",
                    ]
                ),
                "\r\n".join(
                    [
                        "BEGIN:VEVENT",
                        "UID:ev-multiday",
                        "SUMMARY:Multi-Day Offsite Summit",
                        "LOCATION:Convention Center Hall B",
                        "DESCRIPTION:Three-day architecture review and team planning workshop.",
                        f"DTSTART;VALUE=DATE:{target_day.strftime('%Y%m%d')}",
                        f"DTEND;VALUE=DATE:{(target_day + timedelta(days=3)).strftime('%Y%m%d')}",
                        "END:VEVENT",
                    ]
                ),
            ]
            for idx in range(12):
                d = target_day if idx == 0 else (today + timedelta(days=1 + idx % 5))
                start_dt = d.strftime("%Y%m%d") + "T100000"
                end_dt = d.strftime("%Y%m%d") + "T120000"
                vevents.append(
                    "\r\n".join(
                        [
                            "BEGIN:VEVENT",
                            f"UID:ev-many-{idx}",
                            f"SUMMARY:Extended Planning Session Number {idx} With Extra Text",
                            "LOCATION:Room 402B Building North",
                            "DESCRIPTION:Detailed quarterly agenda review and calendar layout check.",
                            f"DTSTART:{start_dt}",
                            f"DTEND:{end_dt}",
                            "END:VEVENT",
                        ]
                    )
                )
            (work / "many.ics").write_text(_ics_wrap("\r\n".join(vevents)), encoding="utf-8")

            cal_cfg = CalendarConfig(
                directory=str(root),
                category_colors={"work": "dark blue"},
            )
            tab_cfg = EdgeTabConfig(edge="right", anchor="top right", margin_top=48, bump_width=200, bump_depth=5, max_expanded_width=720)
            cfg = IslandConfig(reduced_motion=True, calendar_tab=tab_cfg, calendar=cal_cfg)
            niri = NiriIntegration(start_stream=False)
            mod = CalendarModule()
            win = IslandModuleWindow(module=mod, config=cfg, tab_config=tab_cfg, niri=niri)
            try:
                assert mod.preview_view is not None
                assert mod.expanded_view is not None

                # Click on the top preview part grabs above child in bump, preview, AND expanded (returns to preview).
                self.assertTrue(
                    mod.describe_snapshot(SimpleNamespace(mode=EdgeTabMode.BUMP), None).top_click_above_child
                )
                self.assertTrue(
                    mod.describe_snapshot(SimpleNamespace(mode=EdgeTabMode.PREVIEW), "bump").top_click_above_child
                )
                self.assertTrue(
                    mod.describe_snapshot(SimpleNamespace(mode=EdgeTabMode.EXPANDED), "preview").top_click_above_child
                )

                # Only current event has "active" green badge; next event has no "NEXT" badge.
                rows = [
                    ch for ch in mod.preview_view.get_children()
                    if ch.get_style_context().has_class("cal-preview-row")
                ]
                self.assertEqual(len(rows), 2)
                pills_by_text: dict[str, Gtk.Widget] = {}
                for row in rows:
                    for ch in row.get_children():
                        if ch.get_style_context().has_class("state-pill"):
                            lbl_text = ch.label.get_label() if hasattr(ch, "label") else (ch.get_label() if isinstance(ch, Gtk.Label) else "")
                            pills_by_text[lbl_text] = ch
                self.assertIn("active", pills_by_text)
                self.assertNotIn("NEXT", pills_by_text)
                self.assertTrue(pills_by_text["active"].get_style_context().has_class("online"))

                # Left and right columns match height (widget adheres strictly to calendar grid height).
                self.assertEqual(
                    mod.expanded_view.events_pane.get_preferred_height()[1],
                    mod.expanded_view.grid_pane.get_preferred_height()[1],
                )
                self.assertEqual(
                    mod.expanded_view.get_preferred_height()[1],
                    mod.expanded_view.grid_pane.get_preferred_height()[1],
                )

                # Event list gets wide viewport without overflowing expanded bounds.
                self.assertGreaterEqual(mod.expanded_view.events_scroll.get_preferred_width()[1], 280)
                _min_w, nat_w = mod.expanded_view.get_preferred_width()
                self.assertLessEqual(nat_w, tab_cfg.max_expanded_width)

                # Clicking the top preview area while EXPANDED sends widget back to PREVIEW.
                win.open_expanded_from_action()
                self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
                self.assertTrue(win._on_top_click(win.top_click_box, SimpleNamespace(button=1)))
                from gi.repository import GLib
                ctx_main = GLib.MainContext.default()
                for _ in range(30):
                    if not ctx_main.iteration(False):
                        break
                self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)

                # Header stays static (never changes when events/dates are clicked); clicking an
                # event focuses its first day without filtering, removes calendar pills, and
                # expands that card live to show full details + description.
                def _walk_labels(w):
                    res = [w.get_label()] if isinstance(w, Gtk.Label) else []
                    if hasattr(w, "get_children"):
                        for ch in w.get_children():
                            res.extend(_walk_labels(ch))
                    return res

                win.open_expanded_from_action()
                header_texts_before = _walk_labels(mod.preview_view)
                self.assertTrue(any("All day" in t for t in header_texts_before))
                self.assertTrue(all(not w.get_style_context().has_class("cal-tag-pill") for w in mod.expanded_view.events_list_box.get_children()))

                from src.ui.elements import UICard
                event_buttons = [
                    ch for ch in mod.expanded_view.events_list_box.get_children()
                    if isinstance(ch, (Gtk.Button, UICard))
                ]
                total_before = len(event_buttons)
                self.assertGreaterEqual(total_before, 3)
                target_btn = next(
                    b for b in event_buttons
                    if "Multi-Day Offsite Summit" in (b.get_accessible().get_name() or "")
                )
                before_h = target_btn.get_preferred_height()[1]
                target_btn._on_click() if isinstance(target_btn, UICard) else target_btn.clicked()

                self.assertEqual(mod.expanded_view.focused_date, target_day)
                self.assertIsNone(mod.expanded_view.selected_date)
                self.assertTrue(mod.expanded_view._day_buttons[target_day].get_style_context().has_class("selected"))
                self.assertFalse(mod.expanded_view._day_buttons[target_day + timedelta(days=1)].get_style_context().has_class("selected"))

                after_buttons = [
                    ch for ch in mod.expanded_view.events_list_box.get_children()
                    if isinstance(ch, (Gtk.Button, UICard))
                ]
                self.assertEqual(len(after_buttons), total_before)
                focused_buttons = [
                    b for b in after_buttons if b.get_style_context().has_class("focused")
                ]
                self.assertEqual(len(focused_buttons), 1)
                self.assertIn("Multi-Day Offsite Summit", focused_buttons[0].get_accessible().get_name() or "")
                after_h = focused_buttons[0].get_preferred_height()[1]
                self.assertGreater(after_h, before_h)
                focused_labels = _walk_labels(focused_buttons[0])
                self.assertTrue(any("Convention Center Hall B" in s for s in focused_labels))
                self.assertTrue(any("Three-day architecture review" in s for s in focused_labels))

                expanded_header_labels = _walk_labels(mod.preview_view)
                self.assertEqual(expanded_header_labels, header_texts_before)
            finally:
                win.shutdown()


if __name__ == "__main__":
    unittest.main()
