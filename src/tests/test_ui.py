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


def _pump_main_loop(max_iterations: int = 250) -> None:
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
        self.assertFalse(mpris_view.card.get_style_context().has_class("paused"))
        self.assertTrue(mpris_view.sources_row.get_visible())
        self.assertEqual(len(mpris_view.sources_row.get_children()), 2)
        mpris_view.art_button.clicked()
        self.assertEqual(art_clicks, ["mpris"])
        mpris_view.sources_row.get_children()[1].clicked()
        self.assertEqual(selected_sources, [src2.bus_name])

        # Seek and volume slider icons occupy identical width so sliders line up
        assert mpris_view.card.seek_slider is not None
        assert mpris_view.card.seek_slider.icon_label is not None
        assert mpris_view.card.vol_slider.icon_button is not None
        self.assertEqual(
            mpris_view.card.seek_slider.icon_label.get_preferred_width(),
            mpris_view.card.vol_slider.icon_button.get_preferred_width(),
        )

        # Paused playback dims the entire player card
        mpris_view.refresh(
            MprisState(
                has_player=True,
                bus_name=src1.bus_name,
                player_name="Firefox",
                playback_status="Paused",
                title="Vid 1",
                sources=(src1, src2),
            )
        )
        self.assertTrue(mpris_view.card.get_style_context().has_class("paused"))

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
        self.assertFalse(view._row_cards[5].get_style_context().has_class("paused"))
        view.refresh((s1_muted, s3, s2), paused_stream_ids=frozenset({5}))
        self.assertTrue(view._row_cards[5].get_style_context().has_class("paused"))
        self.assertFalse(view._row_cards[7].get_style_context().has_class("paused"))
        view._row_cards[5].mute_btn.clicked()
        self.assertEqual(mutes, [5])

    def test_bar_only_muted_keeps_visual_level_and_dividers_follow_collapse(self):
        Gtk = _require_gtk(self)
        from unittest.mock import patch

        from src.config import load_config
        from src.services.audio import AudioOutputStream
        from src.services.display import DisplaySnapshot, OutputInfo
        from src.services.mpris import MprisState
        from src.services.niri import NiriIntegration
        from src.services.notifications import NotificationRecord
        from src.state import IslandMode, TabCoordinator
        from src.ui.audio_visual_tab import AudioVisualModule
        from src.ui.island import DynamicIslandWindow
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.shell import IslandModuleWindow
        from src.ui.transient import BarOnlyView

        bar = BarOnlyView()
        bar.update_level(kind="volume", percentage=42, muted=True)
        self.assertAlmostEqual(bar.progress.get_fraction(), 0.42, places=2)
        self.assertTrue(bar.progress.get_style_context().has_class("muted"))

        cfg = load_config("/nonexistent")
        niri = NiriIntegration(start_stream=False)
        coord = TabCoordinator()
        opened_targets: list[str] = []
        isl = DynamicIslandWindow(
            cfg,
            niri=niri,
            coordinator=coord,
            on_open_notifications=lambda: opened_targets.append("notifications"),
            on_open_audio_visual=lambda: opened_targets.append("audio-visual"),
        )
        notif_mod = NotificationsModule(notif_service=isl.notif_service)
        av_mod = AudioVisualModule(
            mpris_service=isl.mpris_service,
            mpd_service=isl.mpd_service,
            audio_outputs_service=isl.audio_outputs_service,
            feedback=isl.feedback,
        )
        notif_win = IslandModuleWindow(module=notif_mod, config=cfg, tab_config=cfg.notifications, niri=niri, coordinator=coord)
        av_win = IslandModuleWindow(module=av_mod, config=cfg, tab_config=cfg.audio_visual, niri=niri, coordinator=coord)
        try:
            # Center is preview + popup only; popups route clicks to Notifications / Audio-Visual.
            self.assertFalse(isl.center_module.expandable)
            isl.state.trigger_event("volume", {"percentage": 45, "muted": False})
            isl.center_module._on_bar_clicked_to_expand()
            isl.state.trigger_event("notification", {"record": NotificationRecord(9, None, "App", "Sum", "Body", urgency="normal", timestamp=1000.0)})
            isl.center_module._on_notification_clicked_to_expand()
            self.assertEqual(opened_targets, ["audio-visual", "notifications"])

            # Notifications widget expands directly to scrollable list (no dropdown) and previews unread + latest summary.
            self.assertEqual(len(notif_mod.preview_view.get_children()), 3)

            # Audio/Visual expanded has Play Controls (open), Audio Outputs (collapsed), and Visual Display (open).
            exp_children = av_mod.sections_box.get_children()
            self.assertLess(exp_children.index(av_mod.play_controls_view), exp_children.index(av_mod.audio_outputs_view))
            self.assertLess(exp_children.index(av_mod.audio_outputs_view), exp_children.index(av_mod.visual_display_view))
            self.assertFalse(av_mod.play_controls_view.collapsed)
            self.assertTrue(av_mod.audio_outputs_view.collapsed)
            self.assertFalse(av_mod.visual_display_view.collapsed)

            # Clicking anywhere on the section header row toggles collapse.
            from types import SimpleNamespace
            av_mod.play_controls_view._on_header_clicked(av_mod.play_controls_view.header_event_box, SimpleNamespace(button=1))
            self.assertTrue(av_mod.play_controls_view.collapsed)
            av_mod.play_controls_view._on_header_clicked(av_mod.play_controls_view.header_event_box, SimpleNamespace(button=1))
            self.assertFalse(av_mod.play_controls_view.collapsed)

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
            notif_mod.refresh_from_service()
            self.assertEqual(notif_mod.preview_view.count_pill.label.get_label(), "1")

            with (
                patch.object(
                    isl.mpris_service,
                    "get_state",
                    return_value=MprisState(has_player=True, player_name="Firefox", playback_status="Playing", title="Clip"),
                ),
                patch.object(isl.audio_outputs_service, "get_streams", return_value=streams),
                patch.object(isl.audio_outputs_service, "get_all_streams", return_value=streams),
            ):
                av_mod.sync_sections()
                self.assertIsNotNone(av_mod.player_view.card.seek_scale)
                self.assertIsNotNone(av_mod.player_view.card.vol_scale)
                self.assertEqual(av_mod.player_view.card.vol_scale.get_value(), 65.0)
                self.assertTrue(av_mod.player_view.card.vol_scale.get_style_context().has_class("muted"))
                # Horizontal separators remain visible between sections even when collapsed.
                self.assertTrue(av_mod.audio_divider.get_visible())
                self.assertTrue(av_mod.visual_divider.get_visible())

                # Visual Display section renders one card per display directly inside body_box.
                av_mod.visual_display_view.refresh_display(
                    DisplaySnapshot(
                        outputs=(OutputInfo("eDP-1", width=1920, height=1080, refresh_hz=60.0, is_focused=True),),
                        recording=True,
                        recording_output="eDP-1",
                        recording_path="/tmp/rec.mp4",
                        recording_elapsed_s=5,
                        recorder_available=True,
                    )
                )
                card_dp = av_mod.visual_display_view.display_cards["eDP-1"]
                self.assertIn(card_dp, av_mod.visual_display_view.body_box.get_children())
                self.assertTrue(card_dp.rec_dot.get_visible())
                self.assertEqual(card_dp.primary_btn.get_label(), "stop")

                # Exclusive expanded view: opening a second expanded widget collapses the first; focused border updates cleanly.
                notif_win.open_expanded_from_action()
                self.assertEqual(coord.active_expanded_tabs(), ["notifications"])
                self.assertTrue(notif_win.shell.get_style_context().has_class("focused"))
                av_win.open_expanded_from_action()
                self.assertEqual(coord.active_expanded_tabs(), ["audio-visual"])
                self.assertEqual(notif_win.state.mode.value, "bump")
                self.assertEqual(av_win.layer.name, "OVERLAY")
                self.assertEqual(notif_win.layer.name, "TOP")
                self.assertTrue(av_win.shell.get_style_context().has_class("focused"))
                av_win.state.click_outside()
                self.assertEqual(av_win.state.mode.value, "expanded")
                self.assertFalse(av_win.shell.get_style_context().has_class("focused"))
        finally:
            av_win.shutdown()
            notif_win.shutdown()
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
                bump_width=100 if edge in ("top", "bottom") else 90,
                bump_depth=6,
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

                # Smoke test Cairo path tracing on all 4 edges (attached and floating)
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 180)
                cr = cairo.Context(surf)
                for is_float in (False, True):
                    shell = IslandShellBox(
                        attached_edge=edge,
                        border_width=3.0,
                        floating=is_float,
                        arm_provider=(lambda: (80.0, 20.0, 120.0)) if edge in ("left", "right") else None,
                    )
                    rect = Gdk.Rectangle()
                    rect.x = 0
                    rect.y = 0
                    rect.width = 240
                    rect.height = 180
                    shell.size_allocate(rect)
                    shell.do_draw(cr)

                # Verify floating keeps bump attached and floats preview/expanded cosmetically
                self.assertTrue(win.shell._floating)
                self.assertTrue(win.shell.get_style_context().has_class("floating"))
                gap = (
                    win.shell.get_margin_top() if edge == "top"
                    else win.shell.get_margin_bottom() if edge == "bottom"
                    else win.shell.get_margin_left() if edge == "left"
                    else win.shell.get_margin_right()
                )
                self.assertEqual(gap, 4)
                win.hide_to_bump()
                win._cancel_anim_ticks()
                win._style_end_us = 0
                win._size_end_us = 0
                win._hard_cap_us = 0
                win._step_animation()
                self.assertFalse(win.shell._floating)
                self.assertFalse(win.shell.get_style_context().has_class("floating"))
                bump_gap = (
                    win.shell.get_margin_top() if edge == "top"
                    else win.shell.get_margin_bottom() if edge == "bottom"
                    else win.shell.get_margin_left() if edge == "left"
                    else win.shell.get_margin_right()
                )
                self.assertEqual(bump_gap, 0)
            finally:
                win.shutdown()

    def test_notification_popup_and_section_cards_match_height(self):
        _require_gtk(self)
        import time
        from src.config import IslandConfig
        from src.services.notifications import NotificationRecord
        from src.ui.notifications_tab import NotificationsExpandedView
        from src.ui.transient import MultiNotificationPopupView

        cfg = IslandConfig()
        width = cfg.expanded_content_width(cfg.notifications.max_expanded_width)
        card_width = cfg.notification_card_width()
        popup = MultiNotificationPopupView(
            on_expand=lambda: None,
            on_open_app=lambda _r: None,
            on_dismiss=lambda _lid: None,
            can_open_app=lambda r: bool(r.desktop_entry),
            popup_width=card_width,
        )
        section = NotificationsExpandedView(
            on_open_app=lambda _r: None,
            on_dismiss=lambda _lid: None,
            can_open_app=lambda r: bool(r.desktop_entry),
            max_width=width,
            card_width=card_width,
        )

        rec = NotificationRecord(
            local_id=7,
            external_id=107,
            app_name="Signal",
            app_icon="",
            summary="Build notification height test with long wrapping summary header",
            body="Second and third line of text to ensure identical wrapping, width matching, and vertical fit inside popup and drawer.",
            desktop_entry="signal-desktop",
            urgency="normal",
            timestamp=time.time(),
        )
        popup.show_notifications((rec,))
        section.refresh([rec])

        popup_card = popup.cards_box.get_children()[0]
        section_card = section.list_box.get_children()[0]
        self.assertEqual(popup_card.get_preferred_width(), (card_width, card_width))
        self.assertEqual(section_card.get_preferred_width(), (card_width, card_width))
        self.assertLessEqual(popup.get_preferred_width()[1], card_width)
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
            win.state.set_hovered(True)
            self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            # Clicking the background/padding of the services header collapses expanded -> preview.
            self.assertTrue(win._on_shell_click(win.event_box, SimpleNamespace(button=1)))
            # The collapse is deferred out of the press handler; it must land on the
            # next main-loop pass without any pointer movement.
            self.assertEqual(win.state.mode, EdgeTabMode.EXPANDED)
            _pump_main_loop()
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)

            # Clicking the active service's button also collapses back to preview.
            win.open_expanded_from_action()
            win.state.set_hovered(True)
            mod.prepare_expand()
            assert mod.details is not None
            sel = mod.details.selected_key
            assert sel is not None
            mod._on_select_service(sel)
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
            win.state.set_hovered(True)
            with patch.object(mod, "on_before_preview") as before_preview:
                win._on_top_click(win.top_click_box, SimpleNamespace(button=1))
                _pump_main_loop()
                before_preview.assert_not_called()
            self.assertEqual(win.state.mode, EdgeTabMode.PREVIEW)
        finally:
            win.shutdown()

    def test_centered_bump_anchoring_header_focus_and_window_previews(self):
        gtk = _require_gtk(self)
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration, NiriState, WindowInfo, WorkspaceInfo
        from src.state import EdgeTabMode
        from src.ui.calendar_tab import CalendarModule
        from src.ui.columns_tab import ColumnsModule
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.shell import IslandModuleWindow

        # 1. Dynamic center-of-bump anchoring + configurable edge_margin clamping (1920x1080 display)
        cfg = IslandConfig(reduced_motion=False, transition_ms=150, edge_margin=14)
        niri = NiriIntegration(start_stream=False)

        notif_mod = NotificationsModule()
        notif_win = IslandModuleWindow(
            module=notif_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top left", margin_left=360, bump_width=200, hover_padding=8),
            niri=niri,
        )
        col_mod = ColumnsModule()
        col_win = IslandModuleWindow(
            module=col_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top left", margin_left=48, bump_width=200, hover_padding=8),
            niri=niri,
        )
        cal_mod = CalendarModule()
        cal_win = IslandModuleWindow(
            module=cal_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="right", anchor="top right", margin_top=48, bump_width=200, hover_padding=8),
            niri=niri,
        )
        try:
            with patch.object(notif_win, "_get_monitor_size", return_value=(1920, 1080)):
                # Bump center = 360 + 100 = 460; expanded width 480 expands symmetrically to x = 460 - 240 = 220
                self.assertEqual(notif_win._margin_tuple_for_hp(0, size=(480, 120)), (0, 0, 0, 220))
            with patch.object(col_win, "_get_monitor_size", return_value=(1920, 1080)):
                # Bump center = 48 + 100 = 148; width 400 -> 148 - 200 = -52 -> clamps to edge_margin=14
                self.assertEqual(col_win._margin_tuple_for_hp(0, size=(400, 40)), (0, 0, 0, 14))
                # Width 240 expands symmetrically: 148 - 120 = 28 >= 14
                self.assertEqual(col_win._margin_tuple_for_hp(0, size=(240, 40)), (0, 0, 0, 28))
            with patch.object(cal_win, "_get_monitor_size", return_value=(1920, 1080)):
                # Vertical edge bump center = 48 + 100 = 148; height 420 -> clamps top margin to 14
                self.assertEqual(cal_win._margin_tuple_for_hp(0, size=(420, 420)), (14, 0, 0, 0))

            def _finish_anim(w) -> None:
                w._cancel_anim_ticks()
                w._style_end_us = 0
                w._size_end_us = 0
                w._hard_cap_us = 0
                w._step_animation()

            # 2. Header click on preview_click_box expands Notifications & Calendar and ALWAYS retains focus
            assert notif_win.preview_click_box is not None
            notif_win.show_preview_from_action()
            _finish_anim(notif_win)
            self.assertTrue(notif_win._on_top_click(notif_win.preview_click_box, SimpleNamespace(button=1)))
            self.assertEqual(notif_win.state.mode, EdgeTabMode.EXPANDED)
            self.assertTrue(notif_win.state.focused)
            self.assertTrue(notif_win.shell.get_style_context().has_class("focused"))
            # Transient inactive/focus-out glitch during compositor grace window must NOT strip focus
            self.assertFalse(notif_win._check_focus_left())
            self.assertFalse(notif_win._check_click_outside())
            self.assertTrue(notif_win.state.focused)

            cal_win.show_preview_from_action()
            _finish_anim(cal_win)
            cal_win._on_top_click(cal_win.top_click_box, SimpleNamespace(button=1))
            self.assertEqual(cal_win.state.mode, EdgeTabMode.EXPANDED)
            self.assertTrue(cal_win.state.focused)

            # 3. Columns window hover previews are locked while previewing, then work cleanly once settled,
            # use left/top-justified icons (`bar_align="start"`), keep FixedWidth min==nat, and preserve shell origin under hover.
            w1 = WindowInfo(42, "Editor", "helix", 101, 1, True, False, False, 1, 1)
            st = NiriState(
                workspaces={1: WorkspaceInfo(1, 1, None, "eDP-1", True, True, False, 42, (w1,))},
                windows={42: w1},
                focused_output="eDP-1",
            )
            col_mod.refresh(st)
            col_win.show_preview_from_action()
            self.assertTrue(col_win._anim_interaction_locked)
            self.assertTrue(col_win.top_click_box.get_above_child())
            assert col_mod.view is not None
            col_mod.view.bar._on_win_enter(42)
            self.assertIsNone(col_mod.view.bar._hovered_win_id)
            _finish_anim(col_win)
            self.assertFalse(col_win._anim_interaction_locked)
            self.assertFalse(col_win.top_click_box.get_above_child())
            self.assertEqual(col_mod.view.bar._bar_align, "start")
            self.assertEqual(col_mod.view.bar.icons_row.get_halign(), gtk.Align.START)
            self.assertEqual(col_mod.view.bar.preview_card.get_preferred_width(), (240, 240))
            btn = col_mod.view.bar._win_buttons[42]
            icon_widget = btn.get_child()
            self.assertIsNone(getattr(icon_widget, "overlay", None))
            with patch.object(col_win, "_get_monitor_size", return_value=(1920, 1080)):
                col_win._last_window_size = (84, 48)
                col_win._applied_margin_tuple = (0, 0, 0, 106)
                col_mod.view.bar._on_win_enter(42)
                self.assertEqual(col_mod.view.bar._hovered_win_id, 42)
                self.assertTrue(col_mod.view.bar.preview_revealer.get_visible())
                self.assertTrue(col_mod.is_hover_preview_active())
                # Active hover preview keeps shell_x anchored so left-justified buttons stay under cursor
                self.assertEqual(col_win._margin_tuple_for_hp(0, size=(294, 110)), (0, 0, 0, 106))
        finally:
            cal_win.shutdown()
            col_win.shutdown()
            notif_win.shutdown()

    def test_preview_click_dedup_stacked_av_and_smooth_expand_transition(self):
        gtk = _require_gtk(self)
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from gi.repository import Gdk
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.audio import AudioOutputStream
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.audio_visual_tab import AudioVisualModule, AudioVisualPreviewView
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.services_tab import ServicesModule
        from src.ui.shell import IslandModuleWindow

        # 1. AudioVisualPreviewView summarizes active outputs without volume parentheses, calls MPD 'mpd', and omits speaker icon
        av_pre = AudioVisualPreviewView()
        self.assertFalse(hasattr(av_pre, "status_lbl"))
        av_pre.refresh(
            (
                AudioOutputStream(1, "Firefox", "Track", "", "firefox", 70, False, True),
                AudioOutputStream(2, "Spotify", "Song", "", "spotify", 45, True, True),
                AudioOutputStream(3, "IdleApp", "Paused", "", "mpv", 80, False, False),
            )
        )
        self.assertEqual(av_pre.count_pill.label.get_label(), "2")
        self.assertEqual(av_pre.summary_lbl.get_text(), "Firefox, Spotify")

        av_pre.refresh((AudioOutputStream(4, "Music Player Daemon", "MutedTrack", "", "mpd", 50, True, True),))
        self.assertEqual(av_pre.count_pill.label.get_label(), "1")
        self.assertEqual(av_pre.summary_lbl.get_text(), "mpd")

        av_pre.refresh(())
        self.assertEqual(av_pre.count_pill.label.get_label(), "0")
        self.assertEqual(av_pre.summary_lbl.get_text(), "no active audio outputs")

        # 1b. System controls box lives inside AV header (hidden on preview, shown below header on expand: brightness then volume)
        mock_fb = MagicMock()
        mock_fb.has_backlight = True
        mock_fb.get_brightness.return_value = 60
        mock_fb.get_volume.return_value = (45, False)
        theme_toggles: list[str] = []
        sys_mod = AudioVisualModule(
            feedback=mock_fb,
            on_toggle_theme=lambda: theme_toggles.append("toggle"),
        )
        cfg = IslandConfig()
        niri = NiriIntegration()
        sys_win = IslandModuleWindow(
            module=sys_mod,
            config=IslandConfig(reduced_motion=True),
            tab_config=EdgeTabConfig(edge="top", anchor="top right", bump_width=200),
            niri=niri,
        )
        try:
            assert sys_mod.sections_box is not None and sys_mod.preview_view is not None
            sec_kids = sys_mod.sections_box.get_children()
            self.assertIs(sec_kids[0], sys_mod.play_controls_view)
            sys_ctrl = sys_mod.preview_view.system_controls
            self.assertNotIn(sys_ctrl, sec_kids)
            # Preview hides sliders; expanding reveals them and allows slider interaction.
            sys_win.show_preview_from_action()
            self.assertFalse(sys_ctrl.get_visible())
            sys_win.open_expanded_from_action()
            self.assertTrue(sys_ctrl.get_visible())
            self.assertFalse(sys_win.top_click_box.get_above_child())

            sys_rows = sys_ctrl.get_children()
            self.assertEqual(
                [w.get_name() for w in sys_rows],
                ["brightness-slider-row", "system-volume-row"],
            )
            assert sys_ctrl.brightness_slider is not None
            self.assertEqual(sys_ctrl.brightness_slider.get_value(), 60.0)
            self.assertEqual(sys_ctrl.volume_slider.get_value(), 45.0)
            # Brightness icon toggles light (sun) / dark (moon) mode and aligns with volume icon
            assert sys_ctrl.brightness_slider.icon_button is not None
            self.assertEqual(sys_ctrl.brightness_slider.icon_button.get_label(), "\uf185")
            sys_mod.set_theme_colors(mode="dark")
            self.assertEqual(sys_ctrl.brightness_slider.icon_button.get_label(), "\uf186")
            sys_ctrl.brightness_slider.icon_button.clicked()
            self.assertEqual(theme_toggles, ["toggle"])
            self.assertEqual(
                sys_ctrl.brightness_slider.icon_button.get_preferred_width(),
                sys_ctrl.volume_slider.icon_button.get_preferred_width(),
            )
            sys_mod.on_volume_changed(30, True)
            self.assertEqual(sys_ctrl.volume_slider.get_value(), 30.0)
            self.assertEqual(sys_ctrl.volume_pct_lbl.get_text(), "30%")
            self.assertTrue(sys_ctrl.volume_slider.scale.get_style_context().has_class("muted"))
            assert sys_ctrl.volume_slider.icon_button is not None
            sys_ctrl.volume_slider.icon_button.clicked()
            mock_fb.toggle_mute.assert_called_once()
        finally:
            sys_win.shutdown()

        # 2. Gdk-like preview click events with timestamp & root coords must NOT be swallowed by dedup
        av_win = IslandModuleWindow(
            module=AudioVisualModule(),
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top right", bump_width=200, hover_padding=8),
            niri=niri,
        )
        notif_win = IslandModuleWindow(
            module=NotificationsModule(),
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top left", bump_width=200, hover_padding=8),
            niri=niri,
        )
        svc_mod = ServicesModule()
        svc_win = IslandModuleWindow(
            module=svc_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top right", bump_width=200, hover_padding=8),
            niri=niri,
        )
        try:
            def _settle(w) -> None:
                w._cancel_anim_ticks()
                w._style_end_us = 0
                w._size_end_us = 0
                w._hard_cap_us = 0
                w._step_animation()

            av_win.show_preview_from_action()
            _settle(av_win)
            ev_av = SimpleNamespace(button=1, time=101, x_root=500.0, y_root=22.0)
            self.assertTrue(av_win._on_top_click(av_win.top_click_box, ev_av))
            self.assertEqual(av_win.state.mode, EdgeTabMode.EXPANDED)

            notif_win.show_preview_from_action()
            _settle(notif_win)
            assert notif_win.preview_click_box is not None
            ev_notif = SimpleNamespace(button=1, time=102, x_root=300.0, y_root=24.0)
            self.assertTrue(notif_win._on_top_click(notif_win.preview_click_box, ev_notif))
            self.assertEqual(notif_win.state.mode, EdgeTabMode.EXPANDED)

            svc_win.show_preview_from_action()
            _settle(svc_win)
            assert svc_win.preview_click_box is not None
            ev_svc = SimpleNamespace(button=1, time=103, x_root=700.0, y_root=24.0)
            self.assertTrue(svc_win._on_top_click(svc_win.preview_click_box, ev_svc))
            self.assertEqual(svc_win.state.mode, EdgeTabMode.EXPANDED)

            # 3. Preview -> Expanded smoothly targets live expanded cross size without end-of-tx snap
            notif_win.show_preview_from_action()
            notif_win._transition_ms = 200
            notif_win._reduced_motion = False
            with patch.object(notif_win, "_current_cross_hint", return_value=240.0), patch.object(
                notif_win, "_expanded_target_cross", return_value=200.0
            ):
                notif_win.open_expanded_from_action()
                self.assertEqual(notif_win._anim_from_expand_cross, 240.0)
                self.assertEqual(notif_win._anim_to_expand_cross, 200.0)
                # Mid-way should interpolate below 240 (not frozen at max(240, 200))
                mid_us = notif_win._style_start_us + 100_000
                notif_win._apply_style_frame(mid_us, final=False)
                self.assertLess(notif_win._applied_expand_cross, 240)
                self.assertGreater(notif_win._applied_expand_cross, 200)
                # Final frame arrives directly at 200 without overshoot/snap
                notif_win._apply_style_frame(notif_win._style_end_us, final=False)
                self.assertEqual(notif_win._applied_expand_cross, 200)
        finally:
            svc_win.shutdown()
            notif_win.shutdown()
            av_win.shutdown()

    def test_visual_display_countdown_finished_open_and_notification_action(self):
        _require_gtk(self)
        from pathlib import Path
        from unittest.mock import patch
        from src.config import EdgeTabConfig, IslandConfig, RecordingConfig
        from src.services.display import DisplaySnapshot, OutputInfo
        from src.services.niri import NiriIntegration
        from src.services.notifications import NotificationService
        from src.ui.audio_visual_tab import AudioVisualModule
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.shell import IslandModuleWindow

        opened_targets: list[list[str]] = []
        cfg = IslandConfig(
            recording=RecordingConfig(
                directory="/tmp/recdir",
                filename_format="Recording from %Y",
                extension="ogv",
                countdown_seconds=3,
                open_command="mpv",
                notify_on_finish=True,
                open_directory_command="thunar",
            )
        )
        niri = NiriIntegration()
        notif_srv = NotificationService(mode="daemon")
        notif_srv.owns_daemon = True
        av_mod = AudioVisualModule(notif_service=notif_srv)
        notif_mod = NotificationsModule(notif_service=notif_srv)
        av_win = IslandModuleWindow(
            module=av_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top right", bump_width=200),
            niri=niri,
        )
        notif_win = IslandModuleWindow(
            module=notif_mod,
            config=cfg,
            tab_config=EdgeTabConfig(edge="top", anchor="top left", bump_width=200),
            niri=niri,
        )
        try:
            assert av_mod.visual_display_view is not None
            from src.ui.elements import DISMISS_ICON, TRASH_ICON

            vd = av_mod.visual_display_view

            # 1. Idle state displays per-display card with 'record' button
            vd.refresh_display(
                DisplaySnapshot(
                    outputs=(OutputInfo("eDP-1", width=1920, height=1080),),
                    recording=False,
                    recording_path=None,
                    recording_elapsed_s=0,
                    recorder_available=True,
                )
            )
            card_dp = vd.display_cards["eDP-1"]
            self.assertEqual(card_dp.primary_btn.get_label(), "record")
            self.assertFalse(card_dp.delete_btn.get_visible())
            self.assertFalse(card_dp.dismiss_btn.get_visible())

            # 2. Countdown state shows remaining seconds & cancel button on that display
            vd.refresh_display(
                DisplaySnapshot(
                    outputs=(OutputInfo("eDP-1", width=1920, height=1080),),
                    recording=False,
                    recording_output="eDP-1",
                    recording_path=None,
                    recording_elapsed_s=0,
                    recorder_available=True,
                    countdown_s=3,
                )
            )
            self.assertEqual(card_dp.status_lbl.get_text(), "starting in 3s...")
            self.assertEqual(card_dp.primary_btn.get_label(), "cancel")
            self.assertFalse(card_dp.dismiss_btn.get_visible())

            # 3. Finished state displays `<name>.<extension>`, `open`, delete (trash), and dismiss
            rec_file = Path("/tmp/recdir/Recording from 2026.ogv")
            vd.refresh_display(
                DisplaySnapshot(
                    outputs=(OutputInfo("eDP-1", width=1920, height=1080),),
                    recording=False,
                    recording_path=str(rec_file),
                    recording_elapsed_s=0,
                    recorder_available=True,
                    finished_recording_path=str(rec_file),
                    finished_recording_output="eDP-1",
                )
            )
            self.assertEqual(card_dp.status_lbl.get_text(), "Recording from 2026.ogv")
            self.assertEqual(card_dp.primary_btn.get_label(), "open")
            self.assertTrue(card_dp.delete_btn.get_visible())
            self.assertEqual(card_dp.delete_btn.get_label(), TRASH_ICON)
            self.assertTrue(card_dp.dismiss_btn.get_visible())
            self.assertEqual(card_dp.dismiss_btn.get_label(), DISMISS_ICON)

            assert av_mod.display_service is not None
            av_mod.display_service._finished_recording_path = rec_file
            with patch(
                "src.services.display.subprocess.Popen",
                side_effect=lambda cmd, **kw: opened_targets.append(list(cmd)),
            ):
                card_dp.primary_btn.clicked()
                self.assertEqual(opened_targets[-1], ["mpv", str(rec_file)])

                # 4. Finished recording pushes notification with 'open folder' action using open_directory_command
                av_mod._on_recording_finished(rec_file)
                self.assertEqual(len(notif_srv.history), 1)
                rec = notif_srv.history[0]
                self.assertEqual(rec.action_label, "open folder")
                self.assertIsNotNone(rec.on_action)
                assert rec.on_action is not None
                rec.on_action()
                self.assertEqual(opened_targets[-1], ["thunar", "/tmp/recdir"])

                # 5. Popup notification card reports full minimum height, and clicking popup opens notifications widget
                from src.ui.island import DynamicIslandWindow
                isl_check = DynamicIslandWindow(cfg, niri=niri)
                try:
                    isl_check.state.trigger_event("notification", {"record": rec})
                    assert isl_check.popup_view is not None
                    card = isl_check.popup_view.cards_box.get_children()[0]
                    min_h, nat_h = card.get_preferred_height()
                    self.assertGreater(min_h, 60)
                    self.assertEqual(min_h, nat_h)

                    from types import SimpleNamespace

                    opened_notif: list[str] = []
                    assert isl_check.center_module is not None
                    isl_check.center_module._on_notification_clicked_to_expand = lambda: opened_notif.append("notif")
                    self.assertTrue(isl_check._handle_surface_click(SimpleNamespace(button=1)))
                    self.assertEqual(opened_notif, ["notif"])
                finally:
                    isl_check.shutdown()
        finally:
            notif_srv.shutdown()
            notif_win.shutdown()
            av_win.shutdown()

    def test_av_card_width_borders_live_smooth_resize_and_collapse_timeout(self):
        Gtk = _require_gtk(self)
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from src.config import IslandConfig
        from src.services.audio import AudioOutputStream
        from src.services.mpris import MprisState
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode, TimerScheduler
        from src.ui.audio_visual_tab import AudioVisualModule
        from src.ui.shell import IslandModuleWindow

        class _LocalScheduler(TimerScheduler):
            def __init__(self):
                self._next = 1
                self.pending: dict[int, tuple[float, object]] = {}

            def schedule(self, delay_seconds: float, callback):
                tid = self._next
                self._next += 1
                self.pending[tid] = (delay_seconds, callback)
                return tid

            def cancel(self, timer_id: int) -> None:
                self.pending.pop(timer_id, None)

            def flush(self) -> None:
                while self.pending:
                    tid = next(iter(self.pending))
                    _, cb = self.pending.pop(tid)
                    cb()

        streams = (
            AudioOutputStream(
                1,
                "ExtremelyLongBrowserProcessNameThatMightOverflow",
                "Very long audio stream title that should ellipsize cleanly within card width",
                "chromium",
                "chromium",
                80,
                False,
                True,
            ),
            AudioOutputStream(2, "Music Player Daemon", "Track Two", "", "mpd", 60, False, True),
        )
        mock_audio = MagicMock()
        mock_audio.get_streams.return_value = streams
        mock_audio.get_all_streams.return_value = streams
        mock_mpris = MagicMock()
        mock_mpris.get_state.return_value = MprisState(
            has_player=True, player_name="Spotify", title="Song", artist="Artist", playback_status="Playing"
        )

        # 1. Card widths align across all AV sections & Play Controls cards have bordered audio-stream-card class
        niri = NiriIntegration()
        av_mod = AudioVisualModule(mpris_service=mock_mpris, audio_outputs_service=mock_audio)
        av_win = IslandModuleWindow(
            module=av_mod,
            config=IslandConfig(reduced_motion=True),
            tab_config=IslandConfig(reduced_motion=True).audio_visual,
            niri=niri,
        )
        try:
            av_win.open_expanded_from_action()
            assert av_mod.audio_outputs_view is not None and av_mod.player_view is not None and av_mod.mpd_view is not None
            assert av_mod.visual_display_view is not None
            from src.services.display import DisplaySnapshot, OutputInfo

            av_mod.visual_display_view.refresh_display(
                DisplaySnapshot(
                    outputs=(OutputInfo("eDP-1", width=1920, height=1080, is_focused=True),),
                    recording=False,
                    recording_path=None,
                    recording_elapsed_s=0,
                    recorder_available=True,
                )
            )
            av_mod.audio_outputs_view.toggle_collapsed()
            av_win._sync_window_size()
            while Gtk.events_pending():
                Gtk.main_iteration()

            self.assertTrue(av_mod.player_view.card.get_style_context().has_class("audio-stream-card"))
            self.assertTrue(av_mod.mpd_view.card.get_style_context().has_class("audio-stream-card"))
            pc_w = av_mod.player_view.card.get_allocation().width
            ao_w = av_mod.audio_outputs_view.get_allocation().width
            vd_w = av_mod.visual_display_view.display_cards["eDP-1"].get_allocation().width
            self.assertEqual(ao_w, pc_w)
            self.assertEqual(vd_w, pc_w)
            ao_card0 = av_mod.audio_outputs_view.list_box.get_children()[0]
            self.assertLessEqual(ao_card0.get_allocation().width, ao_w)
        finally:
            av_win.shutdown()

        # 2. Dropdown toggle while EXPANDED & hovered starts immediate smooth resize animation, and
        #    Preview -> Expand -> Leave -> Re-enter -> Click collapse closes cleanly after leave_delay_ms
        sched = _LocalScheduler()
        cfg = IslandConfig(reduced_motion=False, transition_ms=200)
        av_mod2 = AudioVisualModule(mpris_service=mock_mpris, audio_outputs_service=mock_audio)
        av_win2 = IslandModuleWindow(
            module=av_mod2,
            config=cfg,
            tab_config=cfg.audio_visual,
            niri=niri,
            scheduler=sched,
        )
        try:
            av_win2._on_enter(av_win2.top_click_box, SimpleNamespace(detail=0))
            sched.flush()
            self.assertEqual(av_win2.state.mode, EdgeTabMode.PREVIEW)

            # Click to expand
            av_win2._handle_surface_click(SimpleNamespace(button=1))
            self.assertEqual(av_win2.state.mode, EdgeTabMode.EXPANDED)

            # Settle initial expand animation cleanly, keeping pointer inside
            assert av_win2.expanded_revealer is not None and av_win2.expanded_clip is not None
            with patch.object(av_win2.expanded_revealer, "get_child_revealed", return_value=True):
                av_win2._last_settled_expand_alt = int(round(av_win2._expanded_target_alt()))
                assert av_mod2.audio_outputs_view is not None
                before_alt = float(av_win2._last_settled_expand_alt)
                av_mod2.audio_outputs_view.toggle_collapsed()
                self.assertIsNotNone(av_win2._anim_from_expand_alt)
                self.assertIsNotNone(av_win2._anim_to_expand_alt)
                self.assertEqual(av_win2._anim_from_expand_alt, before_alt)
                self.assertGreater(av_win2._anim_to_expand_alt, before_alt)

                mid_us = av_win2._style_start_us + 100_000
                av_win2._apply_style_frame(mid_us, final=False)
                self.assertIsNotNone(av_win2._applied_expand_alt)
                assert av_win2._applied_expand_alt is not None
                self.assertGreater(av_win2._applied_expand_alt, before_alt)
                self.assertLess(av_win2._applied_expand_alt, av_win2._anim_to_expand_alt)

            # Cursor leaves then re-enters then clicks header to collapse -> late focus & stale pointer must NOT stick preview
            av_win2._surface_hovered = False
            av_win2.state.set_hovered(False)
            av_win2.state.set_focused(False)
            av_win2._on_enter(av_win2.top_click_box, SimpleNamespace(detail=0))
            self.assertTrue(av_win2.state.hovered)

            av_win2.show_preview_from_action(from_user_action=False)
            self.assertEqual(av_win2.state.mode, EdgeTabMode.PREVIEW)
            self.assertEqual(av_win2._desired_keyboard_mode, "none")

            # Simulate late Wayland keyboard focus notification after click
            orig_gp = av_win2.get_property
            av_win2.get_property = lambda k: True if k == "has-toplevel-focus" else orig_gp(k)
            av_win2._on_toplevel_focus_changed()
            self.assertFalse(av_win2.state.focused)

            # Simulate pointer leaving and _resync_hover running with stale X/Y
            av_win2._surface_hovered = False
            av_win2.state.set_hovered(False)
            self.assertFalse(av_win2._pointer_in_shell())
            av_win2._resync_hover()
            self.assertFalse(av_win2.state.hovered)

            sched.flush()
            self.assertEqual(av_win2.state.mode, EdgeTabMode.BUMP)
        finally:
            av_win2.shutdown()
            niri.shutdown()

    def test_bump_width_preferred_size_and_calculated_position(self):
        Gtk = _require_gtk(self)
        from unittest.mock import patch

        from src.config import BumpPositionConfig, EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import TabCoordinator
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.shell import GLibTimerScheduler, IslandModuleWindow
        from src.ui.workspaces_tab import WorkspacesModule

        cfg = IslandConfig(reduced_motion=True, transition_ms=0, floating=True, floating_gap=8)
        niri = NiriIntegration(start_stream=False)
        try:
            # Horizontal calculated position: center at 25% of 1000px = 250 -> bump [210, 290]
            h_tc = EdgeTabConfig(
                edge="top",
                anchor="top",
                bump_width=80,
                bump_depth=5,
                hover_padding=8,
                bump_position=BumpPositionConfig(anchor="top left", direction="right", percent=25.0),
            )
            h_win = IslandModuleWindow(
                module=NotificationsModule(),
                config=cfg,
                tab_config=h_tc,
                niri=niri,
                scheduler=GLibTimerScheduler(),
                coordinator=TabCoordinator(),
            )
            try:
                self.assertEqual(h_win.bump_view.get_preferred_width(), (80, 80))
                self.assertEqual(h_win.bump_view.get_preferred_height(), (5, 5))
                with patch.object(h_win, "_get_monitor_size", return_value=(1000, 800)):
                    margins = h_win._margin_tuple_for_hp(8, size=(80 + 16, 5 + 8))
                    # shell_x = 250 - 40 = 210; ml = 210 - hp(8) = 202
                    self.assertEqual(margins[3], 202)

                    # Vertical calculated position: 30% up from bottom (800 -> center at 560)
                    v_tc = EdgeTabConfig(
                        edge="left",
                        anchor="left",
                        bump_width=60,
                        bump_depth=5,
                        hover_padding=8,
                        bump_position=BumpPositionConfig(anchor="bottom left", direction="up", percent=30.0),
                    )
                    v_win = IslandModuleWindow(
                        module=WorkspacesModule(),
                        config=cfg,
                        tab_config=v_tc,
                        niri=niri,
                        scheduler=GLibTimerScheduler(),
                        coordinator=TabCoordinator(),
                    )
                    try:
                        self.assertEqual(v_win.bump_view.get_preferred_width(), (5, 5))
                        self.assertEqual(v_win.bump_view.get_preferred_height(), (60, 60))
                        with patch.object(v_win, "_get_monitor_size", return_value=(1000, 800)):
                            v_margins = v_win._margin_tuple_for_hp(8, size=(5 + 8, 60 + 16))
                            # center_y = 800 - 240 = 560; shell_y = 560 - 30 = 530; mt = 530 - 8 = 522
                            self.assertEqual(v_margins[0], 522)
                    finally:
                        v_win.shutdown()
            finally:
                h_win.shutdown()
        finally:
            niri.shutdown()

    def test_av_square_art_marquee_display_specs_and_dropdown_resize(self):
        Gtk = _require_gtk(self)

        from src.config import IslandConfig
        from src.services.audio import AudioOutputStream
        from src.services.display import DisplaySnapshot, OutputInfo
        from src.services.mpris import MprisState
        from src.services.niri import NiriIntegration
        from src.state import TabCoordinator
        from src.ui.audio_visual_tab import AudioVisualModule
        from src.ui.modules import AUDIO_ART_SIZE
        from src.ui.shell import GLibTimerScheduler, IslandModuleWindow

        class _StubMpris:
            def __init__(self):
                self.title = "Very Long Track Title That Scrolls Continuously Across Card"

            def get_state(self):
                return MprisState(
                    has_player=True,
                    player_name="spotify",
                    playback_status="Playing",
                    title=self.title,
                    artist="Artist Name",
                    length_us=2_000_000,
                    position_us=500_000,
                )

            def refresh_position(self):
                return self.get_state()

        class _StubAudio:
            def get_streams(self):
                return (
                    AudioOutputStream(1, "Firefox", "Stream", "firefox", "firefox", 60, False, True),
                )

            def get_all_streams(self):
                return self.get_streams()

            def refresh_active(self):
                return self.get_streams()

        cfg = IslandConfig(reduced_motion=False, transition_ms=200)
        niri = NiriIntegration(start_stream=False)
        mpris = _StubMpris()
        av_mod = AudioVisualModule(mpris_service=mpris, audio_outputs_service=_StubAudio())
        av_win = IslandModuleWindow(
            module=av_mod,
            config=cfg,
            tab_config=cfg.audio_visual,
            niri=niri,
            scheduler=GLibTimerScheduler(),
            coordinator=TabCoordinator(),
        )
        try:
            assert av_mod.display_service is not None
            av_mod.display_service.snapshot = lambda: DisplaySnapshot(  # type: ignore[method-assign]
                outputs=(
                    OutputInfo(
                        name="eDP-1",
                        make="BOE",
                        model="Panel",
                        width=2880,
                        height=1920,
                        refresh_hz=120.0,
                        scale=2.0,
                        vrr_enabled=True,
                        is_focused=True,
                    ),
                ),
                recording=False,
                recording_path=None,
                recording_elapsed_s=0,
                recorder_available=True,
            )
            av_win.open_expanded_from_action()
            while Gtk.events_pending():
                Gtk.main_iteration()
            av_win._sync_window_size()

            # 1. Play Controls square art matches stacked right column height (> compact 46px)
            card = av_mod.player_view.card
            req_w, req_h = card.art_box.get_size_request()
            self.assertEqual(req_w, req_h)
            self.assertGreater(req_w, AUDIO_ART_SIZE)
            self.assertIsNotNone(card.right_col)
            assert card.right_col is not None
            self.assertLessEqual(abs(req_h - card.right_col.get_preferred_height()[1]), 2)

            # 2. Marquee keeps scroll offset across identical 1s refreshes and resets on real track change
            card.title_lbl._scroll_offset = 42.0
            av_mod.player_view.refresh(mpris.get_state(), audio_stream=None)
            self.assertEqual(card.title_lbl._scroll_offset, 42.0)
            mpris.title = "Completely Different Next Track"
            av_mod.player_view.refresh(mpris.get_state(), audio_stream=None)
            self.assertEqual(card.title_lbl._scroll_offset, 0.0)

            # 3. Display card shows hardware subtitle, spec pills, and limits height to preview image
            disp_card = av_mod.visual_display_view.display_cards["eDP-1"]
            self.assertEqual(disp_card.subtitle_label.get_text(), "BOE Panel")
            self.assertGreaterEqual(len(disp_card.specs_row.get_children()), 4)
            self.assertIsNotNone(disp_card.preview_thumb)
            _thumb_w, thumb_h = disp_card.preview_thumb.get_size_request()
            card_min_h, card_nat_h = disp_card.get_preferred_height()
            self.assertEqual(card_min_h, thumb_h)
            self.assertEqual(card_nat_h, thumb_h)

            # 4. Play Controls has no horizontal separator between MPRIS and MPD cards
            assert av_mod.play_controls_view is not None
            pc_children = av_mod.play_controls_view.body_box.get_children()
            self.assertEqual(pc_children, [av_mod.player_view, av_mod.mpd_view])
            self.assertFalse(any(isinstance(ch, Gtk.Separator) for ch in pc_children))
            self.assertIsNone(getattr(av_mod, "mpd_divider", None))

            # 5. Dropdown toggle animates smoothly without requiring manual get_child_revealed mock
            from gi.repository import GLib

            if av_win.expanded_clip is not None and av_win.expanded_clip.get_allocation().height <= 10:
                loop = GLib.MainLoop()
                GLib.timeout_add(50, lambda: (loop.quit(), False)[1])
                loop.run()
            av_win._anim_from_expand_alt = None
            av_win._anim_to_expand_alt = None
            av_win._sync_window_size()
            assert av_mod.audio_outputs_view is not None
            av_mod.audio_outputs_view.toggle_collapsed()
            self.assertIsNotNone(av_win._anim_from_expand_alt)
            self.assertIsNotNone(av_win._anim_to_expand_alt)
            self.assertGreater(av_win._anim_to_expand_alt, av_win._anim_from_expand_alt)
        finally:
            av_win.shutdown()
            niri.shutdown()

    def test_bump_color_applied_only_in_bump_mode(self):
        Gtk = _require_gtk(self)
        from gi.repository import Gdk

        from src.config import DEFAULT_DARK_PALETTE, DEFAULT_LIGHT_PALETTE, EdgeTabConfig, IslandConfig, ThemeModeConfig
        from src.services.niri import NiriIntegration
        from src.state import TabCoordinator
        from src.theme import build_override_css, render_stylesheet
        from src.ui.notifications_tab import NotificationsModule
        from src.ui.shell import GLibTimerScheduler, IslandModuleWindow

        cfg = IslandConfig(
            reduced_motion=True,
            transition_ms=0,
            opacity=1.0,
            light=ThemeModeConfig(palette=dict(DEFAULT_LIGHT_PALETTE), colors={"bump": "3E8FB0"}),
            dark=ThemeModeConfig(palette=dict(DEFAULT_DARK_PALETTE), colors={"bump": "EB6F92"}),
            notifications=EdgeTabConfig(
                edge="top",
                anchor="top left",
            ),
        )
        screen = Gdk.Screen.get_default()
        self.assertIsNotNone(screen)
        base_prov = Gtk.CssProvider()
        over_prov = Gtk.CssProvider()
        base_prov.load_from_data(render_stylesheet(cfg, "light").encode("utf-8"))
        over_prov.load_from_data(build_override_css(cfg, "light", reduced_motion=True).encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(screen, base_prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        Gtk.StyleContext.add_provider_for_screen(screen, over_prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)

        niri = NiriIntegration(start_stream=False)
        win = IslandModuleWindow(
            module=NotificationsModule(),
            config=cfg,
            tab_config=cfg.notifications,
            niri=niri,
            scheduler=GLibTimerScheduler(),
            coordinator=TabCoordinator(),
        )
        try:
            ctx = win.shell.get_style_context()
            self.assertTrue(ctx.has_class("bump"))
            bump_bg = ctx.get_background_color(ctx.get_state())
            # Light bump color #3E8FB0 -> (62, 143, 176)
            self.assertAlmostEqual(bump_bg.red, 62 / 255.0, places=2)
            self.assertAlmostEqual(bump_bg.green, 143 / 255.0, places=2)
            self.assertAlmostEqual(bump_bg.blue, 176 / 255.0, places=2)

            # Switch to dark mode -> dark bump color #EB6F92 -> (235, 111, 146)
            base_prov.load_from_data(render_stylesheet(cfg, "dark").encode("utf-8"))
            over_prov.load_from_data(build_override_css(cfg, "dark", reduced_motion=True).encode("utf-8"))
            dark_bump_bg = ctx.get_background_color(ctx.get_state())
            self.assertAlmostEqual(dark_bump_bg.red, 235 / 255.0, places=2)
            self.assertAlmostEqual(dark_bump_bg.green, 111 / 255.0, places=2)
            self.assertAlmostEqual(dark_bump_bg.blue, 146 / 255.0, places=2)

            win.show_preview_from_action(from_user_action=True)
            self.assertFalse(ctx.has_class("bump"))
            preview_bg = ctx.get_background_color(ctx.get_state())
            # Dark bg00 #232136 -> (35, 33, 54)
            self.assertAlmostEqual(preview_bg.red, 35 / 255.0, places=2)
            self.assertAlmostEqual(preview_bg.green, 33 / 255.0, places=2)
            self.assertAlmostEqual(preview_bg.blue, 54 / 255.0, places=2)
        finally:
            win.shutdown()
            niri.shutdown()
            Gtk.StyleContext.remove_provider_for_screen(screen, over_prov)
            Gtk.StyleContext.remove_provider_for_screen(screen, base_prov)

    def test_sliders_drag_and_release_behavior(self):
        Gtk = _require_gtk(self)
        from gi.repository import Gdk
        from src.ui.audio_visual_tab import SystemControlsView
        from src.ui.modules import AudioCardView

        def _drag_slider(container, slider) -> None:
            win = Gtk.OffscreenWindow()
            win.set_size_request(320, 120)
            win.add(container)
            win.show_all()
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
            ev_win = slider.scale.get_window() or win.get_window()
            alloc = slider.scale.get_allocation()
            cy = alloc.y + alloc.height / 2.0
            try:
                for kind, x, state, t in (
                    (Gdk.EventType.BUTTON_PRESS, alloc.x + alloc.width * 0.25, 0, 100),
                    (Gdk.EventType.MOTION_NOTIFY, alloc.x + alloc.width * 0.55, Gdk.ModifierType.BUTTON1_MASK, 110),
                    (Gdk.EventType.MOTION_NOTIFY, alloc.x + alloc.width * 0.80, Gdk.ModifierType.BUTTON1_MASK, 120),
                    (Gdk.EventType.BUTTON_RELEASE, alloc.x + alloc.width * 0.80, Gdk.ModifierType.BUTTON1_MASK, 130),
                ):
                    ev = Gdk.Event.new(kind)
                    ev.window = ev_win
                    ev.x = x
                    ev.y = cy
                    if kind != Gdk.EventType.MOTION_NOTIFY:
                        ev.button = 1
                    ev.state = state
                    ev.set_device(pointer)
                    ev.time = t
                    slider.scale.event(ev)
                    while Gtk.events_pending():
                        Gtk.main_iteration_do(False)
            finally:
                win.remove(container)
                win.destroy()

        # 1. AudioCardView (Play Controls & Audio Outputs): volume drags live, seek commits only on release.
        seeks: list[float] = []
        vols: list[float] = []
        card = AudioCardView(
            show_media_controls=True,
            on_seek=lambda f: seeks.append(f),
            on_set_volume=lambda v: vols.append(v),
        )
        assert card.seek_slider is not None
        self.assertTrue(card.seek_slider._commit_on_release)
        self.assertFalse(card.vol_slider._commit_on_release)

        # Dragging seek_slider fires on_seek exactly once on release
        card.seek_slider.set_interactive(True)
        _drag_slider(card, card.seek_slider)
        self.assertEqual(len(seeks), 1)

        # Dragging vol_slider fires on_set_volume continuously during drag (> 1 call before release)
        card.vol_slider.set_interactive(True)
        _drag_slider(card, card.vol_slider)
        self.assertGreaterEqual(len(vols), 2)

        # 2. SystemControlsView: both brightness and volume sliders update continuously during drag
        bl_vals: list[int] = []
        sys_vols: list[int] = []
        sys_ctrl = SystemControlsView(
            has_backlight=True,
            initial_brightness=20,
            on_set_brightness=lambda p: bl_vals.append(p),
            initial_volume=(20, False),
            on_set_volume=lambda p: sys_vols.append(p),
            on_toggle_mute=lambda: None,
        )
        assert sys_ctrl.brightness_slider is not None
        _drag_slider(sys_ctrl, sys_ctrl.brightness_slider)
        _drag_slider(sys_ctrl, sys_ctrl.volume_slider)
        self.assertGreaterEqual(len(bl_vals), 2)
        self.assertGreaterEqual(len(sys_vols), 2)

    def test_center_preview_shows_date(self):
        _require_gtk(self)
        import time
        from src.config import load_config
        from src.services.niri import NiriIntegration
        from src.state import IslandMode
        from src.ui.island import DynamicIslandWindow

        cfg = load_config("/nonexistent")
        niri = NiriIntegration(start_stream=False)
        isl = DynamicIslandWindow(cfg, niri=niri)
        try:
            isl.show_from_action()
            self.assertEqual(isl.state.mode, IslandMode.COMPACT)
            assert isl.compact_pill is not None
            self.assertTrue(isl.compact_pill.date_revealer.get_visible())
            self.assertTrue(isl.compact_pill.date_revealer.get_reveal_child())
            self.assertEqual(isl.compact_pill.date_label.get_text(), time.strftime("%A, %x"))
        finally:
            isl.shutdown()
            niri.shutdown()

    def test_floating_collapse_never_shows_edge_attached_curve(self):
        Gtk = _require_gtk(self)
        import cairo
        from gi.repository import Gdk
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration
        from src.state import EdgeTabMode
        from src.ui.elements import UIText
        from src.ui.module_base import ModuleContext
        from src.ui.shell import EdgeWidgetModule, IslandModuleWindow

        class _FloatMod(EdgeWidgetModule):
            module_id = "flt"
            expandable = False

            def build_preview(self, _ctx: ModuleContext):
                return UIText("Floating Preview")

        cfg = IslandConfig(reduced_motion=False, transition_ms=200, floating=True, floating_gap=4)
        tc = EdgeTabConfig(edge="top", anchor="top right", bump_width=80, bump_depth=5)
        niri = NiriIntegration(start_stream=False)
        win = IslandModuleWindow(module=_FloatMod(), config=cfg, tab_config=tc, niri=niri)
        try:
            win.show_preview_from_action()
            win._cancel_anim_ticks()
            win._style_end_us = 0
            win._size_end_us = 0
            win._hard_cap_us = 0
            win._step_animation()
            self.assertTrue(win.shell._floating)

            # Collapse preview -> bump: shell must stay in floating draw mode throughout collapse
            win.hide_to_bump()
            self.assertEqual(win.state.mode, EdgeTabMode.BUMP)
            self.assertTrue(win.shell._floating)
            self.assertTrue(win.shell.get_style_context().has_class("floating"))

            # Draw mid-collapse and confirm top-left edge pixels (0, 0) and (2, 0) are NOT filled by an edge-attached flare
            prov = Gtk.CssProvider()
            prov.load_from_data(b"#flt-shell { background-color: #ff0000; border-color: #00ff00; }")
            win.shell.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            win._apply_style_frame(win._style_start_us + 80_000, final=False)
            self.assertTrue(win.shell._floating)
            win.shell.set_halign(Gtk.Align.FILL)
            win.shell.set_valign(Gtk.Align.FILL)
            win.shell.get_preferred_width()
            win.shell.get_preferred_height()
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = 0, 0, 160, 40
            win.shell.size_allocate(rect)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 160, 40)
            cr = cairo.Context(surf)
            win.shell.do_draw(cr)
            surf.flush()
            data = surf.get_data()
            # Top-left corner (0, 0) and (2, 0) must be transparent in floating rounded rect (edge-attached flare fills (2, 0))
            self.assertEqual(data[3], 0)
            self.assertEqual(data[2 * 4 + 3], 0)

            # Once animation settles at the end, floating settles off for the edge bump
            win._cancel_anim_ticks()
            win._style_end_us = 0
            win._size_end_us = 0
            win._hard_cap_us = 0
            win._step_animation()
            self.assertFalse(win.shell._floating)
            self.assertFalse(win.shell.get_style_context().has_class("floating"))
        finally:
            win.shutdown()
            niri.shutdown()

    def test_input_ignored_during_shape_size_animation(self):
        _require_gtk(self)
        from types import SimpleNamespace
        from unittest.mock import patch
        from gi.repository import Gdk
        from src.config import EdgeTabConfig, IslandConfig
        from src.services.niri import NiriIntegration, NiriState, WindowInfo, WorkspaceInfo
        from src.state import EdgeTabMode
        from src.ui.shell import IslandModuleWindow
        from src.ui.workspaces_tab import WorkspacesModule

        cfg = IslandConfig(reduced_motion=False, transition_ms=200)
        tc = EdgeTabConfig(edge="left", anchor="top left", bump_width=80, bump_depth=5)
        niri = NiriIntegration(start_stream=False)
        ws_mod = WorkspacesModule()
        ws_win = IslandModuleWindow(module=ws_mod, config=cfg, tab_config=tc, niri=niri)
        try:
            w1 = WindowInfo(10, "Term", "foot", 100, 1, True, False, False, 1, 1)
            st = NiriState(
                workspaces={1: WorkspaceInfo(1, 1, None, "eDP-1", True, True, False, 10, (w1,))},
                windows={10: w1},
                focused_output="eDP-1",
            )
            ws_mod.refresh(st)
            ws_win.show_preview_from_action()
            self.assertEqual(ws_win.state.mode, EdgeTabMode.PREVIEW)
            self.assertTrue(ws_win._anim_interaction_locked)
            self.assertTrue(ws_win.top_click_box.get_above_child())

            assert ws_mod.view is not None
            # Hovering workspace, flyout, or window during preview animation must NOT activate flyout
            ws_mod.view._on_ws_enter(1)
            self.assertIsNone(ws_mod.view._hovered_ws_id)
            self.assertFalse(ws_mod.view.flyout_revealer.get_visible())
            ws_mod.view.window_bar._on_win_enter(10)
            self.assertIsNone(ws_mod.view.window_bar._hovered_win_id)

            # Pressing Escape or clicking during animation is ignored
            ws_win._on_key_press(ws_win, SimpleNamespace(keyval=Gdk.KEY_Escape))
            self.assertEqual(ws_win.state.mode, EdgeTabMode.PREVIEW)
            with patch.object(niri, "focus_workspace") as mock_focus_ws:
                ws_mod.view._ws_buttons[1].clicked()
                mock_focus_ws.assert_not_called()

            # Once animation settles, input & workspace flyout work normally
            ws_win._cancel_anim_ticks()
            ws_win._style_end_us = 0
            ws_win._size_end_us = 0
            ws_win._hard_cap_us = 0
            ws_win._step_animation()
            self.assertFalse(ws_win._anim_interaction_locked)
            self.assertFalse(ws_win.top_click_box.get_above_child())

            ws_mod.view._on_ws_enter(1)
            self.assertEqual(ws_mod.view._hovered_ws_id, 1)
            self.assertTrue(ws_mod.view.flyout_revealer.get_visible())
        finally:
            ws_win.shutdown()
            niri.shutdown()


if __name__ == "__main__":
    unittest.main()
