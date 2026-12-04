"""Tests for IslandStateMachine bump, compact idle timeout, multi-notification popup, expand, and bar restore."""

from __future__ import annotations

import unittest

from src.config import EventDurations, IslandConfig
from src.state import (
    EdgeTabMode,
    EdgeTabStateMachine,
    IslandMode,
    IslandStateMachine,
    TabCoordinator,
    TimerScheduler,
)


class FakeScheduler(TimerScheduler):
    def __init__(self):
        self._next_id = 1
        self.timers: dict[int, tuple[float, object]] = {}

    def schedule(self, delay_seconds: float, callback):
        tid = self._next_id
        self._next_id += 1
        self.timers[tid] = (delay_seconds, callback)
        return tid

    def cancel(self, timer_id: int) -> None:
        self.timers.pop(timer_id, None)

    def fire(self, timer_id: int) -> None:
        if timer_id in self.timers:
            _, cb = self.timers.pop(timer_id)
            cb()


class StateMachineTests(unittest.TestCase):
    def setUp(self):
        self.sched = FakeScheduler()
        self.focus_captured = 0
        self.focus_restored = 0
        self.cfg = IslandConfig(
            durations=EventDurations(notification=5.0, volume=1.5, brightness=1.5, compact_idle_ms=5000),
            max_popup_notifications=3,
        )
        self.sm = IslandStateMachine(
            config=self.cfg,
            scheduler=self.sched,
            on_capture_focus=lambda: setattr(self, "focus_captured", self.focus_captured + 1),
            on_restore_focus=lambda: setattr(self, "focus_restored", self.focus_restored + 1),
        )

    def test_starts_as_bump_and_toggle_and_compact_idle_shrinks_back(self):
        self.assertEqual(self.sm.mode, IslandMode.BUMP)
        self.sm.toggle()
        self.assertEqual(self.sm.mode, IslandMode.COMPACT)
        self.assertEqual(self.focus_captured, 1)

        # Idle 5s in compact shrinks back to bump and restores focus
        tid, (delay, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay, 5.0)
        self.sched.fire(tid)
        self.assertEqual(self.sm.mode, IslandMode.BUMP)
        self.assertEqual(self.focus_restored, 1)

    def test_hover_bump_shows_compact_only_and_click_expands_and_returns(self):
        self.sm.set_hovered(True)
        self.assertEqual(self.sm.mode, IslandMode.COMPACT)
        # Never auto-expands on hover
        self.assertEqual(len(self.sched.timers), 0)

        # Clicking time pill expands into full menu
        self.sm.click_time_pill()
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        # Clicking time in expanded returns to compact; unhovering collapses immediately back to bump
        self.sm.click_time_pill()
        self.assertEqual(self.sm.mode, IslandMode.COMPACT)
        self.sm.set_hovered(False)
        self.assertEqual(self.sm.mode, IslandMode.BUMP)
        self.assertEqual(len(self.sched.timers), 0)

    def test_second_keybind_toggles_expand_and_music_shows_non_expanded_popup(self):
        self.sm.trigger_event("music", {"state": object()})
        self.assertEqual(self.sm.mode, IslandMode.MUSIC_POPUP)
        tid, (delay, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay, 3.0)
        self.sched.fire(tid)
        self.assertEqual(self.sm.mode, IslandMode.BUMP)

        # Clicking music popup expands into full menu; notifications/bar never get clobbered
        self.sm.trigger_event("music", {"state": object()})
        self.assertEqual(self.sm.mode, IslandMode.MUSIC_POPUP)
        self.sm.expand_from_music()
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        # Subsequent music updates while expanded never disrupt expanded mode
        self.sm.trigger_event("music", {"state": object()})
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        self.sm.toggle_expand()
        self.assertEqual(self.sm.mode, IslandMode.BUMP)
        self.assertEqual(self.focus_restored, 1)

        # Escape does NOT close expanded when unfocused; only closes when focused
        self.sm.toggle_expand()
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)
        self.assertFalse(self.sm.focused)
        self.sm.press_escape()
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        self.sm.set_focused(True)
        self.sm.press_escape()
        self.assertEqual(self.sm.mode, IslandMode.BUMP)

    def test_multiple_notifications_in_popup_and_hover_pauses_dismiss_plus_close_popups(self):
        self.sm.trigger_event("notification", {"record": "r1"})
        self.sm.trigger_event("notification", {"record": "r2"})
        self.assertEqual(self.sm.mode, IslandMode.NOTIFICATION_POPUP)
        self.assertEqual(self.sm.popup_records, ["r2", "r1"])
        self.assertEqual(len(self.sched.timers), 1)

        # Hovering any popup (notification, music, bar_only) cancels auto-dismiss until unhovered
        self.sm.set_hovered(True)
        self.assertEqual(len(self.sched.timers), 0)
        self.assertEqual(self.sm.mode, IslandMode.NOTIFICATION_POPUP)
        self.sm.set_hovered(False)
        self.assertEqual(len(self.sched.timers), 1)

        # close_popups() dismisses popup directly back to BUMP
        self.sm.close_popups()
        self.assertEqual(self.sm.mode, IslandMode.BUMP)

        # Clicking notification opens expanded callback/state
        self.sm.trigger_event("notification", {"record": "r3"})
        self.sm.expand_from_notification()
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        # Notification while already expanded does not switch to popup
        self.sm.trigger_event("notification", {"record": "r4"})
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

    def test_volume_brightness_morphs_from_any_state_and_restores_previous_state(self):
        # 1. From BUMP -> BAR_ONLY -> BUMP (hovering pauses timer)
        self.sm.trigger_event("volume", {"percentage": 40, "muted": False})
        self.assertEqual(self.sm.mode, IslandMode.BAR_ONLY)
        tid, (delay, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay, 1.5)
        self.sm.set_hovered(True)
        self.assertEqual(len(self.sched.timers), 0)
        self.sm.set_hovered(False)
        tid, (delay, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay, 1.5)
        self.sched.fire(tid)
        self.assertEqual(self.sm.mode, IslandMode.BUMP)

        # 2. From EXPANDED (while focused and hovered) -> BAR_ONLY; timer waits until unhovered & unfocused
        self.sm.toggle_expand()
        self.sm.set_focused(True)
        self.sm.set_hovered(True)
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)
        self.sm.trigger_event("brightness", {"percentage": 75, "muted": False})
        self.assertEqual(self.sm.mode, IslandMode.BAR_ONLY)
        self.assertEqual(len(self.sched.timers), 0)
        self.sm.set_hovered(False)
        self.sm.set_focused(False)
        tid2, (delay2, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay2, 1.5)
        self.sched.fire(tid2)
        self.assertEqual(self.sm.mode, IslandMode.EXPANDED)

        # 3. From COMPACT -> BAR_ONLY -> COMPACT (with 5s idle timer resumed)
        self.sm.click_time_pill()
        self.assertEqual(self.sm.mode, IslandMode.COMPACT)
        self.sm.trigger_event("volume", {"percentage": 60, "muted": False})
        self.assertEqual(self.sm.mode, IslandMode.BAR_ONLY)
        tid3 = next(iter(self.sched.timers))
        self.sched.fire(tid3)
        self.assertEqual(self.sm.mode, IslandMode.COMPACT)
        tid4, (delay4, _) = next(iter(self.sched.timers.items()))
        self.assertEqual(delay4, 5.0)
        self.sched.fire(tid4)
        self.assertEqual(self.sm.mode, IslandMode.BUMP)


class EdgeTabAndCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.sched = FakeScheduler()
        self.coord = TabCoordinator()
        self.captured = 0
        self.restored = 0

        self.center = IslandStateMachine(
            config=IslandConfig(),
            scheduler=self.sched,
            on_expanded=lambda: self.coord.notify_expanded("center"),
            on_capture_focus=lambda: setattr(self, "captured", self.captured + 1),
            on_restore_focus=lambda: setattr(self, "restored", self.restored + 1),
        )
        self.coord.register("center", self.center)

        self.columns = EdgeTabStateMachine(
            tab_id="columns",
            scheduler=self.sched,
            hover_delay_ms=100,
            leave_delay_ms=200,
            on_expanded=self.coord.notify_expanded,
            on_capture_focus=lambda: setattr(self, "captured", self.captured + 1),
            on_restore_focus=lambda: setattr(self, "restored", self.restored + 1),
        )
        self.coord.register("columns", self.columns)

        self.workspaces = EdgeTabStateMachine(
            tab_id="workspaces",
            scheduler=self.sched,
            hover_delay_ms=100,
            leave_delay_ms=200,
            on_expanded=self.coord.notify_expanded,
            on_capture_focus=lambda: setattr(self, "captured", self.captured + 1),
            on_restore_focus=lambda: setattr(self, "restored", self.restored + 1),
        )
        self.coord.register("workspaces", self.workspaces)

    def test_bump_preview_expanded_and_hover_leave_hysteresis(self):
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)

        # Quick hover & unhover before delay expires does not flicker into PREVIEW
        self.columns.set_hovered(True)
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)
        self.assertEqual(len(self.sched.timers), 1)
        self.columns.set_hovered(False)
        self.assertEqual(len(self.sched.timers), 0)
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)

        # Sustained hover enters PREVIEW after hover_delay
        self.columns.set_hovered(True)
        tid, (delay, _) = next(iter(self.sched.timers.items()))
        self.assertAlmostEqual(delay, 0.1)
        self.sched.fire(tid)
        self.assertEqual(self.columns.mode, EdgeTabMode.PREVIEW)

        # Leaving schedules leave_delay; re-entering cancels collapse
        self.columns.set_hovered(False)
        tid2, (delay2, _) = next(iter(self.sched.timers.items()))
        self.assertAlmostEqual(delay2, 0.2)
        self.columns.set_hovered(True)
        self.assertEqual(len(self.sched.timers), 0)
        self.assertEqual(self.columns.mode, EdgeTabMode.PREVIEW)

        # Leaving again and firing leave timer returns to BUMP
        self.columns.set_hovered(False)
        tid3 = next(iter(self.sched.timers))
        self.sched.fire(tid3)
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)

        # Clicking preview opens EXPANDED and stays open even when unhovered
        self.columns.set_hovered(True)
        self.sched.fire(next(iter(self.sched.timers)))
        self.columns.click_bump_or_preview()
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)
        self.assertEqual(self.captured, 1)
        self.columns.set_hovered(False)
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)

    def test_header_click_collapses_expanded_to_preview_then_follows_hover(self):
        """EXPANDED -> PREVIEW is immediate, then hover alone decides when PREVIEW closes."""
        snapshots = []
        self.columns._on_change = snapshots.append

        self.columns.set_hovered(True)
        self.sched.fire(next(iter(self.sched.timers)))
        self.columns.click_bump_or_preview()
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)
        snapshots.clear()

        # Header click: one synchronous state change, no pending timers, still hovered.
        self.columns.show_preview()
        self.assertEqual(self.columns.mode, EdgeTabMode.PREVIEW)
        self.assertTrue(self.columns.hovered)
        self.assertEqual(len(self.sched.timers), 0)
        self.assertEqual([snap.mode for snap in snapshots], [EdgeTabMode.PREVIEW])

        # Pointer leaves afterwards: PREVIEW closes after the leave delay, not before.
        self.columns.set_hovered(False)
        self.assertEqual(self.columns.mode, EdgeTabMode.PREVIEW)
        self.sched.fire(next(iter(self.sched.timers)))
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)

    def test_hover_resync_after_header_click_closes_preview_when_pointer_is_gone(self):
        """A hover flag left stale by a missed leave event is corrected by set_hovered(False)."""
        self.columns.open_expanded()
        self.columns.hovered = True  # enter seen, leave never delivered
        self.columns.show_preview()
        self.assertEqual(self.columns.mode, EdgeTabMode.PREVIEW)

        self.columns.set_hovered(False)  # what the shell's post-collapse resync does
        self.sched.fire(next(iter(self.sched.timers)))
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)

    def test_escape_outside_click_action_dismiss_and_focus_restoration(self):
        # Escape closes EXPANDED only while focused
        self.columns.toggle()
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)
        self.assertEqual(self.captured, 1)
        self.assertFalse(self.columns.focused)
        self.columns.press_escape()
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)

        self.columns.set_focused(True)
        self.columns.press_escape()
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)
        self.assertEqual(self.restored, 1)

        # Outside click keeps EXPANDED open and clears focus/hover without restoring old focus
        self.columns.toggle()
        self.columns.set_focused(True)
        self.assertEqual(self.captured, 2)
        self.columns.click_outside()
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)
        self.assertFalse(self.columns.focused)
        self.assertEqual(self.restored, 1)

        # Action dismiss (clicking workspace/column) closes WITHOUT restoring old window focus
        self.workspaces.open_expanded()
        self.assertEqual(self.captured, 3)
        self.workspaces.dismiss_after_action()
        self.assertEqual(self.workspaces.mode, EdgeTabMode.BUMP)
        self.assertEqual(self.restored, 1)

    def test_exclusive_expanded_tab_and_center_popups(self):
        layer_top: dict[str, bool] = {}
        self.coord.register_layer_callback("columns", lambda top: layer_top.__setitem__("columns", top))
        self.coord.register_layer_callback("workspaces", lambda top: layer_top.__setitem__("workspaces", top))

        self.columns.open_expanded()
        self.assertEqual(self.coord.active_expanded_tab(), "columns")
        self.assertTrue(layer_top["columns"])

        # Center notification popup and volume OSD do NOT collapse the open expanded tab
        self.center.trigger_event("notification", {"record": "n1"})
        self.assertEqual(self.center.mode, IslandMode.NOTIFICATION_POPUP)
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)

        self.center.trigger_event("volume", {"percentage": 50, "muted": False})
        self.assertEqual(self.center.mode, IslandMode.BAR_ONLY)
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)

        # Opening workspaces collapses columns so only one expanded view is open at once
        self.workspaces.open_expanded()
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)
        self.assertEqual(self.workspaces.mode, EdgeTabMode.EXPANDED)
        self.assertEqual(self.coord.active_expanded_tabs(), ["workspaces"])
        self.assertEqual(self.coord.active_expanded_tab(), "workspaces")
        self.assertTrue(layer_top["workspaces"])
        self.assertFalse(layer_top["columns"])

        # Opening columns again collapses workspaces
        self.columns.open_expanded()
        self.assertEqual(self.workspaces.mode, EdgeTabMode.BUMP)
        self.assertEqual(self.columns.mode, EdgeTabMode.EXPANDED)
        self.assertEqual(self.coord.active_expanded_tab(), "columns")
        self.assertTrue(layer_top["columns"])
        self.assertFalse(layer_top["workspaces"])

        # show_preview from keybind/CLI arms compact_idle_s timer when unhovered
        self.center.close_popups()
        self.workspaces.show_preview(from_user_action=True)
        self.assertEqual(self.workspaces.mode, EdgeTabMode.PREVIEW)
        tid_idle, (delay_idle, _) = next(iter(self.sched.timers.items()))
        self.assertAlmostEqual(delay_idle, self.workspaces.compact_idle_s)
        self.sched.fire(tid_idle)
        self.assertEqual(self.workspaces.mode, EdgeTabMode.BUMP)

        snap = self.coord.status_snapshot()
        self.assertEqual(snap["columns"]["mode"], "expanded")
        self.assertEqual(snap["workspaces"]["mode"], "bump")
        self.assertEqual(snap["center"]["mode"], "bump")

        self.coord.collapse_all()
        self.assertIsNone(self.coord.active_expanded_tab())
        self.assertEqual(self.columns.mode, EdgeTabMode.BUMP)
        self.assertEqual(self.workspaces.mode, EdgeTabMode.BUMP)

    def test_no_preview_tab_opens_expanded_only_on_bump_click(self):
        no_prev = EdgeTabStateMachine(
            tab_id="noprev",
            scheduler=self.sched,
            has_preview=False,
            expandable=True,
        )
        no_prev.set_hovered(True)
        self.assertEqual(no_prev.mode, EdgeTabMode.BUMP)
        no_prev.click_bump_or_preview()
        self.assertEqual(no_prev.mode, EdgeTabMode.EXPANDED)

    def test_non_expandable_tab_toggles_bump_preview_and_dismisses(self):
        non_exp = EdgeTabStateMachine(
            tab_id="cols",
            scheduler=self.sched,
            hover_delay_ms=100,
            leave_delay_ms=200,
            expandable=False,
        )
        non_exp.click_bump_or_preview()
        self.assertEqual(non_exp.mode, EdgeTabMode.PREVIEW)
        # Clicking preview does not transition to EXPANDED
        non_exp.click_bump_or_preview()
        self.assertEqual(non_exp.mode, EdgeTabMode.PREVIEW)
        non_exp.dismiss_after_action()
        self.assertEqual(non_exp.mode, EdgeTabMode.BUMP)
        non_exp.toggle()
        self.assertEqual(non_exp.mode, EdgeTabMode.PREVIEW)
        non_exp.toggle()
        self.assertEqual(non_exp.mode, EdgeTabMode.BUMP)

    def test_hover_revealed_center_compact_hides_immediately_when_unhovered(self):
        self.center.set_hovered(True)
        self.assertEqual(self.center.mode, IslandMode.COMPACT)
        self.assertFalse(self.center.revealed_by_user)
        self.center.set_hovered(False)
        self.assertEqual(self.center.mode, IslandMode.BUMP)

    def test_show_compact_from_expanded_clears_focused_and_arms_idle_timer(self):
        self.center.open_expanded()
        self.center.set_focused(True)
        self.assertEqual(self.center.mode, IslandMode.EXPANDED)
        self.center.show_compact(capture_focus=True)
        self.assertEqual(self.center.mode, IslandMode.COMPACT)
        self.assertFalse(self.center.focused)
        self.assertEqual(len(self.sched.timers), 1)

    def test_five_tier_z_order_priority_hovered_preview_above_focused_expanded(self):
        layers: dict[str, bool] = {}
        svc = EdgeTabStateMachine(tab_id="services", scheduler=self.sched, hover_delay_ms=0, leave_delay_ms=200)
        cal = EdgeTabStateMachine(tab_id="calendar", scheduler=self.sched, hover_delay_ms=0, leave_delay_ms=200)
        self.coord.register("services", svc)
        self.coord.register("calendar", cal)
        for tid in ("columns", "workspaces", "services", "calendar", "center"):
            self.coord.register_layer_callback(tid, lambda top, k=tid: layers.__setitem__(k, top))

        # 1. Normal preview (columns) vs regular expanded (cal) -> expanded wins
        self.columns.show_preview(from_user_action=True)
        cal.open_expanded()
        self.assertEqual(self.coord.prioritized_tabs(), ["calendar", "columns"])
        self.assertTrue(layers["calendar"])
        self.assertFalse(layers["columns"])

        # 2. Expanded panel tier progression (focused > hovered > regular) > normal preview
        cal.set_hovered(True)
        self.assertEqual(self.coord.machine_priority_tier(cal), 3)
        self.assertTrue(layers["calendar"])
        cal.set_focused(True)
        self.assertEqual(self.coord.machine_priority_tier(cal), 4)
        self.assertTrue(layers["calendar"])

        # 3. Hovered preview (columns) beats focused expanded (calendar) and moves on top!
        self.columns.set_hovered(True)
        self.assertEqual(self.coord.prioritized_tabs(), ["columns", "calendar"])
        self.assertTrue(layers["columns"])
        self.assertFalse(layers["calendar"])

        # 4. Unhovering preview returns top layer immediately to focused expanded (calendar)
        self.columns.set_hovered(False)
        self.assertEqual(self.coord.prioritized_tabs()[0], "calendar")
        self.assertTrue(layers["calendar"])
        self.assertFalse(layers["columns"])


if __name__ == "__main__":
    unittest.main()
