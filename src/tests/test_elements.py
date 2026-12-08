"""Tests for the unified Fabric UI element library (`src/ui/elements`)."""

from __future__ import annotations

import unittest


def _require_gtk(testcase: unittest.TestCase):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    if not Gtk.init_check()[0]:
        testcase.skipTest("GTK display not available in sandbox")
    return Gtk


class UnifiedElementsTests(unittest.TestCase):
    def test_button_variants_and_per_instance_style(self):
        _require_gtk(self)
        from src.ui.elements import ElementStyle, UIButton

        short_btn = UIButton(
            label="▶",
            variant="compact",
            style=ElementStyle(min_height=14, border_color="#56949F"),
        )
        tall_btn = UIButton(
            label="03",
            variant="tile",
            style=ElementStyle(min_height=34, min_width=34, border_color="#56949F"),
        )
        self.assertTrue(short_btn.get_style_context().has_class("ui-btn"))
        self.assertTrue(tall_btn.get_style_context().has_class("ui-tile-btn"))
        self.assertIsNotNone(getattr(short_btn, "_ui_css_provider", None))
        self.assertIsNotNone(getattr(tall_btn, "_ui_css_provider", None))

    def test_slider_colors_dimming_icon_and_orientations(self):
        Gtk = _require_gtk(self)
        from src.ui.elements import SliderColors, UISlider

        icon_clicks: list[str] = []
        changes: list[float] = []

        h_slider = UISlider(
            orientation="h",
            value=50.0,
            min_value=0.0,
            max_value=100.0,
            colors=SliderColors(
                trough_color="#DFDAD9",
                fill_color="#56949F",
                dimmed_fill_color="#9893A5",
                knob_color="#575279",
                icon_color="#575279",
            ),
            icon="\uf028",
            on_icon_click=lambda: icon_clicks.append("clicked"),
            on_change=lambda v: changes.append(v),
        )
        self.assertEqual(h_slider.scale.get_orientation(), Gtk.Orientation.HORIZONTAL)
        self.assertFalse(h_slider.dimmed)
        self.assertIsNotNone(h_slider.icon_button)
        assert h_slider.icon_button is not None
        h_slider.icon_button.clicked()
        self.assertEqual(icon_clicks, ["clicked"])

        h_slider.set_dimmed(True)
        self.assertTrue(h_slider.dimmed)
        self.assertTrue(h_slider.scale.get_style_context().has_class("dimmed"))
        self.assertTrue(h_slider.icon_button.get_style_context().has_class("dimmed"))

        v_slider = UISlider(
            orientation="v",
            value=75.0,
            min_value=0.0,
            max_value=100.0,
            length=80,
            icon="☀",
        )
        self.assertEqual(v_slider.scale.get_orientation(), Gtk.Orientation.VERTICAL)
        self.assertTrue(v_slider.scale.get_inverted())
        self.assertIsNotNone(v_slider.icon_label)

    def test_slider_thumb_color_uses_bg00_light_and_fg00_dark(self):
        from pathlib import Path
        from src.main import resolve_slider_thumb_hex

        css_template = (Path(__file__).resolve().parents[1] / "style.css.in").read_text(encoding="utf-8")
        self.assertIn("background-color: #@slider_thumb@;", css_template)

        # Light palette -> bg00
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "EFF1F5", "fg00": "4C4F69"}),
            "EFF1F5",
        )
        # Dark palette -> fg00
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "1E1E2E", "fg00": "CDD6F4"}),
            "CDD6F4",
        )
        # Unspecified palette -> None (does not clobber pre-rendered CSS)
        self.assertIsNone(resolve_slider_thumb_hex({}))

    def test_media_image_cover_scaling_and_cairo_draw(self):
        _require_gtk(self)
        import cairo
        from gi.repository import Gdk, GdkPixbuf
        from src.ui.elements import UIMediaImage

        img = UIMediaImage(size=46, border_radius=10.0, fit="cover")
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 120, 60)
        pb.fill(0x336699FF)
        img.set_pixbuf(pb, fit="cover")
        self.assertFalse(img.placeholder_label.get_visible())

        scaled = img.canvas._get_scaled_pixbuf(40, 40)
        self.assertIsNotNone(scaled)
        assert scaled is not None
        # Cover scaling ensures both dimensions are >= target size.
        self.assertGreaterEqual(scaled.get_width(), 40)
        self.assertGreaterEqual(scaled.get_height(), 40)

        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 46, 46)
        cr = cairo.Context(surf)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0, 0, 46, 46
        img.canvas.size_allocate(rect)
        img.canvas._on_draw(img.canvas, cr)

    def test_card_variants_max_height_scrolling_and_live_resize(self):
        _require_gtk(self)
        from src.ui.elements import UICard, UIPill, UIScrollArea, UIText

        size_calls: list[int] = []
        long_text = " ".join(["Overflowing content line"] * 30)
        body_lbl = UIText(long_text, wrap=True, max_chars=24)

        card = UICard(
            variant="info",
            title="Long Notification",
            pill=UIPill("ACTIVE", variant="online"),
            body=[body_lbl],
            max_width=240,
            max_height=80,
            on_size_changed=lambda: size_calls.append(1),
        )
        self.assertIsInstance(card.scroll_area, UIScrollArea)
        assert card.scroll_area is not None
        self.assertEqual(card.scroll_area.get_max_content_height(), 80)

        # Toggle variant dynamically between info and media
        card.set_variant("media", orientation="h")
        self.assertTrue(card.get_style_context().has_class("card-variant-media"))
        self.assertGreaterEqual(len(size_calls), 1)

        # Live resize by replacing body widgets
        before_count = len(size_calls)
        card.set_body_widgets([UIText("Short")])
        self.assertGreater(len(size_calls), before_count)

    def test_dropdown_and_window_view_orientations(self):
        Gtk = _require_gtk(self)
        from src.services.niri import ColumnGroup, ColumnsSnapshot, WindowInfo
        from src.ui.elements import UIDropdownList, UIWindowView, UIText

        dd_h = UIDropdownList(
            name="test-dd",
            title_text="TOOLS",
            collapse_label="tools",
            orientation="h",
            default_collapsed=True,
        )
        dd_h.list_box.add(UIText("Item"))
        dd_h.reveal()
        self.assertTrue(dd_h.collapsed)
        dd_h.toggle_collapsed()
        self.assertFalse(dd_h.collapsed)
        self.assertEqual(dd_h.get_orientation(), Gtk.Orientation.HORIZONTAL)

        win = WindowInfo(
            id=1, title="Editor", app_id="foot", pid=10, workspace_id=1,
            is_focused=True, is_floating=False, is_urgent=False, col=1, row=1,
        )
        snap = ColumnsSnapshot(
            workspace_id=1,
            output="eDP-1",
            columns=(ColumnGroup(index=1, windows=(win,), is_focused=True, has_urgent=False, primary_window_id=1),),
            floating_windows=(),
        )
        wv_v = UIWindowView(orientation="v", on_focus_window=lambda _id: None)
        self.assertTrue(wv_v.refresh(snap))
        self.assertEqual(wv_v.icons_row.get_orientation(), Gtk.Orientation.VERTICAL)

    def test_expanded_only_widget_opens_on_click_not_hover(self):
        _require_gtk(self)
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.elements import UIText
        from src.ui.module_base import ModuleContext
        from src.ui.shell import EdgeWidgetModule, IslandModuleWindow

        class ExpandedOnlyModule(EdgeWidgetModule):
            module_id = "expanded-only"
            has_preview = False
            expandable = True

            def build_expanded(self, _ctx: ModuleContext):
                return UIText("Expanded Body")

        tc = EdgeTabConfig(edge="left", anchor="top left", bump_width=80, bump_depth=5, hover_delay_ms=0)
        cfg = IslandConfig(reduced_motion=True)
        niri = NiriIntegration(start_stream=False)
        win = IslandModuleWindow(module=ExpandedOnlyModule(), config=cfg, tab_config=tc, niri=niri)
        try:
            self.assertEqual(win.bump_view.get_size_request(), (5, 80))
            self.assertIsNone(win.preview_box)
            # Hovering bump does NOT transition to preview or expanded.
            win.state.set_hovered(True)
            self.assertEqual(win.state.mode, EdgeTabMode.BUMP)
            # Clicking bump opens expanded directly.
            win.state.click_bump_or_preview()
            self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            # Clicking header collapses back to bump.
            win.show_preview_from_action()
            self.assertEqual(win.state.mode, EdgeTabMode.BUMP)
        finally:
            win.shutdown()

    def test_uitext_ellipsized_scroll_modes(self):
        Gtk = _require_gtk(self)
        from types import SimpleNamespace
        from src.ui.elements import (
            UIText,
            get_global_ellipsize_scroll_mode,
            set_global_ellipsize_scroll_mode,
        )

        win = Gtk.Window()
        box = Gtk.Box()
        win.add(box)
        try:
            lbl = UIText(
                "Extremely long song or notification title that overflows narrow container bounds",
                ellipsize=True,
                max_width_chars=12,
            )
            lbl.set_size_request(70, 20)
            box.pack_start(lbl, False, False, 0)
            win.show_all()
            win.resize(80, 30)
            while Gtk.events_pending():
                Gtk.main_iteration()

            self.assertEqual(get_global_ellipsize_scroll_mode(), "always")
            self.assertGreater(lbl._measure_unwrapped()[1], 70)
            self.assertTrue(lbl._should_animate_scroll())

            # Ticks advance offset past initial dwell when overflowing in 'always' mode.
            for _ in range(lbl._SCROLL_INITIAL_DWELL_TICKS + 3):
                self.assertTrue(lbl._on_scroll_tick())
            self.assertGreater(lbl._scroll_offset, 0.0)

            # Global 'hover' mode only animates while hovered.
            set_global_ellipsize_scroll_mode("hover")
            self.assertFalse(lbl._should_animate_scroll())
            self.assertEqual(lbl._scroll_offset, 0.0)

            lbl._on_hover_enter(lbl, SimpleNamespace(detail=0))
            self.assertTrue(lbl._should_animate_scroll())
            for _ in range(lbl._SCROLL_INITIAL_DWELL_TICKS + 3):
                self.assertTrue(lbl._on_scroll_tick())
            self.assertGreater(lbl._scroll_offset, 0.0)

            lbl._on_hover_leave(lbl, SimpleNamespace(detail=0))
            self.assertFalse(lbl._should_animate_scroll())

            # Global 'never' disables even on hover.
            set_global_ellipsize_scroll_mode("never")
            lbl._on_hover_enter(lbl, SimpleNamespace(detail=0))
            self.assertFalse(lbl._should_animate_scroll())
        finally:
            set_global_ellipsize_scroll_mode("always")
            win.destroy()


if __name__ == "__main__":
    unittest.main()
