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

    def test_slider_thumb_color_uses_highest_contrast_foreground(self):
        Gtk = _require_gtk(self)
        import cairo
        from pathlib import Path
        from gi.repository import Gdk
        from src.config import load_config
        from src.main import resolve_slider_thumb_hex
        from src.theme import build_override_css, render_stylesheet, resolve_slider_thumb_hover_hex
        from src.ui.elements import SliderColors, UISlider

        css_template = (Path(__file__).resolve().parents[1] / "style.css.in").read_text(encoding="utf-8")
        self.assertIn("background-image: none;", css_template)
        self.assertIn("background-color: #@slider_thumb@;", css_template)
        self.assertIn("background-color: #@slider_thumb_hover@;", css_template)
        self.assertIn("background-color: #@base02@;", css_template)

        # Light palette with fg02 -> highest-contrast foreground (fg02)
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "FAF4ED", "fg00": "575279", "fg02": "393552"}),
            "393552",
        )
        # Dark palette with fg02 -> highest-contrast foreground (fg02)
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "232136", "fg00": "E0DEF4", "fg02": "FAF4ED"}),
            "FAF4ED",
        )
        # Partial light/dark palettes without fg02 -> fall back to fg00
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "EFF1F5", "fg00": "4C4F69"}),
            "4C4F69",
        )
        self.assertEqual(
            resolve_slider_thumb_hex({"bg00": "1E1E2E", "fg00": "CDD6F4"}),
            "CDD6F4",
        )
        # Unspecified palette -> None (does not clobber pre-rendered CSS)
        self.assertIsNone(resolve_slider_thumb_hex({}))

        # Hover variant is darker than the resting thumb for both light and dark modes
        self.assertEqual(resolve_slider_thumb_hover_hex("393552"), "1C1A29")
        self.assertEqual(resolve_slider_thumb_hover_hex("FAF4ED"), "A29E9A")

        def _sample_center(win):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            alloc = win.get_allocation()
            win.size_allocate(alloc)
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
            cr = cairo.Context(surf)
            win.draw(cr)
            surf.flush()
            data = surf.get_data()
            stride = surf.get_stride()
            y = alloc.height // 2
            return {
                (data[y * stride + x * 4 + 2], data[y * stride + x * 4 + 1], data[y * stride + x * 4])
                for x in range(alloc.width // 2 - 15, alloc.width // 2 + 15)
            }

        # Verify GTK actually renders resting, darker hover, and active (base02) thumb colors
        cfg = load_config("/nonexistent/path/config.json")
        screen = Gdk.Screen.get_default()
        pointer_dev = Gdk.Display.get_default().get_default_seat().get_pointer()
        cases = (
            ("light", (0x39, 0x35, 0x52), (0x1C, 0x1A, 0x29), (0x28, 0x69, 0x83)),
            ("dark", (0xFA, 0xF4, 0xED), (0xA2, 0x9E, 0x9A), (0x3E, 0x8F, 0xB0)),
        )
        for mode, rest_rgb, hover_rgb, active_rgb in cases:
            css = render_stylesheet(cfg, mode) + "\n" + build_override_css(cfg, mode, reduced_motion=True)
            provider = Gtk.CssProvider()
            provider.load_from_data(css.encode("utf-8"))
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
                )
            try:
                slider = UISlider(value=50.0, min_value=0.0, max_value=100.0, length=200)
                slider.get_style_context().add_class("reduced-motion")
                win = Gtk.OffscreenWindow()
                win.set_size_request(220, 30)
                win.add(slider)
                win.show_all()
                self.assertIn(rest_rgb, _sample_center(win))

                # Hovering over the slider darkens the thumb (without enlarging it)
                scale_alloc = slider.scale.get_allocation()
                ev_win = win.get_window().get_children()[0]
                cx = scale_alloc.width / 2.0
                cy = scale_alloc.height / 2.0

                ev_enter = Gdk.Event.new(Gdk.EventType.ENTER_NOTIFY)
                ev_enter.window = ev_win
                ev_enter.x = cx
                ev_enter.y = cy
                ev_enter.mode = Gdk.CrossingMode.NORMAL
                ev_enter.detail = Gdk.NotifyType.ANCESTOR
                ev_enter.set_device(pointer_dev)
                ev_enter.time = 90
                slider.scale.event(ev_enter)

                ev_hover = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
                ev_hover.window = ev_win
                ev_hover.x = cx
                ev_hover.y = cy
                ev_hover.set_device(pointer_dev)
                ev_hover.time = 100
                slider.scale.event(ev_hover)
                self.assertIn(hover_rgb, _sample_center(win))

                # Clicking and dragging switches the thumb to active/green (base02)
                ev_press = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
                ev_press.window = ev_win
                ev_press.x = cx
                ev_press.y = cy
                ev_press.button = 1
                ev_press.set_device(pointer_dev)
                ev_press.time = 110
                slider.scale.event(ev_press)
                self.assertIn(active_rgb, _sample_center(win))

                ev_drag = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
                ev_drag.window = ev_win
                ev_drag.x = cx + 2.0
                ev_drag.y = cy
                ev_drag.state = Gdk.ModifierType.BUTTON1_MASK
                ev_drag.set_device(pointer_dev)
                ev_drag.time = 120
                slider.scale.event(ev_drag)
                self.assertIn(active_rgb, _sample_center(win))
            finally:
                if screen is not None:
                    Gtk.StyleContext.remove_provider_for_screen(screen, provider)

        # SliderColors supports distinct knob_hover_color and knob_active_color
        custom = UISlider(
            value=50.0,
            colors=SliderColors(
                knob_color="#EEEEEE",
                knob_hover_color="#777777",
                knob_active_color="#22AA44",
            ),
        )
        self.assertIsNotNone(getattr(custom.scale, "_ui_css_provider", None))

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

            self.assertEqual(get_global_ellipsize_scroll_mode(), "hover")
            self.assertGreater(lbl._measure_unwrapped()[1], 70)
            self.assertFalse(lbl._should_animate_scroll())

            # Global 'hover' mode only animates while hovered.
            lbl._on_hover_enter(lbl, SimpleNamespace(detail=0))
            self.assertTrue(lbl._should_animate_scroll())
            for _ in range(lbl._SCROLL_INITIAL_DWELL_TICKS + 3):
                self.assertTrue(lbl._on_scroll_tick())
            self.assertGreater(lbl._scroll_offset, 0.0)

            lbl._on_hover_leave(lbl, SimpleNamespace(detail=0))
            self.assertFalse(lbl._should_animate_scroll())

            # Ticks advance offset past initial dwell when overflowing in 'always' mode.
            set_global_ellipsize_scroll_mode("always")
            self.assertTrue(lbl._should_animate_scroll())
            for _ in range(lbl._SCROLL_INITIAL_DWELL_TICKS + 3):
                self.assertTrue(lbl._on_scroll_tick())
            self.assertGreater(lbl._scroll_offset, 0.0)

            # Global 'never' disables even on hover.
            set_global_ellipsize_scroll_mode("never")
            lbl._on_hover_enter(lbl, SimpleNamespace(detail=0))
            self.assertFalse(lbl._should_animate_scroll())
        finally:
            set_global_ellipsize_scroll_mode("hover")
            win.destroy()

    def test_slider_click_and_drag_tracks_cursor_precisely(self):
        Gtk = _require_gtk(self)
        from gi.repository import Gdk
        from src.config import load_config
        from src.theme import build_override_css, render_stylesheet
        from src.ui.elements import UISlider

        cfg = load_config("/nonexistent")
        css = render_stylesheet(cfg, "light") + "\n" + build_override_css(cfg, "light", reduced_motion=True)
        prov = Gtk.CssProvider()
        prov.load_from_data(css.encode("utf-8"))
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(screen, prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        try:
            pointer = Gdk.Display.get_default().get_default_seat().get_pointer()

            # 1. Horizontal slider with icon: off-thumb clicks & drags stay centered on cursor; on-thumb grabs preserve offset
            h_slider = UISlider(icon="\uf028", value=0.0, min_value=0.0, max_value=100.0, length=200)
            win = Gtk.OffscreenWindow()
            win.set_size_request(280, 40)
            win.add(h_slider)
            win.show_all()
            try:
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
                alloc = h_slider.scale.get_allocation()
                ev_win = win.get_window().get_children()[0]
                cy = alloc.height / 2.0

                for click_x in (40.0, 120.0, 200.0):
                    h_slider.set_value(0.0)
                    win.size_allocate(win.get_allocation())
                    ev_p = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
                    ev_p.window = ev_win
                    ev_p.x = click_x
                    ev_p.y = cy
                    ev_p.button = 1
                    ev_p.set_device(pointer)
                    ev_p.time = 100
                    h_slider.scale.event(ev_p)
                    win.size_allocate(win.get_allocation())
                    sr = h_slider.scale.get_slider_range()
                    self.assertLessEqual(abs((sr[0] + sr[1]) * 0.5 - click_x), 1.0)
                    self.assertAlmostEqual(
                        h_slider._value_to_thumb_center(h_slider.get_value()), click_x, places=4
                    )

                    for drag_x in (click_x + 25.0, click_x - 15.0):
                        ev_m = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
                        ev_m.window = ev_win
                        ev_m.x = drag_x
                        ev_m.y = cy
                        ev_m.state = Gdk.ModifierType.BUTTON1_MASK
                        ev_m.set_device(pointer)
                        ev_m.time = 110
                        h_slider.scale.event(ev_m)
                        win.size_allocate(win.get_allocation())
                        sr = h_slider.scale.get_slider_range()
                        self.assertLessEqual(abs((sr[0] + sr[1]) * 0.5 - drag_x), 1.0)
                        self.assertAlmostEqual(
                            h_slider._value_to_thumb_center(h_slider.get_value()), drag_x, places=4
                        )

                    ev_r = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE)
                    ev_r.window = ev_win
                    ev_r.x = click_x
                    ev_r.y = cy
                    ev_r.button = 1
                    ev_r.state = Gdk.ModifierType.BUTTON1_MASK
                    ev_r.set_device(pointer)
                    ev_r.time = 120
                    h_slider.scale.event(ev_r)

                # On-thumb grab preserves offset without snapping and tracks 1:1
                h_slider.set_value(50.0)
                win.size_allocate(win.get_allocation())
                sr0 = h_slider.scale.get_slider_range()
                c0 = (sr0[0] + sr0[1]) * 0.5
                ev_p2 = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
                ev_p2.window = ev_win
                ev_p2.x = c0 + 3.0
                ev_p2.y = cy
                ev_p2.button = 1
                ev_p2.set_device(pointer)
                ev_p2.time = 200
                h_slider.scale.event(ev_p2)
                win.size_allocate(win.get_allocation())
                sr1 = h_slider.scale.get_slider_range()
                self.assertEqual((sr1[0] + sr1[1]) * 0.5, c0)

                ev_m2 = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
                ev_m2.window = ev_win
                ev_m2.x = c0 + 33.0
                ev_m2.y = cy
                ev_m2.state = Gdk.ModifierType.BUTTON1_MASK
                ev_m2.set_device(pointer)
                ev_m2.time = 210
                h_slider.scale.event(ev_m2)
                win.size_allocate(win.get_allocation())
                sr2 = h_slider.scale.get_slider_range()
                self.assertLessEqual(abs((sr2[0] + sr2[1]) * 0.5 - (c0 + 30.0)), 1.0)
                self.assertAlmostEqual(
                    h_slider._value_to_thumb_center(h_slider.get_value()), c0 + 30.0, places=4
                )
            finally:
                win.destroy()

            # 2. Vertical inverted slider: off-thumb click & drag stay centered on cursor
            v_slider = UISlider(orientation="v", value=0.0, min_value=0.0, max_value=100.0, length=200)
            v_win = Gtk.OffscreenWindow()
            v_win.set_size_request(40, 240)
            v_win.add(v_slider)
            v_win.show_all()
            try:
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
                v_alloc = v_slider.scale.get_allocation()
                v_ev_win = v_win.get_window().get_children()[0]
                cx = v_alloc.width / 2.0

                ev_vp = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
                ev_vp.window = v_ev_win
                ev_vp.x = cx
                ev_vp.y = 80.0
                ev_vp.button = 1
                ev_vp.set_device(pointer)
                ev_vp.time = 300
                v_slider.scale.event(ev_vp)
                v_win.size_allocate(v_win.get_allocation())
                vsr = v_slider.scale.get_slider_range()
                self.assertLessEqual(abs((vsr[0] + vsr[1]) * 0.5 - 80.0), 1.0)
                self.assertAlmostEqual(
                    v_slider._value_to_thumb_center(v_slider.get_value()), 80.0, places=4
                )

                ev_vm = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
                ev_vm.window = v_ev_win
                ev_vm.x = cx
                ev_vm.y = 140.0
                ev_vm.state = Gdk.ModifierType.BUTTON1_MASK
                ev_vm.set_device(pointer)
                ev_vm.time = 310
                v_slider.scale.event(ev_vm)
                v_win.size_allocate(v_win.get_allocation())
                vsr = v_slider.scale.get_slider_range()
                self.assertLessEqual(abs((vsr[0] + vsr[1]) * 0.5 - 140.0), 1.0)
                self.assertAlmostEqual(
                    v_slider._value_to_thumb_center(v_slider.get_value()), 140.0, places=4
                )
            finally:
                v_win.destroy()
        finally:
            if screen is not None:
                Gtk.StyleContext.remove_provider_for_screen(screen, prov)


if __name__ == "__main__":
    unittest.main()
