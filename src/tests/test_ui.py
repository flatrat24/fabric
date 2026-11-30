"""Widget-level GTK tests for workspaces flyout, MPRIS/MPD art click, and audio outputs."""

from __future__ import annotations

import unittest


def _require_gtk(testcase: unittest.TestCase):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    if not Gtk.init_check()[0]:
        testcase.skipTest("GTK display not available in sandbox")
    return Gtk


def _pump_main_loop(max_iterations: int = 50) -> None:
    """Drain pending GLib sources so deferred (idle) UI work runs."""
    from gi.repository import GLib

    ctx = GLib.MainContext.default()
    for _ in range(max_iterations):
        if not ctx.iteration(False):
            break


def _collect_labels(widget) -> list[str]:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    labels: list[str] = []
    if isinstance(widget, Gtk.Label):
        labels.append(widget.get_label())
    if hasattr(widget, "get_children"):
        for ch in widget.get_children():
            labels.extend(_collect_labels(ch))
    return labels


class UiWidgetTests(unittest.TestCase):
    def test_workspaces_empty_never_expands_and_occupied_expands_in_place(self):
        Gtk = _require_gtk(self)
        from src.services.niri import NiriState, apply_niri_event
        from src.ui.workspaces_tab import WorkspacesTabView

        state = NiriState()
        state, _ = apply_niri_event(
            state,
            {
                "WorkspacesChanged": {
                    "workspaces": [
                        {
                            "id": 1,
                            "idx": 1,
                            "name": None,
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": True,
                            "is_focused": True,
                            "active_window_id": 10,
                        },
                        {
                            "id": 2,
                            "idx": 2,
                            "name": None,
                            "output": "eDP-1",
                            "is_urgent": False,
                            "is_active": False,
                            "is_focused": False,
                            "active_window_id": None,
                        },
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
                            "title": "Terminal",
                            "app_id": "foot",
                            "workspace_id": 1,
                            "is_focused": True,
                            "is_floating": False,
                            "is_urgent": False,
                            "layout": {"pos_in_scrolling_layout": [1, 1]},
                        }
                    ]
                }
            },
        )

        view = WorkspacesTabView(
            on_focus_workspace=lambda _id: None,
            on_focus_window=lambda _id: None,
            reduced_motion=True,
            transition_ms=0,
        )
        view.refresh(state, state.workspaces_snapshot())
        base_w = view.get_preferred_width()[1]

        # Hovering empty workspace 2 must not reveal flyout or show an "Empty" label.
        view._on_ws_enter(2)
        self.assertFalse(view.flyout_revealer.get_reveal_child())
        self.assertFalse(view.flyout_revealer.get_visible())
        self.assertNotIn("Empty", _collect_labels(view))

        # Hovering occupied workspace 1 expands flyout and increases preferred width.
        view._on_ws_enter(1)
        self.assertTrue(view.flyout_revealer.get_reveal_child())
        self.assertTrue(view.flyout_revealer.get_visible())
        expanded_w = view.get_preferred_width()[1]
        self.assertGreater(expanded_w, base_w)

        # Moving directly onto empty workspace 2 collapses the flyout immediately.
        view._on_ws_enter(2)
        self.assertFalse(view.flyout_revealer.get_reveal_child())

        # Focus state changes update ws_buttons in-place without destroying button instances.
        btn1_before = view._ws_buttons[1]
        state2, _ = apply_niri_event(state, {"WorkspaceActivated": {"id": 2, "focused": True}})
        view.refresh(state2, state2.workspaces_snapshot())
        self.assertIs(view._ws_buttons[1], btn1_before)
        self.assertFalse(view._ws_buttons[1].get_style_context().has_class("focused"))
        self.assertTrue(view._ws_buttons[2].get_style_context().has_class("focused"))

    def test_player_art_click_only_for_mpris_and_sources_switcher(self):
        _require_gtk(self)
        from src.services.mpd import MpdState
        from src.services.mpris import MprisSourceSummary, MprisState
        from src.ui.modules import PlayerSectionView

        art_clicks: list[str] = []
        selected_sources: list[str] = []

        mpris_view = PlayerSectionView(
            on_previous=lambda: None,
            on_play_pause=lambda: None,
            on_next=lambda: None,
            on_seek=lambda _f: None,
            on_art_click=lambda: art_clicks.append("mpris"),
            on_select_source=lambda bn: selected_sources.append(bn),
        )
        src1 = MprisSourceSummary("org.mpris.MediaPlayer2.firefox", "Firefox", "Playing", "Vid 1", "", selected=True)
        src2 = MprisSourceSummary("org.mpris.MediaPlayer2.spotify", "Spotify", "Paused", "Song", "Artist", selected=False)
        mpris_view.refresh(
            MprisState(
                has_player=True,
                bus_name=src1.bus_name,
                player_name="Firefox",
                playback_status="Playing",
                title="Vid 1",
                sources=(src1, src2),
            )
        )
        self.assertTrue(mpris_view.art_button.get_style_context().has_class("clickable"))
        self.assertTrue(mpris_view.sources_row.get_visible())
        self.assertEqual(len(mpris_view.sources_row.get_children()), 2)
        mpris_view.art_button.clicked()
        self.assertEqual(art_clicks, ["mpris"])
        mpris_view.sources_row.get_children()[1].clicked()
        self.assertEqual(selected_sources, [src2.bus_name])

        # MPD must never have clickable art.
        mpd_view = PlayerSectionView(
            on_previous=lambda: None,
            on_play_pause=lambda: None,
            on_next=lambda: None,
            on_seek=lambda _f: None,
            on_art_click=None,
        )
        mpd_view.refresh(
            MpdState(
                active=True,
                playback_status="Playing",
                title="Heartless",
                artist="Ye",
                file_path="ye.flac",
            )
        )
        self.assertFalse(mpd_view.art_button.get_style_context().has_class("clickable"))
        mpd_view.art_button.clicked()
        self.assertEqual(art_clicks, ["mpris"])

        from src.ui.helpers import CenteredLabel

        self.assertIsInstance(mpd_view.art_placeholder, CenteredLabel)
        self.assertTrue(mpd_view.art_placeholder.get_hexpand())
        self.assertTrue(mpd_view.art_placeholder.get_vexpand())

    def test_music_popup_triggers_only_on_intentional_media_action(self):
        _require_gtk(self)
        from unittest.mock import patch

        from src.config import load_config
        from src.services.mpd import MpdState
        from src.services.mpris import MprisState
        from src.services.niri import NiriIntegration
        from src.state import IslandMode
        from src.ui.island import DynamicIslandWindow

        cfg = load_config("/nonexistent")
        niri = NiriIntegration(start_stream=False)
        isl = DynamicIslandWindow(cfg, niri=niri)
        try:
            self.assertEqual(isl.state.mode, IslandMode.BUMP)

            # Passive state changes (starting/stopping/track update) must NOT open music popup.
            isl._on_mpris_state_changed(
                MprisState(has_player=True, player_name="Firefox", playback_status="Playing", title="Video")
            )
            isl._on_mpd_state_changed(
                MpdState(active=True, playback_status="Playing", title="Track 1", artist="Artist")
            )
            self.assertEqual(isl.state.mode, IslandMode.BUMP)

            # Intentional user media action arms preview and opens MUSIC_POPUP on resulting update.
            with patch.object(isl.mpd_service, "next") as mock_next:
                isl.trigger_media_action("mpd", "next")
                mock_next.assert_called_once()
            isl._on_mpd_state_changed(
                MpdState(active=True, playback_status="Playing", title="Track 2", artist="Artist")
            )
            self.assertEqual(isl.state.mode, IslandMode.MUSIC_POPUP)
            self.assertEqual(isl._music_popup_source, "mpd")
        finally:
            isl.shutdown()

    def test_audio_outputs_section_renders_all_streams_and_updates_in_place(self):
        _require_gtk(self)
        from src.services.audio import AudioOutputStream
        from src.ui.modules import AudioCardView, AudioOutputsSectionView

        mutes: list[int] = []
        focused: list[int] = []

        view = AudioOutputsSectionView(
            on_toggle_mute=lambda sid: mutes.append(sid),
            on_set_volume=lambda _sid, _v: None,
            on_focus_stream=lambda st: focused.append(st.stream_id),
            can_focus_stream=lambda st: st.name != "Music Player Daemon",
        )
        self.assertTrue(view.collapse_btn.get_style_context().has_class("collapse-icon-btn"))
        # Audio outputs starts collapsed by default.
        self.assertTrue(view.collapsed)
        self.assertEqual(view.collapse_btn.get_label(), "\uf054")
        self.assertIs(view.header_row.get_children()[0], view.collapse_btn)
        self.assertIs(view.header_row.get_children()[1], view.header_title)

        s1 = AudioOutputStream(5, "Firefox", "Video 1 - YouTube", "", "applications-multimedia", 100, False, True)
        s2 = AudioOutputStream(7, "Firefox", "Video 2 - YouTube", "", "applications-multimedia", 80, False, True)
        s3 = AudioOutputStream(6, "Music Player Daemon", "Heartless", "", "mpd", 100, True, False)

        view.refresh((s1, s3, s2))
        self.assertTrue(view.get_visible())
        self.assertFalse(view.scroll.get_visible())
        # Inactive/paused streams (s3, is_running=False) are filtered out of the active outputs list.
        self.assertEqual(len(view.list_box.get_children()), 2)
        view.collapse_btn.clicked()
        self.assertFalse(view.collapsed)
        self.assertEqual(view.collapse_btn.get_label(), "\uf078")
        self.assertTrue(view.scroll.get_visible())

        card1_before = view._row_cards[5]
        self.assertIsInstance(card1_before, AudioCardView)
        self.assertIsNone(card1_before.seek_scale)
        self.assertIsNone(card1_before.play_btn)
        self.assertIsNotNone(card1_before.vol_scale)
        self.assertEqual(card1_before.art_box.get_size_request(), (46, 46))

        # Update volume/mute in-place without rebuilding rows.
        s1_muted = AudioOutputStream(5, "Firefox", "Video 1 - YouTube", "", "applications-multimedia", 60, True, True)
        view.refresh((s1_muted, s3, s2))
        self.assertIs(view._row_cards[5], card1_before)
        self.assertTrue(view._row_cards[5].mute_btn.get_style_context().has_class("muted"))
        self.assertTrue(view._row_cards[5].vol_scale.get_style_context().has_class("muted"))
        view._row_cards[5].mute_btn.clicked()
        self.assertEqual(mutes, [5])

    def test_bar_only_muted_keeps_visual_level_and_dividers_follow_collapse(self):
        Gtk = _require_gtk(self)
        from unittest.mock import patch

        from src.config import load_config
        from src.services.audio import AudioOutputStream
        from src.services.mpris import MprisState
        from src.services.niri import NiriIntegration
        from src.services.notifications import NotificationRecord
        from src.ui.island import DynamicIslandWindow
        from src.ui.transient import BarOnlyView

        bar = BarOnlyView()
        bar.update_level(kind="volume", percentage=42, muted=True)
        self.assertAlmostEqual(bar.progress.get_fraction(), 0.42, places=2)
        self.assertTrue(bar.progress.get_style_context().has_class("muted"))

        cfg = load_config("/nonexistent")
        niri = NiriIntegration(start_stream=False)
        isl = DynamicIslandWindow(cfg, niri=niri)
        try:
            # Play controls + notifications start open, audio outputs starts collapsed.
            exp_children = isl.center_module.sections_box.get_children()
            self.assertLess(exp_children.index(isl.play_controls_view), exp_children.index(isl.notif_view))
            self.assertLess(exp_children.index(isl.notif_view), exp_children.index(isl.audio_outputs_view))
            self.assertFalse(isl.play_controls_view.collapsed)
            self.assertFalse(isl.notif_view.collapsed)
            self.assertTrue(isl.audio_outputs_view.collapsed)

            # Clicking anywhere on the section header row toggles collapse.
            from types import SimpleNamespace
            isl.play_controls_view._on_header_clicked(isl.play_controls_view.header_event_box, SimpleNamespace(button=1))
            self.assertTrue(isl.play_controls_view.collapsed)
            isl.play_controls_view._on_header_clicked(isl.play_controls_view.header_event_box, SimpleNamespace(button=1))
            self.assertFalse(isl.play_controls_view.collapsed)

            streams = (AudioOutputStream(5, "Firefox", "Clip", "", "firefox", 65, True, True),)
            isl.notif_service.history.append(
                NotificationRecord(
                    local_id=1,
                    external_id=None,
                    app_name="TestApp",
                    summary="Summary",
                    body="Body",
                    urgency="normal",
                    timestamp=1000.0,
                )
            )
            with (
                patch.object(
                    isl.mpris_service,
                    "get_state",
                    return_value=MprisState(has_player=True, player_name="Firefox", playback_status="Playing", title="Clip"),
                ),
                patch.object(isl.audio_outputs_service, "get_streams", return_value=streams),
                patch.object(isl.audio_outputs_service, "get_all_streams", return_value=streams),
            ):
                isl._sync_expanded_sections()
                self.assertIsNotNone(isl.player_view.card.seek_scale)
                self.assertIsNotNone(isl.player_view.card.vol_scale)
                self.assertEqual(isl.player_view.card.vol_scale.get_value(), 65.0)
                self.assertTrue(isl.player_view.card.vol_scale.get_style_context().has_class("muted"))
                # Horizontal separators remain visible between sections even when collapsed.
                self.assertTrue(isl.section_divider.get_visible())
                self.assertTrue(isl.audio_divider.get_visible())

                isl.notif_view.collapse_btn.clicked()
                self.assertTrue(isl.notif_view.collapsed)
                self.assertTrue(isl.section_divider.get_visible())
                self.assertTrue(isl.audio_divider.get_visible())

                # Expanding uses full configured width without clipping expanded children once settled.
                isl.state.open_expanded()
                isl._cancel_anim_ticks()
                isl._style_end_us = 0
                isl._size_end_us = 0
                isl._apply_style_frame(0, final=True)
                isl._sync_window_size()
                while Gtk.events_pending():
                    Gtk.main_iteration()
                self.assertEqual(
                    isl.expanded_width_clip.get_allocation().x,
                    isl.expanded_revealer.get_allocation().x,
                )
                self.assertEqual(isl.get_preferred_width()[0], cfg.max_expanded_width)
        finally:
            isl.shutdown()

    def test_unified_shell_supports_all_four_edges_and_cairo_drawing(self):
        Gtk = _require_gtk(self)
        import cairo
        from gi.repository import Gdk
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.helpers import IslandShellBox, make_label
        from src.ui.module_base import ModuleContext
        from src.ui.shell import EdgeWidgetModule, IslandModuleWindow

        class DummyModule(EdgeWidgetModule):
            module_id = "dummy"
            expandable = True

            def build_preview(self, _ctx: ModuleContext):
                return make_label("Preview")

            def build_expanded(self, _ctx: ModuleContext):
                return make_label("Expanded")

        for edge, expected_rev, expected_axis in (
            ("top", Gtk.RevealerTransitionType.SLIDE_DOWN, "width"),
            ("bottom", Gtk.RevealerTransitionType.SLIDE_UP, "width"),
            ("left", Gtk.RevealerTransitionType.SLIDE_RIGHT, "height"),
            ("right", Gtk.RevealerTransitionType.SLIDE_LEFT, "height"),
        ):
            tc = EdgeTabConfig(
                edge=edge,
                anchor=edge,
                bump_width=100 if edge in ("top", "bottom") else 6,
                bump_height=6 if edge in ("top", "bottom") else 90,
            )
            cfg = IslandConfig(reduced_motion=False, transition_ms=150)
            niri = NiriIntegration(start_stream=False)
            win = IslandModuleWindow(module=DummyModule(), config=cfg, tab_config=tc, niri=niri)
            try:
                assert win.expanded_revealer is not None
                assert win.expanded_clip is not None
                self.assertEqual(win.expanded_revealer.get_transition_type(), expected_rev)
                self.assertEqual(win.expanded_clip._axis, expected_axis)
                self.assertTrue(win.shell.get_style_context().has_class(f"edge-{edge}"))

                children = win.shell_body.get_children()
                if edge in ("bottom", "right"):
                    self.assertIs(children[0], win.expanded_shield)
                    self.assertIs(children[1], win.top_click_box)
                else:
                    self.assertIs(children[0], win.top_click_box)
                    self.assertIs(children[1], win.expanded_shield)

                win.open_expanded_from_action()
                self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
                # While opening animation is active, interaction is locked above child widgets.
                self.assertTrue(win._anim_interaction_locked)
                self.assertTrue(win.top_click_box.get_above_child())
                win._cancel_anim_ticks()
                win._style_end_us = 0
                win._size_end_us = 0
                win._hard_cap_us = 0
                win._step_animation()
                self.assertFalse(win._anim_interaction_locked)
                self.assertFalse(win.top_click_box.get_above_child())

                # Smoke test Cairo path tracing on all 4 edges
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 180)
                cr = cairo.Context(surf)
                shell = IslandShellBox(attached_edge=edge, border_width=3.0)
                rect = Gdk.Rectangle()
                rect.x = 0
                rect.y = 0
                rect.width = 240
                rect.height = 180
                shell.size_allocate(rect)
                shell.do_draw(cr)
            finally:
                win.shutdown()

    def test_notification_popup_and_section_cards_match_height(self):
        _require_gtk(self)
        import time
        from src.config import IslandConfig
        from src.services.notifications import NotificationRecord
        from src.ui.modules import NotificationsSectionView
        from src.ui.transient import MultiNotificationPopupView

        cfg = IslandConfig()
        width = cfg.notification_content_width(cfg.max_expanded_width)
        popup = MultiNotificationPopupView(
            on_expand=lambda: None,
            on_open_app=lambda _r: None,
            on_dismiss=lambda _lid: None,
            can_open_app=lambda r: bool(r.desktop_entry),
            popup_width=width,
        )
        section = NotificationsSectionView(
            on_open_app=lambda _r: None,
            on_dismiss=lambda _lid: None,
            on_clear=lambda: None,
            can_open_app=lambda r: bool(r.desktop_entry),
            max_width=width,
        )

        rec = NotificationRecord(
            local_id=7,
            external_id=107,
            app_name="Signal",
            app_icon="",
            summary="Build notification height test",
            body="Second line of text to ensure identical wrapping and button heights.",
            desktop_entry="signal-desktop",
            urgency="normal",
            timestamp=time.time(),
        )
        popup.show_notifications((rec,))
        section.refresh([rec])

        popup_card = popup.get_children()[0]
        section_card = section.list_box.get_children()[0]
        p_min, p_nat = popup_card.get_preferred_height()
        s_min, s_nat = section_card.get_preferred_height()
        self.assertEqual(p_min, s_min)
        self.assertEqual(p_nat, s_nat)

    def test_columns_module_stays_open_when_hovered_and_dismisses_when_unhovered(self):
        _require_gtk(self)
        from unittest.mock import patch
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration, NiriState, WindowInfo, WorkspaceInfo
        from src.state import EdgeTabMode
        from src.ui.columns_tab import ColumnsModule
        from src.ui.shell import IslandModuleWindow

        tab_cfg = EdgeTabConfig(edge="top", anchor="top left", margin_left=20)
        cfg = IslandConfig(reduced_motion=True, columns=tab_cfg)
        niri = NiriIntegration(start_stream=False)
        mod = ColumnsModule()
        win = IslandModuleWindow(module=mod, config=cfg, tab_config=tab_cfg, niri=niri)
        try:
            win_info = WindowInfo(
                id=10,
                title="Term",
                app_id="foot",
                pid=100,
                workspace_id=1,
                is_focused=False,
                is_floating=False,
                is_urgent=False,
                col=1,
                row=1,
            )
            state = NiriState(
                workspaces={
                    1: WorkspaceInfo(
                        id=1,
                        idx=1,
                        name="main",
                        output="eDP-1",
                        is_focused=True,
                        is_active=True,
                        is_urgent=False,
                        active_window_id=10,
                        windows=(win_info,),
                    )
                },
                windows={10: win_info},
                focused_output="eDP-1",
            )
            mod.refresh(state)
            win.show_preview_from_action()
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)

            win.state.set_hovered(True)
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)
            with patch.object(niri, "focus_window") as mock_focus:
                assert mod.view is not None
                mod.view.bar._on_focus_window(10)
                mock_focus.assert_called_once_with(10)
                self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)

            win.show_preview_from_action()
            win.state.set_hovered(False)
            win.state.mode = EdgeTabMode.PREVIEW
            with patch.object(niri, "focus_window"):
                assert mod.view is not None
                mod.view.bar._on_focus_window(10)
                self.assertEqual(win.state.mode, EdgeTabMode.BUMP)
        finally:
            win.shutdown()

    def test_expanded_top_click_returns_services_to_preview(self):
        _require_gtk(self)
        from types import SimpleNamespace
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.services_tab import ServicesModule
        from src.ui.shell import IslandModuleWindow

        tab_cfg = EdgeTabConfig(edge="top", anchor="top right", margin_right=48)
        cfg = IslandConfig(reduced_motion=True, services=tab_cfg)
        niri = NiriIntegration(start_stream=False)
        mod = ServicesModule()
        win = IslandModuleWindow(module=mod, config=cfg, tab_config=tab_cfg, niri=niri)
        try:
            win.open_expanded_from_action()
            self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            self.assertTrue(win._on_top_click(win.top_click_box, SimpleNamespace(button=1)))
            # The collapse is deferred out of the press handler; it must land on the
            # next main-loop pass without any pointer movement.
            self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            _pump_main_loop()
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)
        finally:
            win.shutdown()

    def test_header_collapse_does_not_refresh_module_data(self):
        _require_gtk(self)
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.services_tab import ServicesModule
        from src.ui.shell import IslandModuleWindow

        tab_cfg = EdgeTabConfig(edge="top", anchor="top right", margin_right=48)
        cfg = IslandConfig(reduced_motion=True, services=tab_cfg)
        niri = NiriIntegration(start_stream=False)
        mod = ServicesModule()
        win = IslandModuleWindow(module=mod, config=cfg, tab_config=tab_cfg, niri=niri)
        try:
            win.open_expanded_from_action()
            with patch.object(mod, "on_before_preview") as before_preview:
                win._on_top_click(win.top_click_box, SimpleNamespace(button=1))
                _pump_main_loop()
                before_preview.assert_not_called()
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)
        finally:
            win.shutdown()


if __name__ == "__main__":
    unittest.main()
