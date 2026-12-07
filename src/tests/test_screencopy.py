"""Tests for Wayland screencopy pixel conversion, off-screen caching, and UI preview integration."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from src.services.niri import NiriState, apply_niri_event
from src.services.screencopy import (
    WL_SHM_FORMAT_ABGR8888,
    WL_SHM_FORMAT_XRGB8888,
    WindowPreviewService,
    shm_bytes_to_scaled_pixbuf,
)


def _require_gtk(testcase: unittest.TestCase):
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        if not Gtk.init_check([])[0]:
            testcase.skipTest("No display available for GTK tests")
        return Gtk
    except Exception as exc:
        testcase.skipTest(f"GTK unavailable: {exc}")


class ScreencopyAndCacheTests(unittest.TestCase):
    def test_shm_pixel_conversion_and_y_invert(self):
        # XRGB8888 little-endian B,G,R,X -> red top half, blue bottom half
        w, h = 100, 80
        stride = w * 4
        top_row = bytes([10, 20, 240, 0] * w)  # B=10, G=20, R=240
        bot_row = bytes([230, 30, 15, 0] * w)  # B=230, G=30, R=15
        raw = top_row * (h // 2) + bot_row * (h // 2)

        pb = shm_bytes_to_scaled_pixbuf(raw, WL_SHM_FORMAT_XRGB8888, w, h, stride, flags=0, max_width=50, max_height=40)
        self.assertIsNotNone(pb)
        assert pb is not None
        self.assertEqual((pb.get_width(), pb.get_height()), (50, 40))
        pixels = pb.get_pixels()
        # Top-left pixel should be red-dominant
        self.assertGreater(pixels[0], 200)
        self.assertLess(pixels[2], 30)

        # Y_INVERT flips bottom blue row to top
        pb_inv = shm_bytes_to_scaled_pixbuf(raw, WL_SHM_FORMAT_XRGB8888, w, h, stride, flags=1, max_width=50, max_height=40)
        assert pb_inv is not None
        px_inv = pb_inv.get_pixels()
        self.assertLess(px_inv[0], 30)
        self.assertGreater(px_inv[2], 200)

        # ABGR8888 byte order preserves RGBA
        abgr_row = bytes([210, 40, 25, 255] * w)
        pb_abgr = shm_bytes_to_scaled_pixbuf(abgr_row * h, WL_SHM_FORMAT_ABGR8888, w, h, stride, flags=0, max_width=50, max_height=40)
        assert pb_abgr is not None
        px_a = pb_abgr.get_pixels()
        self.assertGreater(px_a[0], 190)
        self.assertLess(px_a[2], 40)

    def test_service_caches_offscreen_windows_and_prunes_closed(self):
        from gi.repository import GLib

        def _pump(ms: int = 80) -> None:
            loop = GLib.MainLoop()
            GLib.timeout_add(ms, lambda: (loop.quit(), False)[1])
            loop.run()

        st = NiriState()
        st, _ = apply_niri_event(
            st,
            {"OutputsChanged": {"outputs": {"eDP-1": {"name": "eDP-1", "logical": {"x": 0, "y": 0, "width": 1440, "height": 960, "scale": 1.0}}}}},
        )
        st, _ = apply_niri_event(
            st,
            {"WorkspacesChanged": {"workspaces": [{"id": 1, "idx": 1, "output": "eDP-1", "is_focused": True, "is_active": True, "active_window_id": 101}, {"id": 2, "idx": 2, "output": "eDP-1", "is_focused": False, "is_active": False, "active_window_id": None}]}},
        )
        st, _ = apply_niri_event(
            st,
            {"WindowsChanged": {"windows": [{"id": 101, "title": "Editor", "app_id": "kitty", "workspace_id": 1, "is_focused": True, "is_floating": False, "layout": {"pos_in_scrolling_layout": [1, 1], "tile_size": [1420.0, 940.0], "window_size": [1420, 940]}}]}},
        )

        # Fake screencopy buffer returning solid green XRGB8888 frames
        bw, bh = 200, 120
        fake_raw = bytes([20, 220, 30, 0] * (bw * bh))

        svc = WindowPreviewService(settle_delay_ms=20, cache_refresh_ms=5000, live_interval_ms=80)
        svc._latest_state = st
        updated: list[int] = []
        svc.subscribe(lambda wid: updated.append(wid))
        try:
            with patch.object(
                svc._client,
                "capture_output_region",
                return_value=(fake_raw, WL_SHM_FORMAT_XRGB8888, bw, bh, bw * 4, 0),
            ):
                svc.start()
                svc.on_niri_state(st)
                _pump(120)

                pb1, live1 = svc.get_preview(101, st)
                self.assertIsNotNone(pb1)
                self.assertTrue(live1)
                self.assertIn(101, updated)

                # Switch away to workspace 2 -> window 101 moves off display, cache must remain!
                st_ws2, _ = apply_niri_event(st, {"WorkspaceActivated": {"id": 2, "focused": True}})
                svc.on_niri_state(st_ws2)
                _pump(60)
                pb_cached, live2 = svc.get_preview(101, st_ws2)
                self.assertIsNotNone(pb_cached)
                self.assertFalse(live2)

                # Closing window 101 prunes cache
                st_closed, _ = apply_niri_event(st_ws2, {"WindowClosed": {"id": 101}})
                svc.on_niri_state(st_closed)
                pb_gone, _ = svc.get_preview(101, st_closed)
                self.assertIsNone(pb_gone)
        finally:
            svc.shutdown()

    def test_window_view_updates_live_and_cached_thumbnails_in_place(self):
        _require_gtk(self)
        import cairo
        from gi.repository import Gdk, GLib, Gtk
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.ui.columns_tab import ColumnsModule
        from src.ui.shell import IslandModuleWindow

        def _pump(ms: int = 80) -> None:
            loop = GLib.MainLoop()
            GLib.timeout_add(ms, lambda: (loop.quit(), False)[1])
            loop.run()

        prov = Gtk.CssProvider()
        prov.load_from_data(
            b".win-preview-thumb { background-color: #222222; border: 3px solid #888888; border-radius: 8px; }"
        )
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(screen, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        niri = NiriIntegration(start_stream=False)
        st, _ = apply_niri_event(
            niri.state,
            {"OutputsChanged": {"outputs": {"eDP-1": {"name": "eDP-1", "logical": {"x": 0, "y": 0, "width": 1440, "height": 960, "scale": 1.0}}}}},
        )
        st, _ = apply_niri_event(
            st,
            {"WorkspacesChanged": {"workspaces": [{"id": 1, "idx": 1, "output": "eDP-1", "is_focused": True, "is_active": True, "active_window_id": 55}]}},
        )
        st, _ = apply_niri_event(
            st,
            {"WindowsChanged": {"windows": [{"id": 55, "title": "Terminal", "app_id": "foot", "workspace_id": 1, "is_focused": True, "is_floating": False, "layout": {"pos_in_scrolling_layout": [1, 1], "tile_size": [1420.0, 940.0], "window_size": [1420, 940]}}]}},
        )
        niri._state = st

        bw, bh = 160, 100
        # BGRX [20, 40, 230, 0] -> RGB [230, 40, 20] -> Cairo ARGB32 little-endian [20, 40, 230, 255]
        frame1 = bytes([20, 40, 230, 0] * (bw * bh))
        svc = WindowPreviewService(niri=niri, settle_delay_ms=20, cache_refresh_ms=5000, live_interval_ms=80)
        cfg = IslandConfig(reduced_motion=True)
        col_mod = ColumnsModule(preview_service=svc)
        col_win = IslandModuleWindow(
            module=col_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top left", margin_left=48, bump_width=200),
            niri=niri,
        )
        try:
            with patch.object(
                svc._client,
                "capture_output_region",
                return_value=(frame1, WL_SHM_FORMAT_XRGB8888, bw, bh, bw * 4, 0),
            ):
                svc.start()
                svc.on_niri_state(st)
                col_mod.refresh(st)
                col_win.show_preview_from_action()
                assert col_mod.view is not None
                bar = col_mod.view.bar

                bar._on_win_enter(55)
                card_before = bar._preview_card_inner
                thumb_before = bar._preview_thumb
                mockup_before = bar._preview_mockup
                self.assertIsNotNone(thumb_before)
                self.assertIsNotNone(mockup_before)
                assert card_before is not None and thumb_before is not None and mockup_before is not None
                # Text uses full card width (leading slot hidden, no artificial narrow char cap)
                self.assertFalse(card_before.leading_slot.get_visible())
                self.assertEqual(card_before.title_label.get_max_width_chars(), -1)
                self.assertEqual(card_before.subtitle_label.get_max_width_chars(), -1)
                # Before capture finishes, generic window mockup fills preview directly without a box around it
                self.assertTrue(mockup_before.get_visible())
                self.assertTrue(thumb_before.canvas._mockup_mode)
                self.assertIsNone(thumb_before.canvas._source_pixbuf)
                rect_pre = Gdk.Rectangle()
                rect_pre.x, rect_pre.y, rect_pre.width, rect_pre.height = 0, 0, 218, 136
                thumb_before.canvas.size_allocate(rect_pre)
                surf_pre = cairo.ImageSurface(cairo.FORMAT_ARGB32, 218, 136)
                thumb_before.canvas._on_draw(thumb_before.canvas, cairo.Context(surf_pre))
                surf_pre.flush()
                buf_pre = bytes(surf_pre.get_data())
                stride_pre = surf_pre.get_stride()
                # Outer single gray border drawn cleanly around the mockup; rounded corner stays transparent
                self.assertEqual(list(buf_pre[68 * stride_pre + 1 * 4 : 68 * stride_pre + 2 * 4]), [136, 136, 136, 255])
                self.assertEqual(buf_pre[3], 0)
                _pump(120)

                # Live capture updates pixbuf in place, hides mockup, and fills box using cover fit
                self.assertIs(bar._preview_card_inner, card_before)
                self.assertIs(bar._preview_thumb, thumb_before)
                self.assertFalse(mockup_before.get_visible())
                self.assertFalse(thumb_before.canvas._mockup_mode)
                self.assertEqual(thumb_before.canvas._fit, "cover")
                self.assertIsNotNone(thumb_before.canvas._source_pixbuf)
                self.assertIn("live", card_before.subtitle_label.get_text())

                rect = Gdk.Rectangle()
                rect.x, rect.y, rect.width, rect.height = 0, 0, 218, 136
                thumb_before.canvas.size_allocate(rect)
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 218, 136)
                cr = cairo.Context(surf)
                thumb_before.canvas._on_draw(thumb_before.canvas, cr)
                surf.flush()
                buf = bytes(surf.get_data())
                stride = surf.get_stride()
                # Interior pixel filled up to border edge (4px in) and gray border at x=1; rounded corner outside
                inside_off = 68 * stride + 4 * 4
                border_off = 68 * stride + 1 * 4
                corner_off = 0
                self.assertEqual(list(buf[inside_off : inside_off + 4]), [20, 40, 230, 255])
                self.assertEqual(list(buf[border_off : border_off + 4]), [136, 136, 136, 255])
                self.assertEqual(buf[corner_off + 3], 0)
        finally:
            if screen is not None:
                Gtk.StyleContext.remove_provider_for_screen(screen, prov)
            col_win.shutdown()
            svc.shutdown()
            niri.shutdown()

    def test_display_card_live_render_updates_and_stops_when_collapsed(self):
        _require_gtk(self)
        from gi.repository import GLib
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.display import DisplaySnapshot, OutputInfo
        from src.services.niri import NiriIntegration
        from src.ui.audio_visual_tab import AudioVisualModule, DISPLAY_PREVIEW_HEIGHT
        from src.ui.shell import IslandModuleWindow

        def _pump_until(cond, timeout_ms: int = 800) -> None:
            loop = GLib.MainLoop()
            done = {"timed_out": False}

            def _check() -> bool:
                if cond():
                    loop.quit()
                    return False
                return True

            def _timeout() -> bool:
                done["timed_out"] = True
                loop.quit()
                return False

            tid = GLib.timeout_add(10, _check)
            gid = GLib.timeout_add(timeout_ms, _timeout)
            loop.run()
            GLib.source_remove(tid)
            if not done["timed_out"]:
                GLib.source_remove(gid)

        niri = NiriIntegration(start_stream=False)
        bw, bh = 160, 100
        frame1 = bytes([30, 190, 50, 0] * (bw * bh))
        svc = WindowPreviewService(niri=niri, settle_delay_ms=20, cache_refresh_ms=5000, live_interval_ms=80)
        cfg = IslandConfig(reduced_motion=True)
        av_mod = AudioVisualModule(preview_service=svc)
        av_win = IslandModuleWindow(
            module=av_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top right", bump_width=200),
            niri=niri,
        )
        try:
            assert av_mod.display_service is not None
            av_mod.display_service.snapshot = lambda: DisplaySnapshot(  # type: ignore[method-assign]
                outputs=(
                    OutputInfo("eDP-1", make="BOE", model="Panel", width=2880, height=1920, is_focused=True),
                ),
                recording=False,
                recording_path=None,
                recording_elapsed_s=0,
                recorder_available=True,
            )
            with patch.object(
                svc._client,
                "capture_output",
                return_value=(frame1, WL_SHM_FORMAT_XRGB8888, bw, bh, bw * 4, 0),
            ):
                av_win.open_expanded_from_action()
                assert av_mod.visual_display_view is not None
                card = av_mod.visual_display_view.display_cards["eDP-1"]
                self.assertTrue(card.preview_mockup.get_visible())
                self.assertTrue(card.preview_thumb.canvas._mockup_mode)
                self.assertEqual(svc._live_outputs, ("eDP-1",))

                _pump_until(lambda: card.preview_thumb.canvas._source_pixbuf is not None)

                self.assertFalse(card.preview_mockup.get_visible())
                self.assertFalse(card.preview_thumb.canvas._mockup_mode)
                self.assertEqual(card.preview_thumb.canvas._fit, "cover")
                self.assertIsNotNone(card.preview_thumb.canvas._source_pixbuf)
                self.assertEqual(card.preview_thumb.get_size_request()[1], DISPLAY_PREVIEW_HEIGHT)

                # Collapsing Visual Display section stops live output polling
                av_mod.visual_display_view.toggle_collapsed()
                self.assertEqual(svc._live_outputs, ())

                # Expanding Visual Display resumes live output polling
                av_mod.visual_display_view.toggle_collapsed()
                self.assertEqual(svc._live_outputs, ("eDP-1",))

                # Collapsing AudioVisual tab stops live output polling
                av_win.hide_to_bump()
                self.assertEqual(svc._live_outputs, ())
        finally:
            av_win.shutdown()
            svc.shutdown()
            niri.shutdown()


if __name__ == "__main__":
    unittest.main()
