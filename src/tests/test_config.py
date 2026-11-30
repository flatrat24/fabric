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
        self.assertEqual(cfg.toggle_keybind, "Mod+XF86Open")
        self.assertEqual(cfg.expand_keybind, "Mod+Shift+XF86Open")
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
        self.assertEqual(cfg.battery_critical_threshold, 20)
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
        self.assertEqual(cfg.opacity, 0.94)
        self.assertTrue(cfg.exclude_self_host)
        self.assertTrue(cfg.center_sections.play_controls_default_open)
        self.assertTrue(cfg.center_sections.notifications_default_open)
        self.assertFalse(cfg.center_sections.audio_outputs_default_open)
        self.assertEqual(cfg.expanded_content_width(), 446)
        self.assertEqual(cfg.notification_content_width(), 440)
        self.assertEqual(cfg.max_expanded_width, 500)
        self.assertEqual(cfg.margin_top, 0)
        self.assertEqual(cfg.transition_ms, 250)
        self.assertEqual(cfg.border_width, 3)
        self.assertEqual(cfg.flare_radius, 14)
        self.assertEqual(cfg.bump_width, 200)
        self.assertEqual(cfg.bump_height, 5)
        self.assertEqual(cfg.bump_hover_padding, 8)
        self.assertEqual(cfg.hover_delay_ms, 120)
        self.assertEqual(cfg.leave_delay_ms, 200)
        self.assertTrue(cfg.columns.enabled)
        self.assertEqual(cfg.columns.anchor, "top left")
        self.assertEqual(cfg.columns.margin_left, 48)
        self.assertEqual(cfg.columns.bump_width, 200)
        self.assertTrue(cfg.workspaces.enabled)
        self.assertEqual(cfg.workspaces.edge, "left")
        self.assertEqual(cfg.workspaces.anchor, "top left")
        self.assertEqual(cfg.workspaces.margin_top, 48)
        self.assertEqual(cfg.workspaces.bump_height, 200)
        self.assertTrue(cfg.services.enabled)
        self.assertEqual(cfg.services.anchor, "top right")
        self.assertEqual(cfg.services.margin_right, 48)
        self.assertEqual(cfg.services.bump_width, 200)
        self.assertTrue(cfg.center.enabled)
        self.assertEqual(cfg.center.edge, "top")
        self.assertEqual(cfg.center.anchor, "top")
        self.assertEqual(cfg.center.bump_width, 200)
        self.assertTrue(cfg.calendar_tab.enabled)
        self.assertEqual(cfg.calendar_tab.edge, "right")
        self.assertEqual(cfg.calendar_tab.anchor, "top right")
        self.assertEqual(cfg.calendar_tab.margin_top, 48)
        self.assertEqual(cfg.calendar_tab.bump_height, 200)
        self.assertEqual(cfg.calendar.directory, "~/.calendar")
        self.assertTrue(cfg.calendar.ignore_hidden_dirs)
        self.assertEqual(cfg.remote_hosts, ())

    def test_load_custom_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "toggleKeybind": "Mod+N",
                        "expandKeybind": "Mod+Shift+N",
                        "durations": {
                            "notification": 7.5,
                            "volume": 2.0,
                            "brightness": 2.5,
                            "compactIdle": 6.0,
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
                        "bumpHeight": 8,
                        "bumpHoverPadding": 12,
                        "hoverDelayMs": 90,
                        "leaveDelayMs": 250,
                        "columns": {
                            "enabled": False,
                            "marginLeft": 64,
                        },
                        "workspaces": {
                            "marginTop": 110,
                            "bumpHeight": 80,
                        },
                        "services": {
                            "marginRight": 32,
                            "maxExpandedWidth": 420,
                        },
                        "center": {
                            "edge": "bottom",
                            "anchor": "bottom",
                            "marginBottom": 12,
                            "bumpWidth": 150,
                            "bumpHeight": 6,
                            "opacity": 0.8,
                            "sections": {
                                "playControls": {"defaultOpen": False},
                                "notifications": {"defaultOpen": False},
                                "audioOutputs": {"defaultOpen": True},
                            },
                        },
                        "opacity": 0.85,
                        "excludeSelfHost": False,
                        "calendar": {
                            "enabled": True,
                            "edge": "right",
                            "anchor": "right top",
                            "marginRight": 0,
                            "marginTop": 140,
                            "bumpWidth": 6,
                            "bumpHeight": 110,
                            "directory": "/tmp/my-cal",
                            "ignoreHiddenDirs": False,
                            "categoryColors": {
                                "personal": "dark green",
                                "work": "#408FF4",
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
            self.assertEqual(cfg.toggle_keybind, "Mod+N")
            self.assertEqual(cfg.expand_keybind, "Mod+Shift+N")
            self.assertEqual(cfg.durations.notification, 7.5)
            self.assertEqual(cfg.durations.volume, 2.0)
            self.assertEqual(cfg.durations.brightness, 2.5)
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
            self.assertEqual(cfg.bump_width, 150)
            self.assertEqual(cfg.bump_height, 6)
            self.assertEqual(cfg.center.edge, "bottom")
            self.assertEqual(cfg.center.anchor, "bottom")
            self.assertEqual(cfg.center.margin_bottom, 12)
            self.assertEqual(cfg.center.opacity, 0.8)
            self.assertEqual(cfg.opacity, 0.85)
            self.assertFalse(cfg.exclude_self_host)
            self.assertFalse(cfg.center_sections.play_controls_default_open)
            self.assertFalse(cfg.center_sections.notifications_default_open)
            self.assertTrue(cfg.center_sections.audio_outputs_default_open)
            self.assertEqual(cfg.calendar_tab.edge, "right")
            self.assertEqual(cfg.calendar_tab.anchor, "right top")
            self.assertEqual(cfg.calendar_tab.margin_top, 140)
            self.assertEqual(cfg.calendar_tab.bump_width, 6)
            self.assertEqual(cfg.calendar_tab.bump_height, 110)
            self.assertEqual(cfg.calendar.directory, "/tmp/my-cal")
            self.assertFalse(cfg.calendar.ignore_hidden_dirs)
            self.assertEqual(cfg.calendar.category_colors["personal"], "dark green")
            self.assertEqual(cfg.calendar.category_colors["work"], "#408FF4")
            self.assertEqual(cfg.bump_hover_padding, 12)
            self.assertEqual(cfg.hover_delay_ms, 90)
            self.assertEqual(cfg.leave_delay_ms, 250)
            self.assertFalse(cfg.columns.enabled)
            self.assertEqual(cfg.columns.margin_left, 64)
            self.assertEqual(cfg.columns.hover_padding, 12)
            self.assertEqual(cfg.workspaces.margin_top, 110)
            self.assertEqual(cfg.workspaces.bump_height, 80)
            self.assertEqual(cfg.services.margin_right, 32)
            self.assertEqual(cfg.services.max_expanded_width, 420)
            self.assertEqual(len(cfg.remote_hosts), 2)
            self.assertEqual(cfg.remote_hosts[0].name, "chloe")
            self.assertEqual(cfg.remote_hosts[0].address, "10.100.0.1")
            self.assertEqual(cfg.remote_hosts[1].address, "10.100.0.3")

    def test_bump_height_keeps_a_visible_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"bumpHeight": 1}), encoding="utf-8")
            cfg = load_config(str(path))
            self.assertEqual(cfg.bump_height, 5)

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
        args_default = build_parser().parse_args(["--css", "/tmp/s.css"])
        self.assertEqual((args_default.command, args_default.css), (None, "/tmp/s.css"))
        args_run = build_parser().parse_args(["run", "--start-visible"])
        self.assertEqual((args_run.command, args_run.start_visible), ("run", True))
        args_hide = build_parser().parse_args(["hide"])
        self.assertEqual((args_hide.command, args_hide.targets), ("hide", []))

        calls: list[tuple[str, list[str] | None]] = []

        def fake_invoke(action_name: str, action_args: list[str] | None = None):
            calls.append((action_name, action_args))
            return (True, "ok")

        with patch("src.main._invoke_running_action", side_effect=fake_invoke):
            self.assertEqual(main(["status"]), 0)
            self.assertEqual(main(["status", "center", "columns"]), 0)
            self.assertEqual(main(["preview", "center", "workspaces"]), 0)
            self.assertEqual(main(["expand"]), 0)
            self.assertEqual(main(["expand", "services"]), 0)
            self.assertEqual(main(["expand", "calendar"]), 0)
            self.assertEqual(main(["toggle-expand", "calendar"]), 0)
            self.assertEqual(main(["hide"]), 0)
            self.assertEqual(main(["hide", "columns", "services"]), 0)
            self.assertEqual(main(["toggle-preview", "all"]), 0)
            self.assertEqual(main(["toggle-preview", "columns", "services"]), 0)
            self.assertEqual(main(["toggle-expand"]), 0)
            self.assertEqual(main(["toggle-expand", "services"]), 0)
            self.assertEqual(main(["tab", "columns", "services", "hide"]), 0)
            self.assertEqual(main(["tab", "columns"]), 0)
            self.assertEqual(main(["tab", "expand"]), 0)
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
                ("expand", ["center"]),
                ("expand", ["services"]),
                ("expand", ["calendar"]),
                ("toggle-expand", ["calendar"]),
                ("hide", ["all"]),
                ("hide", ["columns,services"]),
                ("toggle-preview", ["all"]),
                ("toggle-preview", ["columns,services"]),
                ("toggle-expand", ["center"]),
                ("toggle-expand", ["services"]),
                ("tab", ["columns,services", "hide"]),
                ("tab", ["columns", "status"]),
                ("tab", ["center", "expand"]),
                ("dismiss", None),
                ("restore", None),
                ("media", ["mpd", "play-pause"]),
                ("media", ["mpris", "next"]),
            ],
        )

        for bad_argv in (
            ["toggle"],
            ["hide-all"],
            ["preview-all"],
            ["toggle-columns"],
            ["toggle-preview", "nonexistent-widget"],
            ["expand", "all"],
            ["expand", "center", "services"],
            ["toggle-expand", "all"],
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
            if isinstance(widget, CenteredButton):
                labels.append(widget.get_label())
            if hasattr(widget, "get_children"):
                for ch in widget.get_children():
                    labels.extend(collect_button_labels(ch))
            return labels

        popup = MultiNotificationPopupView(
            on_expand=lambda: None,
            on_open_app=lambda _r: None,
            on_dismiss=lambda _id: None,
            can_open_app=lambda r: r.app_name == "foot",
        )
        popup.show_notifications((rec_no_app,))
        self.assertEqual(collect_button_labels(popup), ["✕"])
        popup.show_notifications((rec_with_app,))
        self.assertEqual(collect_button_labels(popup), ["Open", "✕"])

        section = NotificationsSectionView(
            on_open_app=lambda _r: None,
            on_dismiss=lambda _id: None,
            on_clear=lambda: None,
            can_open_app=lambda r: r.app_name == "foot",
        )
        section.refresh([rec_no_app])
        self.assertEqual(collect_button_labels(section.list_box), ["✕"])
        section.refresh([rec_with_app])
        self.assertEqual(collect_button_labels(section.list_box), ["Open", "✕"])


if __name__ == "__main__":
    unittest.main()
