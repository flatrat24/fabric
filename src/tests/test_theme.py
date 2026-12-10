"""Tests for light/dark theme config resolution, CSS rendering, and color-scheme detection."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import DEFAULT_DARK_PALETTE, DEFAULT_LIGHT_PALETTE, load_config
from src.main import build_parser
from src.services.calendar import CalendarConfig, CalendarProvider
from src.theme import (
    build_override_css,
    render_stylesheet,
    resolve_active_mode,
    resolve_bump_color_css,
    resolve_semantic_colors,
    sync_moronix_theme,
)


class ThemeTests(unittest.TestCase):
    def test_default_light_and_dark_themes(self):
        cfg = load_config("/nonexistent/path/config.json")
        self.assertEqual(cfg.color_scheme, "auto")
        self.assertEqual(cfg.light.palette["bg00"], "FAF4ED")
        self.assertEqual(cfg.dark.palette["bg00"], "232136")
        self.assertEqual(cfg.light.palette["bg00"], DEFAULT_LIGHT_PALETTE["bg00"])
        self.assertEqual(cfg.dark.palette["bg00"], DEFAULT_DARK_PALETTE["bg00"])
        self.assertEqual(cfg.theme_for_mode("light"), cfg.light)
        self.assertEqual(cfg.theme_for_mode("dark"), cfg.dark)

    def test_explicit_light_and_dark_overrides_and_legacy_palette_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "both.json"
            p1.write_text(
                json.dumps(
                    {
                        "colorScheme": "dark",
                        "colors": {"hover": "#112233", "urgent": "#AA0000"},
                        "light": {
                            "palette": {"bg00": "#FAF4ED", "fg00": "#111111"},
                            "colors": {"hover": "#224466"},
                        },
                        "dark": {
                            "palette": {"bg00": "#232136", "fg00": "#E0DEF4"},
                            "colors": {"active": "#9CCFD8", "brightness": "#F6C177"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(p1))
            self.assertEqual(cfg.color_scheme, "dark")
            self.assertEqual(cfg.light.palette["bg00"], "FAF4ED")
            self.assertEqual(cfg.light.palette["fg00"], "111111")
            self.assertEqual(cfg.light.colors["hover"], "224466")
            self.assertEqual(cfg.light.colors["urgent"], "AA0000")
            self.assertEqual(cfg.dark.palette["bg00"], "232136")
            self.assertEqual(cfg.dark.palette["fg00"], "E0DEF4")
            self.assertEqual(cfg.dark.colors["hover"], "112233")
            self.assertEqual(cfg.dark.colors["active"], "9CCFD8")
            self.assertEqual(cfg.dark.colors["brightness"], "F6C177")
            self.assertEqual(cfg.calendar.palette["bg00"], "232136")

            # Legacy single-palette override applies to both modes when dark.palette is unset
            p2 = Path(tmp) / "legacy.json"
            p2.write_text(
                json.dumps({"palette": {"bg00": "#202020", "fg00": "#EEEEEE"}}),
                encoding="utf-8",
            )
            legacy_cfg = load_config(str(p2))
            self.assertEqual(legacy_cfg.light.palette["bg00"], "202020")
            self.assertEqual(legacy_cfg.dark.palette["bg00"], "202020")

    def test_render_stylesheet_and_override_css_per_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            p.write_text(
                json.dumps(
                    {
                        "light": {
                            "palette": {"bg00": "FAF4ED", "fg00": "575279"},
                            "colors": {"hover": "907AA9", "brightness": "EA9D34"},
                        },
                        "dark": {
                            "palette": {"bg00": "232136", "fg00": "E0DEF4"},
                            "colors": {"hover": "C4A7E7", "brightness": "F6C177"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(p))

            light_css = render_stylesheet(cfg, "light")
            dark_css = render_stylesheet(cfg, "dark")
            self.assertNotIn("@bg00@", light_css)
            self.assertNotIn("@slider_thumb@", dark_css)
            self.assertNotIn("@slider_thumb_hover@", light_css)
            self.assertNotIn("@slider_thumb_hover@", dark_css)
            self.assertIn("rgba(250, 244, 237, 0.94)", light_css)
            self.assertIn("rgba(35, 33, 54, 0.94)", dark_css)
            self.assertIn("#907AA9", light_css)
            self.assertIn("#C4A7E7", dark_css)
            # Light and dark thumbs use highest-contrast foreground, darken on hover, and base02 when active
            self.assertIn("background-color: #393552;", light_css)
            self.assertIn("background-color: #1C1A29;", light_css)
            self.assertIn("background-color: #286983;", light_css)
            self.assertIn("background-color: #FAF4ED;", dark_css)
            self.assertIn("background-color: #A29E9A;", dark_css)
            self.assertIn("background-color: #3E8FB0;", dark_css)
            self.assertIn(".action-btn:active {\n  border-color: #286983;\n}", light_css)
            self.assertIn(".action-btn:active {\n  border-color: #3E8FB0;\n}", dark_css)

            light_override = build_override_css(cfg, "light")
            dark_override = build_override_css(cfg, "dark")
            self.assertIn("rgba(250, 244, 237, 0.94)", light_override)
            self.assertIn("rgba(35, 33, 54, 0.94)", dark_override)
            self.assertIn("background-color: #393552;", light_override)
            self.assertIn("background-color: #1C1A29;", light_override)
            self.assertIn("background-color: #286983;", light_override)
            self.assertIn("background-color: #FAF4ED;", dark_override)
            self.assertIn("background-color: #A29E9A;", dark_override)
            self.assertIn("background-color: #3E8FB0;", dark_override)

            sem_dark = resolve_semantic_colors(cfg.dark.palette, cfg.dark.colors)
            self.assertEqual(sem_dark["brightness"], "F6C177")
            self.assertEqual(sem_dark["hover"], "C4A7E7")

    def test_resolve_active_mode_and_cli_args(self):
        self.assertEqual(resolve_active_mode("light", system_scheme="dark"), "light")
        self.assertEqual(resolve_active_mode("dark", system_scheme="light"), "dark")
        self.assertEqual(resolve_active_mode("auto", system_scheme="dark"), "dark")
        self.assertEqual(resolve_active_mode("auto", system_scheme="light"), "light")

        with patch("src.theme.detect_system_color_scheme", return_value="dark"):
            self.assertEqual(resolve_active_mode("auto"), "dark")

        args = build_parser().parse_args(
            ["run", "--light-css", "/tmp/l.css", "--dark-css", "/tmp/d.css"]
        )
        self.assertEqual((args.light_css, args.dark_css), ("/tmp/l.css", "/tmp/d.css"))

        theme_args = build_parser().parse_args(["theme", "toggle"])
        self.assertEqual((theme_args.command, theme_args.action), ("theme", "toggle"))

    def test_calendar_provider_set_palette_updates_colors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "work").mkdir()
            (root / "work" / "event.ics").write_text(
                "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:1\nSUMMARY:Meet\n"
                "DTSTART:20261207T100000\nDTEND:20261207T110000\nEND:VEVENT\nEND:VCALENDAR\n",
                encoding="utf-8",
            )
            cal_cfg = CalendarConfig(
                directory=str(root),
                category_colors={"work": "base04"},
                palette={"base04": "56949F"},
            )
            provider = CalendarProvider(cal_cfg)
            self.assertEqual(provider.snapshot().calendar_colors["work"], "#56949F")
            snap = provider.set_palette({"base04": "9CCFD8"})
            self.assertEqual(snap.calendar_colors["work"], "#9CCFD8")

    def test_sync_moronix_theme_integrates_with_toggle_and_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "moronix"
            state_dir.mkdir(parents=True)
            (state_dir / "theme").write_text("light\n", encoding="utf-8")

            with patch.dict("os.environ", {"XDG_STATE_HOME": tmp, "NIRI_SOCKET": ""}, clear=False):
                # 1. Neither command available -> False (falls back to local toggle)
                with patch("src.theme.shutil.which", return_value=None):
                    self.assertFalse(sync_moronix_theme("dark", current_mode="light"))

                # 2. Matching state with theme-toggle available -> spawns theme-toggle
                with (
                    patch(
                        "src.theme.shutil.which",
                        side_effect=lambda cmd: f"/bin/{cmd}" if cmd in ("theme-toggle", "theme-set") else None,
                    ),
                    patch("src.theme.subprocess.Popen") as mock_popen,
                ):
                    self.assertTrue(sync_moronix_theme("dark", current_mode="light"))
                    mock_popen.assert_called_once()
                    self.assertEqual(mock_popen.call_args[0][0], ["/bin/theme-toggle"])

                # 3. Mismatched state with theme-set available -> spawns theme-set <target>
                with (
                    patch(
                        "src.theme.shutil.which",
                        side_effect=lambda cmd: f"/bin/{cmd}" if cmd in ("theme-toggle", "theme-set") else None,
                    ),
                    patch("src.theme.subprocess.run") as mock_run,
                    patch("src.theme.threading.Thread") as mock_thread,
                ):
                    mock_thread.side_effect = lambda target, daemon=True: type(
                        "_T", (), {"start": lambda self: target()}
                    )()
                    self.assertTrue(sync_moronix_theme("light", current_mode="dark"))
                    mock_run.assert_called_once()
                    self.assertEqual(mock_run.call_args[0][0], ["/bin/theme-set", "light"])

    def test_bump_color_resolution_and_light_dark_rendering(self):
        self.assertIsNone(resolve_bump_color_css(None))
        self.assertIsNone(resolve_bump_color_css("  "))
        self.assertIsNone(resolve_bump_color_css("#12345"))
        self.assertEqual(resolve_bump_color_css("#eb6f92", opacity=0.94), "rgba(235, 111, 146, 0.94)")
        self.assertEqual(resolve_bump_color_css("F0A", opacity=0.5), "rgba(255, 0, 170, 0.5)")
        self.assertEqual(resolve_bump_color_css("#eb6f9280", opacity=0.94), "rgba(235, 111, 146, 0.502)")
        self.assertEqual(resolve_bump_color_css("rgba(10, 20, 30, 0.6)", opacity=0.94), "rgba(10, 20, 30, 0.6)")
        self.assertEqual(resolve_bump_color_css("red", opacity=0.94), "red")
        self.assertEqual(
            resolve_bump_color_css("base04", palette=DEFAULT_LIGHT_PALETTE, opacity=0.94),
            "rgba(86, 148, 159, 0.94)",
        )
        self.assertEqual(
            resolve_bump_color_css("base04", palette=DEFAULT_DARK_PALETTE, opacity=0.94),
            "rgba(156, 207, 216, 0.94)",
        )

        # Default config falls back to bg00 in rendered stylesheet and emits no .bump override
        default_cfg = load_config("/nonexistent/path/config.json")
        self.assertNotIn(".bump", build_override_css(default_cfg, "light"))
        self.assertIn("rgba(250, 244, 237, 0.94)", render_stylesheet(default_cfg, "light"))
        self.assertIn("rgba(35, 33, 54, 0.94)", render_stylesheet(default_cfg, "dark"))

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "theme-bump.json"
            p.write_text(
                json.dumps(
                    {
                        "opacity": 0.9,
                        "notifications": {"opacity": 0.75},
                        "light": {"colors": {"bump": "#112233"}},
                        "dark": {"colors": {"bump": "base04"}},
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(str(p))

            light_rendered = render_stylesheet(cfg, "light")
            dark_rendered = render_stylesheet(cfg, "dark")
            self.assertIn("rgba(17, 34, 51, 0.9)", light_rendered)
            self.assertIn("rgba(156, 207, 216, 0.9)", dark_rendered)

            light_css = build_override_css(cfg, "light")
            dark_css = build_override_css(cfg, "dark")
            self.assertIn(
                "#island-shell.bump, .edge-tab-shell.bump, .island-shell.bump { background-color: rgba(17, 34, 51, 0.9); }",
                light_css,
            )
            self.assertIn("#notifications-shell.bump { background-color: rgba(17, 34, 51, 0.75); }", light_css)
            self.assertIn(
                "#island-shell.bump, .edge-tab-shell.bump, .island-shell.bump { background-color: rgba(156, 207, 216, 0.9); }",
                dark_css,
            )
            self.assertIn("#notifications-shell.bump { background-color: rgba(156, 207, 216, 0.75); }", dark_css)


if __name__ == "__main__":
    unittest.main()
