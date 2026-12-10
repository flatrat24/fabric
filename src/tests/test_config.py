"""Tests for configuration loading and defaults."""

from __future__ import annotations

import importlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import load_config


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = load_config("/nonexistent/path/config.json")
        self.assertEqual(cfg.durations.notification, 5.0)
        self.assertEqual(cfg.durations.volume, 1.5)
        self.assertEqual(cfg.durations.brightness, 1.5)
        self.assertEqual(cfg.durations.compact_idle, 5.0)
        self.assertEqual(cfg.notification_history_limit, 50)
        self.assertEqual(cfg.max_popup_notifications, 4)
        self.assertEqual(cfg.notification_mode, "auto")
        self.assertTrue(cfg.suppress_popups_when_external_daemon)
        self.assertIsNone(cfg.reduced_motion)
        self.assertEqual(cfg.battery_warning_threshold, 20)
        self.assertEqual(cfg.battery_critical_threshold, 10)
        self.assertEqual(cfg.compact_height, 28)
        self.assertEqual(cfg.compact_padding_y, 6)
        self.assertEqual(cfg.compact_padding_x, 10)
        self.assertEqual(cfg.compact_shell_padding_x, 24)
        self.assertEqual(cfg.compact_content_height, 13)
        self.assertEqual(cfg.expanded_header_padding_y, 6)
        self.assertEqual(cfg.expanded_padding, 10)
        self.assertEqual(cfg.expanded_bottom_padding, 7)
        self.assertEqual(cfg.expanded_menu_bottom_padding, 6)
        self.assertEqual(cfg.expanded_shell_padding_x, 24)
        self.assertEqual(cfg.button_padding_y, 4)
        self.assertEqual(cfg.button_padding_x, 8)
        self.assertEqual(cfg.card_padding, 8)
        self.assertEqual(cfg.card_container_padding, 0)
        self.assertEqual(cfg.edge_margin, 12)
        self.assertTrue(cfg.floating)
        self.assertEqual(cfg.floating_gap, 4)
        self.assertTrue(cfg.center.is_floating(cfg))
        self.assertEqual(cfg.center.effective_floating_gap(cfg), 4)
        self.assertEqual(cfg.notification_card_width(), 412)
        self.assertEqual(cfg.opacity, 0.94)
        self.assertTrue(cfg.exclude_self_host)
        self.assertEqual(cfg.ellipsized_text_scroll, "hover")
        self.assertTrue(cfg.audio_visual_sections.play_controls_default_open)
        self.assertFalse(cfg.audio_visual_sections.audio_outputs_default_open)
        self.assertTrue(cfg.audio_visual_sections.visual_display_default_open)
        self.assertEqual(cfg.expanded_content_width(), 446)
        self.assertEqual(cfg.notification_content_width(), 440)
        self.assertEqual(cfg.max_expanded_width, 500)
        self.assertEqual(cfg.margin_top, 0)
        self.assertEqual(cfg.transition_ms, 250)
        self.assertEqual(cfg.border_width, 3)
        self.assertEqual(cfg.flare_radius, 14)
        self.assertEqual(cfg.bump_width, 75)
        self.assertEqual(cfg.bump_depth, 5)
        self.assertEqual(cfg.bump_hover_padding, 8)
        self.assertEqual(cfg.hover_delay_ms, 120)
        self.assertEqual(cfg.leave_delay_ms, 200)
        self.assertTrue(cfg.columns.enabled)
        self.assertEqual(cfg.columns.anchor, "top left")
        self.assertEqual(cfg.columns.margin_left, 48)
        self.assertEqual(cfg.columns.bump_width, 75)
        self.assertEqual(cfg.columns.bump_pixel_size(), (75, 5))
        self.assertTrue(cfg.workspaces.enabled)
        self.assertEqual(cfg.workspaces.edge, "left")
        self.assertEqual(cfg.workspaces.anchor, "top left")
        self.assertEqual(cfg.workspaces.margin_top, 48)
        self.assertEqual(cfg.workspaces.bump_width, 75)
        self.assertEqual(cfg.workspaces.bump_depth, 5)
        self.assertEqual(cfg.workspaces.bump_pixel_size(), (5, 75))
        self.assertTrue(cfg.services.enabled)
        self.assertEqual(cfg.services.anchor, "top right")
        self.assertEqual(cfg.services.margin_right, 48)
        self.assertEqual(cfg.services.bump_width, 75)
        self.assertTrue(cfg.center.enabled)
        self.assertEqual(cfg.center.edge, "top")
        self.assertEqual(cfg.center.anchor, "top")
        self.assertEqual(cfg.center.bump_width, 75)
        self.assertTrue(cfg.calendar_tab.enabled)
        self.assertEqual(cfg.calendar_tab.edge, "right")
        self.assertEqual(cfg.calendar_tab.anchor, "top right")
        self.assertEqual(cfg.calendar_tab.margin_top, 48)
        self.assertEqual(cfg.calendar_tab.bump_width, 75)
        self.assertEqual(cfg.calendar_tab.bump_depth, 5)
        self.assertEqual(cfg.calendar_tab.bump_pixel_size(), (5, 75))
        self.assertEqual(cfg.calendar.directory, "~/.calendar")
        self.assertTrue(cfg.calendar.ignore_hidden_dirs)
        self.assertEqual(cfg.remote_hosts, ())

    def test_load_custom_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "durations": {
                            "notification": 7.5,
                            "volume": 2.0,
                            "brightness": 2.5,
                            "compactIdle": 6000,
                        },
                        "notificationHistoryLimit": 25,
                        "maxPopupNotifications": 3,
                        "notificationMode": "monitor",
                        "suppressPopupsWhenExternalDaemon": False,
                        "reducedMotion": True,
                        "batteryWarningThreshold": 15,
                        "batteryCriticalThreshold": 25,
                        "compactHeight": 32,
                        "compactPaddingY": 8,
                        "compactPaddingX": 12,
                        "expandedHeaderPaddingY": 4,
                        "expandedPadding": 10,
                        "buttonPaddingY": 5,
                        "buttonPaddingX": 10,
                        "cardPadding": 10,
                        "cardContainerPadding": 4,
                        "maxExpandedWidth": 480,
                        "marginTop": 6,
                        "transitionMs": 180,
                        "borderWidth": 4,
                        "flareRadius": 12,
                        "bumpWidth": 64,
                        "bumpDepth": 8,
                        "bumpHoverPadding": 12,
                        "hoverDelayMs": 90,
                        "leaveDelayMs": 250,
                        "edgeMargin": 16,
                        "floating": False,
                        "floatingGap": 14,
                        "columns": {
                            "enabled": False,
                            "marginLeft": 64,
                            "edgeMargin": 20,
                            "floating": True,
                            "floatingGap": 6,
                        },
                        "workspaces": {
                            "marginTop": 110,
                            "bumpWidth": 80,
                            "bumpDepth": 7,
                        },
                        "services": {
                            "marginRight": 32,
                            "maxExpandedWidth": 420,
                        },
                        "audioVisual": {
                            "sections": {
                                "playControls": {"defaultOpen": False},
                                "audioOutputs": {"defaultOpen": True},
                                "visualDisplay": {"defaultOpen": False},
                            },
                        },
                        "center": {
                            "edge": "bottom",
                            "anchor": "bottom",
                            "marginBottom": 12,
                            "bumpWidth": 150,
                            "bumpDepth": 6,
                            "opacity": 0.8,
                        },
                        "opacity": 0.85,
                        "excludeSelfHost": False,
                        "ellipsizedTextScroll": "always",
                        "calendar": {
                            "enabled": True,
                            "edge": "right",
                            "anchor": "right top",
                            "marginRight": 0,
                            "marginTop": 140,
                            "bumpWidth": 110,
                            "bumpDepth": 6,
                            "directory": "/tmp/my-cal",
                            "ignoreHiddenDirs": False,
                            "categoryColors": {
                                "personal": "dark green",
                                "work": "#56949F",
                            },
                        },
                        "remoteHosts": [
                            {"name": "chloe", "address": "10.100.0.1/24"},
                            {"name": "leo", "address": "10.100.0.3"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(path))
            self.assertEqual(cfg.durations.notification, 7.5)
            self.assertEqual(cfg.durations.volume, 2.0)
            self.assertEqual(cfg.durations.brightness, 2.5)
            self.assertEqual(cfg.durations.compact_idle_ms, 6000)
            self.assertEqual(cfg.durations.compact_idle, 6.0)
            self.assertEqual(cfg.notification_history_limit, 25)
            self.assertEqual(cfg.max_popup_notifications, 3)
            self.assertEqual(cfg.notification_mode, "monitor")
            self.assertFalse(cfg.suppress_popups_when_external_daemon)
            self.assertTrue(cfg.reduced_motion)
            self.assertEqual(cfg.battery_warning_threshold, 15)
            self.assertEqual(cfg.battery_critical_threshold, 15)
            self.assertEqual(cfg.compact_height, 32)
            self.assertEqual(cfg.compact_padding_y, 8)
            self.assertEqual(cfg.compact_padding_x, 12)
            self.assertEqual(cfg.compact_shell_padding_x, 24)
            self.assertEqual(cfg.compact_content_height, 12)
            self.assertEqual(cfg.expanded_header_padding_y, 4)
            self.assertEqual(cfg.expanded_padding, 10)
            self.assertEqual(cfg.expanded_bottom_padding, 6)
            self.assertEqual(cfg.expanded_menu_bottom_padding, 4)
            self.assertEqual(cfg.expanded_shell_padding_x, 22)
            self.assertEqual(cfg.button_padding_y, 5)
            self.assertEqual(cfg.button_padding_x, 10)
            self.assertEqual(cfg.card_padding, 10)
            self.assertEqual(cfg.card_container_padding, 4)
            self.assertEqual(cfg.expanded_content_width(), 428)
            self.assertEqual(cfg.notification_content_width(), 412)
            self.assertEqual(cfg.max_expanded_width, 480)
            self.assertEqual(cfg.margin_top, 6)
            self.assertEqual(cfg.transition_ms, 180)
            self.assertEqual(cfg.border_width, 4)
            self.assertEqual(cfg.flare_radius, 12)
            self.assertEqual(cfg.bump_width, 64)
            self.assertEqual(cfg.bump_depth, 8)
            self.assertEqual(cfg.center.bump_width, 150)
            self.assertEqual(cfg.center.bump_depth, 6)
            self.assertEqual(cfg.columns.bump_width, 64)
            self.assertEqual(cfg.columns.bump_depth, 8)
            self.assertEqual(cfg.center.edge, "bottom")
            self.assertEqual(cfg.center.anchor, "bottom")
            self.assertEqual(cfg.center.margin_bottom, 12)
            self.assertEqual(cfg.center.opacity, 0.8)
            self.assertEqual(cfg.opacity, 0.85)
            self.assertEqual(cfg.ellipsized_text_scroll, "always")
            self.assertFalse(cfg.exclude_self_host)
            self.assertFalse(cfg.audio_visual_sections.play_controls_default_open)
            self.assertTrue(cfg.audio_visual_sections.audio_outputs_default_open)
            self.assertFalse(cfg.audio_visual_sections.visual_display_default_open)
            self.assertEqual(cfg.calendar_tab.edge, "right")
            self.assertEqual(cfg.calendar_tab.anchor, "right top")
            self.assertEqual(cfg.calendar_tab.margin_top, 140)
            self.assertEqual(cfg.calendar_tab.bump_width, 110)
            self.assertEqual(cfg.calendar_tab.bump_depth, 6)
            self.assertEqual(cfg.calendar_tab.bump_pixel_size(), (6, 110))
            self.assertEqual(cfg.calendar.directory, "/tmp/my-cal")
            self.assertFalse(cfg.calendar.ignore_hidden_dirs)
            self.assertEqual(cfg.calendar.category_colors["personal"], "dark green")
            self.assertEqual(cfg.calendar.category_colors["work"], "#56949F")
            self.assertEqual(cfg.bump_hover_padding, 12)
            self.assertEqual(cfg.hover_delay_ms, 90)
            self.assertEqual(cfg.leave_delay_ms, 250)
            self.assertEqual(cfg.edge_margin, 16)
            self.assertFalse(cfg.floating)
            self.assertEqual(cfg.floating_gap, 14)
            self.assertFalse(cfg.center.is_floating(cfg))
            self.assertEqual(cfg.center.effective_floating_gap(cfg), 14)
            self.assertTrue(cfg.columns.is_floating(cfg))
            self.assertEqual(cfg.columns.effective_floating_gap(cfg), 6)
            self.assertFalse(cfg.columns.enabled)
            self.assertEqual(cfg.columns.margin_left, 64)
            self.assertEqual(cfg.columns.edge_margin, 20)
            self.assertEqual(cfg.columns.hover_padding, 12)
            self.assertEqual(cfg.workspaces.margin_top, 110)
            self.assertEqual(cfg.workspaces.bump_width, 80)
            self.assertEqual(cfg.workspaces.bump_depth, 7)
            self.assertEqual(cfg.services.margin_right, 32)
            self.assertEqual(cfg.services.max_expanded_width, 420)
            self.assertEqual(len(cfg.remote_hosts), 2)
            self.assertEqual(cfg.remote_hosts[0].name, "chloe")
            self.assertEqual(cfg.remote_hosts[0].address, "10.100.0.1")

            # Recording defaults
            self.assertIsNone(cfg.recording.directory)
            self.assertEqual(cfg.recording.filename_format, "Recording from %Y-%m-%d %H-%M-%S")
            self.assertEqual(cfg.recording.extension, "ogv")
            self.assertEqual(cfg.recording.countdown_seconds, 3)
            self.assertEqual(cfg.recording.open_command, "xdg-open")
            self.assertTrue(cfg.recording.notify_on_finish)
            self.assertEqual(cfg.recording.open_directory_command, "xdg-open")

            # Custom recording options
            rec_path = Path(tmp) / "rec-config.json"
            rec_path.write_text(
                json.dumps(
                    {
                        "recording": {
                            "directory": "/tmp/recordings",
                            "filenameFormat": "clip-%H%M",
                            "extension": ".mkv",
                            "countdownSeconds": 5,
                            "openCommand": "mpv",
                            "notifyOnFinish": False,
                            "openDirectoryCommand": "thunar",
                        }
                    }
                ),
                encoding="utf-8",
            )
            rcfg = load_config(str(rec_path)).recording
            self.assertEqual(rcfg.directory, "/tmp/recordings")
            self.assertEqual(rcfg.filename_format, "clip-%H%M")
            self.assertEqual(rcfg.extension, "mkv")
            self.assertEqual(rcfg.countdown_seconds, 5)
            self.assertEqual(rcfg.open_command, "mpv")
            self.assertFalse(rcfg.notify_on_finish)
            self.assertEqual(rcfg.open_directory_command, "thunar")
            self.assertEqual(cfg.remote_hosts[1].address, "10.100.0.3")

    def test_bump_depth_keeps_a_visible_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"bumpDepth": 1}), encoding="utf-8")
            cfg = load_config(str(path))
            self.assertEqual(cfg.bump_depth, 5)

    def test_module_imports(self):
        for mod in (
            "src.main",
            "src.state",
            "src.services.audio",
            "src.services.battery",
            "src.services.calendar",
            "src.services.feedback",
            "src.services.mpd",
            "src.services.mpris",
            "src.services.niri",
            "src.services.notifications",
            "src.services.services",
            "src.ui.calendar_tab",
            "src.ui.center_module",
            "src.ui.columns_tab",
            "src.ui.compact",
            "src.ui.edge",
            "src.ui.helpers",
            "src.ui.island",
            "src.ui.module_base",
            "src.ui.modules",
            "src.ui.services_tab",
            "src.ui.shell",
            "src.ui.transient",
            "src.ui.window_bar",
            "src.ui.workspaces_tab",
        ):
            importlib.import_module(mod)

        from src.main import build_parser, main

        args = build_parser().parse_args(["tab", "columns", "expand"])
        self.assertEqual((args.command, args.args), ("tab", ["columns", "expand"]))
        args_run = build_parser().parse_args(["run", "--css", "/tmp/s.css", "--start-visible"])
        self.assertEqual((args_run.command, args_run.css, args_run.start_visible), ("run", "/tmp/s.css", True))
        args_hide = build_parser().parse_args(["hide", "all"])
        self.assertEqual((args_hide.command, args_hide.targets), ("hide", ["all"]))

        calls: list[tuple[str, list[str] | None]] = []

        def fake_invoke(action_name: str, action_args: list[str] | None = None):
            calls.append((action_name, action_args))
            return (True, "ok")

        with patch("src.main._invoke_running_action", side_effect=fake_invoke):
            self.assertEqual(main(["status", "all"]), 0)
            self.assertEqual(main(["status", "center", "columns"]), 0)
            self.assertEqual(main(["preview", "center", "workspaces"]), 0)
            self.assertEqual(main(["preview", "notifications", "audio-visual"]), 0)
            self.assertEqual(main(["expand", "notifications"]), 0)
            self.assertEqual(main(["expand", "audio-visual"]), 0)
            self.assertEqual(main(["expand", "services"]), 0)
            self.assertEqual(main(["expand", "calendar"]), 0)
            self.assertEqual(main(["expand", "all"]), 0)
            self.assertEqual(main(["toggle-expand", "calendar"]), 0)
            self.assertEqual(main(["hide", "all"]), 0)
            self.assertEqual(main(["hide", "columns", "services"]), 0)
            self.assertEqual(main(["toggle-preview", "all"]), 0)
            self.assertEqual(main(["toggle-preview", "columns", "services"]), 0)
            self.assertEqual(main(["toggle-expand", "notifications"]), 0)
            self.assertEqual(main(["toggle-expand", "services"]), 0)
            self.assertEqual(main(["toggle-expand", "all"]), 0)
            self.assertEqual(main(["tab", "columns", "services", "hide"]), 0)
            self.assertEqual(main(["tab", "columns", "status"]), 0)
            self.assertEqual(main(["close-popups"]), 0)
            self.assertEqual(main(["dismiss"]), 0)
            self.assertEqual(main(["restore"]), 0)
            self.assertEqual(main(["media", "mpd", "play-pause"]), 0)
            self.assertEqual(main(["media", "mpris", "next"]), 0)

        self.assertEqual(
            calls,
            [
                ("status", ["all"]),
                ("status", ["center,columns"]),
                ("preview", ["center,workspaces"]),
                ("preview", ["notifications,audio-visual"]),
                ("expand", ["notifications"]),
                ("expand", ["audio-visual"]),
                ("expand", ["services"]),
                ("expand", ["calendar"]),
                ("expand", ["all"]),
                ("toggle-expand", ["calendar"]),
                ("hide", ["all"]),
                ("hide", ["columns,services"]),
                ("toggle-preview", ["all"]),
                ("toggle-preview", ["columns,services"]),
                ("toggle-expand", ["notifications"]),
                ("toggle-expand", ["services"]),
                ("toggle-expand", ["all"]),
                ("tab", ["columns,services", "hide"]),
                ("tab", ["columns", "status"]),
                ("close-popups", None),
                ("dismiss", None),
                ("restore", None),
                ("media", ["mpd", "play-pause"]),
                ("media", ["mpris", "next"]),
            ],
        )

        for bad_argv in (
            [],
            ["status"],
            ["preview"],
            ["expand"],
            ["toggle-expand"],
            ["toggle-preview"],
            ["hide"],
            ["tab"],
            ["tab", "columns"],
            ["toggle"],
            ["hide-all"],
            ["preview-all"],
            ["toggle-columns"],
            ["toggle-preview", "nonexistent-widget"],
            ["expand", "center"],
            ["expand", "columns"],
            ["toggle-expand", "center"],
            ["close-popups", "center"],
            ["dismiss", "center"],
            ["restore", "center"],
        ):
            with self.assertRaises(SystemExit):
                main(bad_argv)


    def test_notification_open_button_visibility_and_centered_button(self):
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        if not Gtk.init_check()[0]:
            self.skipTest("GTK display not available in sandbox")

        from src.services.notifications import NotificationRecord
        from src.ui.elements import UIButton
        from src.ui.helpers import CenteredButton, CenteredLabel
        from src.ui.modules import NotificationsSectionView
        from src.ui.transient import MultiNotificationPopupView

        btn = CenteredButton(label="▾")
        self.assertIsInstance(btn.get_child(), CenteredLabel)
        btn.set_label("▸")
        self.assertIsInstance(btn.get_child(), CenteredLabel)
        self.assertEqual(btn.get_label(), "▸")

        rec_no_app = NotificationRecord(
            local_id=1,
            external_id=1,
            app_name="niri",
            summary="Screenshot captured",
            body="You can paste the image from the clipboard.",
            urgency="normal",
            timestamp=1000.0,
        )
        rec_with_app = NotificationRecord(
            local_id=2,
            external_id=2,
            app_name="foot",
            summary="Done",
            body="Build finished",
            urgency="normal",
            timestamp=1000.0,
        )

        def collect_button_labels(widget) -> list[str]:
            labels: list[str] = []
            if isinstance(widget, UIButton):
                labels.append(widget.get_label())
            if hasattr(widget, "get_children"):
                for ch in widget.get_children():
                    labels.extend(collect_button_labels(ch))
            return labels

        from src.ui.elements import DISMISS_ICON, UIButton

        popup = MultiNotificationPopupView(
            on_expand=lambda: None,
            on_open_app=lambda _r: None,
            on_dismiss=lambda _id: None,
            can_open_app=lambda r: r.app_name == "foot",
        )
        popup.show_notifications((rec_no_app,))
        self.assertEqual(collect_button_labels(popup), [DISMISS_ICON])
        popup.show_notifications((rec_with_app,))
        self.assertEqual(collect_button_labels(popup), ["open", DISMISS_ICON])

        section = NotificationsSectionView(
            on_open_app=lambda _r: None,
            on_dismiss=lambda _id: None,
            on_clear=lambda: None,
            can_open_app=lambda r: r.app_name == "foot",
        )
        section.refresh([rec_no_app])
        self.assertEqual(collect_button_labels(section.list_box), [DISMISS_ICON])
        section.refresh([rec_with_app])
        self.assertEqual(collect_button_labels(section.list_box), ["open", DISMISS_ICON])

    def test_bump_width_aliases_and_bump_position_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            p.write_text(
                json.dumps(
                    {
                        "bump-width": 84,
                        "notifications": {
                            "bump-width": 60,
                            "bumpPosition": {
                                "anchor": "top left",
                                "direction": "right",
                                "percent": 25,
                            },
                        },
                        "workspaces": {
                            "bump-position": {
                                "anchor": "bottom left",
                                "direction": "up",
                                "percent": 30,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(p))
            self.assertEqual(cfg.bump_width, 84)
            self.assertEqual(cfg.center.bump_width, 84)
            self.assertEqual(cfg.notifications.bump_width, 60)
            assert cfg.notifications.bump_position is not None
            self.assertEqual(cfg.notifications.bump_position.anchor, "top left")
            self.assertEqual(cfg.notifications.bump_position.direction, "right")
            self.assertAlmostEqual(cfg.notifications.bump_position.percent, 25.0)
            assert cfg.workspaces.bump_position is not None
            self.assertEqual(cfg.workspaces.bump_position.anchor, "bottom left")
            self.assertEqual(cfg.workspaces.bump_position.direction, "up")
            self.assertAlmostEqual(cfg.workspaces.bump_position.percent, 30.0)

    def test_bump_color_in_light_and_dark_colors(self):
        default_cfg = load_config("/nonexistent/path/config.json")
        self.assertNotIn("bump", default_cfg.light.colors)
        self.assertNotIn("bump", default_cfg.dark.colors)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            p.write_text(
                json.dumps(
                    {
                        "colors": {"bump": "#56949F"},
                        "light": {"colors": {"bump": "#907AA9"}},
                        "dark": {"colors": {"bump": "rgba(196, 167, 231, 0.85)"}},
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(p))
            self.assertEqual(cfg.light.colors["bump"], "907AA9")
            self.assertEqual(cfg.dark.colors["bump"], "rgba(196, 167, 231, 0.85)")

            p2 = Path(tmp) / "fallback.json"
            p2.write_text(json.dumps({"colors": {"bump": "base04"}}), encoding="utf-8")
            cfg2 = load_config(str(p2))
            self.assertEqual(cfg2.light.colors["bump"], "base04")
            self.assertEqual(cfg2.dark.colors["bump"], "base04")


if __name__ == "__main__":
    unittest.main()
