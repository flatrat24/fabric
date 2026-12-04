"""Tests for event-driven NiriState reduction, column grouping, and workspace state derivation."""

from __future__ import annotations

import unittest

from unittest.mock import patch

from src.services.niri import NiriIntegration, NiriState, WindowInfo, apply_niri_event


class NiriStateTests(unittest.TestCase):
    def test_initial_snapshots_column_grouping_floating_and_incremental_events(self):
        state = NiriState()
        state, changed = apply_niri_event(
            state,
            {
                "WorkspacesChanged": {
                    "workspaces": [
                        {
                            "id": 10,
                            "idx": 3,
                            "name": "web",
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": False,
                            "is_focused": False,
                            "active_window_id": None,
                        },
                        {
                            "id": 4,
                            "idx": 2,
                            "name": None,
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": True,
                            "is_focused": True,
                            "active_window_id": 20,
                        },
                        {
                            "id": 11,
                            "idx": 1,
                            "name": None,
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": False,
                            "is_focused": False,
                            "active_window_id": 99,
                        },
                    ]
                }
            },
        )
        self.assertTrue(changed)

        state, changed = apply_niri_event(
            state,
            {
                "WindowsChanged": {
                    "windows": [
                        {
                            "id": 21,
                            "title": "Second row",
                            "app_id": "foot",
                            "workspace_id": 4,
                            "is_focused": False,
                            "is_floating": False,
                            "is_urgent": False,
                            "layout": {"pos_in_scrolling_layout": [1, 2]},
                        },
                        {
                            "id": 20,
                            "title": "Top row",
                            "app_id": "librewolf",
                            "workspace_id": 4,
                            "is_focused": True,
                            "is_floating": False,
                            "is_urgent": False,
                            "layout": {"pos_in_scrolling_layout": [1, 1]},
                        },
                        {
                            "id": 22,
                            "title": "Col 2",
                            "app_id": "zathura",
                            "workspace_id": 4,
                            "is_focused": False,
                            "is_floating": False,
                            "is_urgent": True,
                            "layout": {"pos_in_scrolling_layout": [2, 1]},
                        },
                        {
                            "id": 23,
                            "title": "Popup calc",
                            "app_id": "foot",
                            "workspace_id": 4,
                            "is_focused": False,
                            "is_floating": True,
                            "is_urgent": False,
                            "layout": {"pos_in_scrolling_layout": None},
                        },
                    ]
                }
            },
        )
        self.assertTrue(changed)

        cols = state.columns_snapshot()
        self.assertEqual(cols.workspace_id, 4)
        self.assertEqual(cols.output, "eDP-1")
        self.assertEqual([c.index for c in cols.columns], [1, 2])
        self.assertTrue(cols.columns[0].is_multi)
        self.assertEqual([w.id for w in cols.columns[0].windows], [20, 21])
        self.assertTrue(cols.columns[0].is_focused)
        self.assertEqual(cols.columns[0].primary_window_id, 20)
        self.assertFalse(cols.columns[1].is_multi)
        self.assertTrue(cols.columns[1].has_urgent)
        self.assertEqual([w.id for w in cols.floating_windows], [23])

        # Incremental focus, layout, open, close, and unknown event handling
        state, _ = apply_niri_event(state, {"WindowFocusChanged": {"id": 22}})
        cols2 = state.columns_snapshot()
        self.assertFalse(cols2.columns[0].is_focused)
        self.assertTrue(cols2.columns[1].is_focused)

        state, _ = apply_niri_event(
            state,
            {"WindowLayoutsChanged": {"changes": [[21, {"pos_in_scrolling_layout": [3, 1]}]]}},
        )
        cols3 = state.columns_snapshot()
        self.assertEqual([c.index for c in cols3.columns], [1, 2, 3])
        self.assertFalse(cols3.columns[0].is_multi)

        state, _ = apply_niri_event(
            state,
            {
                "WindowOpenedOrChanged": {
                    "window": {
                        "id": 24,
                        "title": "New",
                        "app_id": "imv",
                        "workspace_id": 4,
                        "is_focused": True,
                        "is_floating": False,
                        "layout": {"pos_in_scrolling_layout": [4, 1]},
                        "future_field": "ignored",
                    }
                }
            },
        )
        self.assertTrue(state.windows[24].is_focused)
        self.assertFalse(state.windows[22].is_focused)

        state, _ = apply_niri_event(state, {"WindowClosed": {"id": 24}})
        self.assertNotIn(24, state.windows)

        state, changed_unknown = apply_niri_event(state, {"SomeFutureEvent": {"x": 1}})
        self.assertFalse(changed_unknown)

    def test_workspace_ordering_occupancy_and_activation_events(self):
        state = NiriState()
        state, _ = apply_niri_event(
            state,
            {
                "WorkspacesChanged": {
                    "workspaces": [
                        {
                            "id": 2,
                            "idx": 2,
                            "name": "code",
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": False,
                            "is_focused": False,
                            "active_window_id": None,
                        },
                        {
                            "id": 1,
                            "idx": 1,
                            "name": None,
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": True,
                            "is_focused": True,
                            "active_window_id": None,
                        },
                        {
                            "id": 3,
                            "idx": 3,
                            "name": None,
                            "output": "DP-1",
                            "is_urgent": False,
                            "is_active": True,
                            "is_focused": False,
                            "active_window_id": None,
                        },
                    ]
                }
            },
        )
        # Workspace 2 is not active, yet has active_window_id -> occupied
        state, _ = apply_niri_event(
            state,
            {"WorkspaceActiveWindowChanged": {"workspace_id": 2, "active_window_id": 500}},
        )
        state, _ = apply_niri_event(
            state, {"WorkspaceUrgencyChanged": {"id": 2, "urgent": True}}
        )
        snap = state.workspaces_snapshot()
        self.assertEqual(snap.output, "eDP-1")
        self.assertEqual([w.id for w in snap.workspaces], [1, 2])
        self.assertEqual(snap.workspaces[0].label, "1")
        self.assertFalse(snap.workspaces[0].is_occupied)  # active but empty!
        self.assertEqual(snap.workspaces[1].label, "code")
        self.assertTrue(snap.workspaces[1].is_occupied)
        self.assertTrue(snap.workspaces[1].is_urgent)

        # WorkspaceActivated moves active/focused on eDP-1 without touching DP-1
        state, _ = apply_niri_event(state, {"WorkspaceActivated": {"id": 2, "focused": True}})
        snap2 = state.workspaces_snapshot("eDP-1")
        self.assertFalse(snap2.workspaces[0].is_active)
        self.assertFalse(snap2.workspaces[0].is_focused)
        self.assertTrue(snap2.workspaces[1].is_active)
        self.assertTrue(snap2.workspaces[1].is_focused)
        self.assertTrue(state.workspaces[3].is_active)

        # columns_snapshot_for_workspace works for any workspace (even unfocused)
        state, _ = apply_niri_event(
            state,
            {
                "WindowOpenedOrChanged": {
                    "window": {
                        "id": 300,
                        "title": "Background doc",
                        "app_id": "zathura",
                        "workspace_id": 1,
                        "is_focused": False,
                        "is_floating": False,
                        "layout": {"pos_in_scrolling_layout": [1, 1]},
                    }
                }
            },
        )
        ws1_cols = state.columns_snapshot_for_workspace(1)
        self.assertEqual(ws1_cols.workspace_id, 1)
        self.assertEqual([w.id for w in ws1_cols.columns[0].windows], [300])

    def test_can_activate_application_requires_real_window_or_desktop_entry(self):
        niri = NiriIntegration(start_stream=False)
        niri._state = NiriState(
            windows={
                10: WindowInfo(
                    id=10,
                    title="Terminal",
                    app_id="foot",
                    pid=4242,
                    workspace_id=1,
                    is_focused=True,
                    is_floating=False,
                    is_urgent=False,
                    col=1,
                    row=1,
                )
            }
        )

        with patch.object(NiriIntegration, "_find_desktop_app_info", return_value=None):
            self.assertFalse(niri.can_activate_application(app_name="niri"))
            self.assertFalse(niri.can_activate_application(app_name="notify-send"))
            self.assertTrue(niri.can_activate_application(app_name="foot"))
            self.assertTrue(niri.can_activate_application(app_name="unknown", pid=4242))

        with patch.object(NiriIntegration, "_find_desktop_app_info", return_value=object()):
            self.assertTrue(niri.can_activate_application(app_name="librewolf"))

    def test_focus_player_window_matches_pid_app_and_title_without_launching(self):
        niri = NiriIntegration(start_stream=False)
        niri._state = NiriState(
            windows={
                11: WindowInfo(
                    id=11,
                    title="Inbox - Mozilla Firefox",
                    app_id="firefox",
                    pid=900,
                    workspace_id=1,
                    is_focused=False,
                    is_floating=False,
                    is_urgent=False,
                    col=1,
                    row=1,
                ),
                12: WindowInfo(
                    id=12,
                    title="Heartless - YouTube - Mozilla Firefox",
                    app_id="firefox",
                    pid=900,
                    workspace_id=1,
                    is_focused=False,
                    is_floating=False,
                    is_urgent=False,
                    col=2,
                    row=1,
                ),
                20: WindowInfo(
                    id=20,
                    title="Spotify Premium",
                    app_id="Spotify",
                    pid=1234,
                    workspace_id=2,
                    is_focused=False,
                    is_floating=False,
                    is_urgent=False,
                    col=1,
                    row=1,
                ),
            }
        )

        self.assertTrue(
            niri.can_focus_player_window(
                app_name="Mozilla Firefox",
                bus_name="org.mpris.MediaPlayer2.firefox.instance_1_2",
                pid=900,
                title="Heartless - YouTube",
            )
        )
        self.assertFalse(
            niri.can_focus_player_window(
                app_name="VLC media player",
                desktop_entry="vlc",
                bus_name="org.mpris.MediaPlayer2.vlc",
            )
        )

        focused_ids: list[int] = []
        with patch.object(NiriIntegration, "_query", return_value="Handled") as mock_query, patch.object(
            NiriIntegration, "focus_window", side_effect=lambda wid: (focused_ids.append(wid), True)[1]
        ):
            self.assertTrue(
                niri.focus_player_window(
                    app_name="Mozilla Firefox",
                    bus_name="org.mpris.MediaPlayer2.firefox.instance_1_2",
                    pid=900,
                    title="Heartless - YouTube",
                )
            )
            self.assertEqual(focused_ids, [12])

            self.assertTrue(
                niri.focus_player_window(
                    app_name="Spotify",
                    desktop_entry="spotify",
                    bus_name="org.mpris.MediaPlayer2.spotify",
                )
            )
            self.assertEqual(focused_ids, [12, 20])

            self.assertFalse(
                niri.focus_player_window(
                    app_name="UnknownPlayer",
                    desktop_entry="unknown-player",
                    bus_name="org.mpris.MediaPlayer2.unknown",
                )
            )
            mock_query.assert_called()

    def test_outputs_layout_changes_and_visible_window_regions(self):
        state = NiriState()
        state, changed = apply_niri_event(
            state,
            {
                "OutputsChanged": {
                    "outputs": {
                        "eDP-1": {
                            "name": "eDP-1",
                            "logical": {"x": 0, "y": 0, "width": 1440, "height": 960, "scale": 2.0},
                        }
                    }
                }
            },
        )
        self.assertTrue(changed)
        state, _ = apply_niri_event(
            state,
            {
                "WorkspacesChanged": {
                    "workspaces": [
                        {"id": 1, "idx": 1, "output": "eDP-1", "is_focused": True, "is_active": True, "active_window_id": 10},
                        {"id": 2, "idx": 2, "output": "eDP-1", "is_focused": False, "is_active": False, "active_window_id": 20},
                    ]
                }
            },
        )
        state, _ = apply_niri_event(
            state,
            {
                "WindowsChanged": {
                    "windows": [
                        {
                            "id": 10,
                            "title": "Term",
                            "app_id": "foot",
                            "workspace_id": 1,
                            "is_focused": True,
                            "is_floating": False,
                            "focus_timestamp": {"secs": 20, "nanos": 0},
                            "layout": {
                                "pos_in_scrolling_layout": [1, 1],
                                "tile_size": [700.0, 940.0],
                                "window_size": [700, 940],
                                "tile_pos_in_workspace_view": None,
                                "window_offset_in_tile": [0.0, 0.0],
                            },
                        },
                        {
                            "id": 11,
                            "title": "Browser",
                            "app_id": "librewolf",
                            "workspace_id": 1,
                            "is_focused": False,
                            "is_floating": False,
                            "focus_timestamp": {"secs": 10, "nanos": 0},
                            "layout": {
                                "pos_in_scrolling_layout": [2, 1],
                                "tile_size": [700.0, 940.0],
                                "window_size": [700, 940],
                                "tile_pos_in_workspace_view": None,
                                "window_offset_in_tile": [0.0, 0.0],
                            },
                        },
                        {
                            "id": 12,
                            "title": "Float",
                            "app_id": "pavucontrol",
                            "workspace_id": 1,
                            "is_focused": False,
                            "is_floating": True,
                            "layout": {
                                "pos_in_scrolling_layout": None,
                                "tile_size": [400.0, 300.0],
                                "window_size": [400, 300],
                                "tile_pos_in_workspace_view": [500.0, 200.0],
                                "window_offset_in_tile": [0.0, 0.0],
                            },
                        },
                        {
                            "id": 20,
                            "title": "Offscreen WS2",
                            "app_id": "kitty",
                            "workspace_id": 2,
                            "is_focused": False,
                            "is_floating": False,
                            "layout": {
                                "pos_in_scrolling_layout": [1, 1],
                                "tile_size": [1420.0, 940.0],
                                "window_size": [1420, 940],
                            },
                        },
                    ]
                }
            },
        )

        regions = state.visible_window_regions()
        self.assertEqual(regions[12], ("eDP-1", 500, 200, 400, 300))
        self.assertIn(10, regions)
        self.assertIn(11, regions)
        self.assertLess(regions[10][1], regions[11][1])
        self.assertIsNone(state.resolve_visible_window_region(20))

        # Switching active workspace hides ws1 windows and reveals ws2 window
        state, _ = apply_niri_event(state, {"WorkspaceActivated": {"id": 2, "focused": True}})
        regions2 = state.visible_window_regions()
        self.assertEqual(regions2[20], ("eDP-1", 10, 10, 1420, 940))
        self.assertNotIn(10, regions2)
        self.assertNotIn(12, regions2)


if __name__ == "__main__":
    unittest.main()
