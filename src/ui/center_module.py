"""Center Dynamic Island widget module built on the unified IslandModuleWindow shell."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box

from ..config import IslandConfig
from ..services.audio import AudioOutputStream, AudioOutputsService, find_matching_audio_stream
from ..services.battery import BatteryService
from ..services.feedback import FeedbackState, FeedbackWatcher
from ..services.mpd import MpdService, MpdState
from ..services.mpris import MprisService, MprisState
from ..services.notifications import NotificationRecord, NotificationService
from ..state import IslandMode, IslandSnapshot, IslandStateMachine, TabCoordinator, TimerScheduler
from .compact import CompactPill
from .module_base import ModePresentation, ModuleContext, WidgetModule
from .modules import (
    AudioOutputsSectionView,
    NotificationsSectionView,
    PlayControlsSectionView,
    PlayerSectionView,
)
from .transient import BarOnlyView, MultiNotificationPopupView, MusicPopupView


class CenterModule(WidgetModule):
    """Dynamic Island module providing clock/battery compact pill, popups, OSD, and expanded hub."""

    module_id = "center"
    expandable = True
    handles_hover_delays = False

    def __init__(self, config: IslandConfig):
        self.config = config
        self._ctx: ModuleContext | None = None
        self.state: IslandStateMachine | None = None
        self._services_ready = False
        self._music_popup_source = "mpris"
        self._intentional_music_source: str | None = None
        self._intentional_music_until_us: int = 0
        self._intentional_music_fallback_id: int | None = None

        self.compact_pill: CompactPill | None = None
        self.popup_view: MultiNotificationPopupView | None = None
        self.music_popup_view: MusicPopupView | None = None
        self.bar_view: BarOnlyView | None = None
        self.player_view: PlayerSectionView | None = None
        self.mpd_divider: Gtk.Separator | None = None
        self.mpd_view: PlayerSectionView | None = None
        self.play_controls_view: PlayControlsSectionView | None = None
        self.audio_divider: Gtk.Separator | None = None
        self.audio_outputs_view: AudioOutputsSectionView | None = None
        self.section_divider: Gtk.Separator | None = None
        self.notif_view: NotificationsSectionView | None = None

        self.notif_service: NotificationService | None = None
        self.mpris_service: MprisService | None = None
        self.mpd_service: MpdService | None = None
        self.battery_service: BatteryService | None = None
        self.feedback: FeedbackWatcher | None = None
        self.audio_outputs_service: AudioOutputsService | None = None

    def create_state_machine(
        self,
        *,
        ctx: ModuleContext,
        scheduler: TimerScheduler,
        coordinator: TabCoordinator,
        on_change: Callable[[Any], None],
    ) -> IslandStateMachine:
        self._ctx = ctx
        self.state = IslandStateMachine(
            config=ctx.config,
            scheduler=scheduler,
            on_change=on_change,
            on_restore_focus=ctx.niri.restore_focused_window,
            on_capture_focus=ctx.niri.capture_focused_window,
            on_expanded=lambda: coordinator.notify_expanded("center"),
        )
        coordinator.register("center", self.state)
        return self.state

    def build_preview(self, ctx: ModuleContext) -> Gtk.Widget:
        self._ctx = ctx
        self.compact_pill = CompactPill(
            reduced_motion=ctx.reduced_motion,
            transition_ms=ctx.transition_ms,
        )
        return self.compact_pill

    def build_transients(self, ctx: ModuleContext) -> dict[str, Gtk.Widget]:
        self._ctx = ctx
        content_w = max(280, ctx.config.notification_content_width(ctx.tab_config.max_expanded_width))
        popup_w = min(520, content_w)
        music_popup_w = min(420, max(280, ctx.config.expanded_content_width(ctx.tab_config.max_expanded_width)))
        self.popup_view = MultiNotificationPopupView(
            on_expand=self._on_notification_clicked_to_expand,
            on_open_app=self._open_notification_app,
            on_dismiss=self._dismiss_popup_notification,
            can_open_app=self._can_open_notification_app,
            popup_width=popup_w,
        )
        self.music_popup_view = MusicPopupView(
            on_expand=self._on_music_clicked_to_expand,
            on_previous=lambda: self.mpris_service.previous() if self.mpris_service else None,
            on_play_pause=lambda: self.mpris_service.play_pause() if self.mpris_service else None,
            on_next=lambda: self.mpris_service.next() if self.mpris_service else None,
            on_seek=lambda frac: self.mpris_service.seek_to_fraction(frac) if self.mpris_service else None,
            on_toggle_mute=self._toggle_mpris_mute,
            on_set_volume=self._set_mpris_volume,
            on_art_click=self._focus_mpris_player_window,
            popup_width=music_popup_w,
        )
        self.bar_view = BarOnlyView()
        return {
            "notification": self.popup_view,
            "music": self.music_popup_view,
            "bar_only": self.bar_view,
        }

    def build_expanded(self, ctx: ModuleContext) -> Gtk.Widget:
        self._ctx = ctx
        self.player_view = PlayerSectionView(
            on_previous=lambda: self.mpris_service.previous() if self.mpris_service else None,
            on_play_pause=lambda: self.mpris_service.play_pause() if self.mpris_service else None,
            on_next=lambda: self.mpris_service.next() if self.mpris_service else None,
            on_seek=lambda frac: self.mpris_service.seek_to_fraction(frac) if self.mpris_service else None,
            on_toggle_mute=self._toggle_mpris_mute,
            on_set_volume=self._set_mpris_volume,
            on_art_click=self._focus_mpris_player_window,
            on_select_source=lambda bus_name: self.mpris_service.select_player(bus_name) if self.mpris_service else None,
        )
        self.player_view.set_no_show_all(True)

        self.mpd_divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        self.mpd_divider.set_name("mpd-divider")
        self.mpd_divider.set_no_show_all(True)

        self.mpd_view = PlayerSectionView(
            on_previous=lambda: self.mpd_service.previous() if self.mpd_service else None,
            on_play_pause=lambda: self.mpd_service.play_pause() if self.mpd_service else None,
            on_next=lambda: self.mpd_service.next() if self.mpd_service else None,
            on_seek=lambda frac: self.mpd_service.seek_to_fraction(frac) if self.mpd_service else None,
            on_toggle_mute=self._toggle_mpd_mute,
            on_set_volume=self._set_mpd_volume,
            on_art_click=None,
        )
        self.mpd_view.set_no_show_all(True)
        self.mpd_view.hide()

        self.play_controls_view = PlayControlsSectionView(
            player_view=self.player_view,
            mpd_divider=self.mpd_divider,
            mpd_view=self.mpd_view,
            default_collapsed=not ctx.config.center_sections.play_controls_default_open,
            on_collapsed_changed=self._on_expanded_section_collapsed_changed,
        )

        self.audio_divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        self.audio_divider.set_name("audio-divider")
        self.audio_divider.set_no_show_all(True)

        content_w = max(280, ctx.config.notification_content_width(ctx.tab_config.max_expanded_width))
        self.audio_outputs_view = AudioOutputsSectionView(
            on_toggle_mute=lambda sid: self.audio_outputs_service.toggle_mute(sid) if self.audio_outputs_service else None,
            on_set_volume=lambda sid, pct: self.audio_outputs_service.set_volume(sid, pct) if self.audio_outputs_service else None,
            on_focus_stream=self._focus_audio_stream_window,
            can_focus_stream=self._can_focus_audio_stream,
            on_collapsed_changed=self._on_expanded_section_collapsed_changed,
            default_collapsed=not ctx.config.center_sections.audio_outputs_default_open,
            max_width=content_w,
        )

        self.section_divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        self.section_divider.set_name("section-divider")
        self.section_divider.set_no_show_all(True)

        self.notif_view = NotificationsSectionView(
            on_open_app=self._open_notification_app,
            on_dismiss=lambda lid: self.notif_service.dismiss(lid) if self.notif_service else None,
            on_clear=lambda: self.notif_service.clear_history() if self.notif_service else None,
            can_open_app=self._can_open_notification_app,
            on_collapsed_changed=self._on_expanded_section_collapsed_changed,
            default_collapsed=not ctx.config.center_sections.notifications_default_open,
            max_width=content_w,
        )

        self.sections_box = Box(
            name="center-expanded-sections",
            orientation="v",
            spacing=6,
            children=[
                self.play_controls_view,
                self.section_divider,
                self.notif_view,
                self.audio_divider,
                self.audio_outputs_view,
            ],
        )

        # Initialize system services after UI components exist
        self.notif_service = NotificationService(
            history_limit=ctx.config.notification_history_limit,
            mode=ctx.config.notification_mode,
            suppress_popups_when_external_daemon=ctx.config.suppress_popups_when_external_daemon,
            on_new=self._on_new_notification,
            on_history_changed=self._refresh_notifications_view,
        )
        self.mpris_service = MprisService(
            on_state_changed=self._on_mpris_state_changed,
            on_meaningful_event=None,
        )
        self.mpd_service = MpdService(
            on_state_changed=self._on_mpd_state_changed,
            on_meaningful_event=None,
        )
        self.battery_service = BatteryService(
            warning_threshold=ctx.config.battery_warning_threshold,
            critical_threshold=ctx.config.battery_critical_threshold,
            on_battery_changed=self._on_battery_changed,
        )
        self.feedback = FeedbackWatcher(
            on_volume=self._on_volume_changed,
            on_brightness=self._on_brightness_changed,
            on_power_supply=self.battery_service.notify_power_supply_uevent,
        )
        self.audio_outputs_service = AudioOutputsService(
            audio=self.feedback.audio_service,
            on_change=self._on_audio_outputs_changed,
        )

        self._services_ready = True
        assert self.compact_pill is not None
        self.compact_pill.update_battery(self.battery_service.get_battery())
        self.sync_expanded_sections()
        return self.sections_box

    def _padding_for_mode(self, mode: IslandMode) -> tuple[float, float, float, float]:
        cfg = self.config
        edge = self._ctx.tab_config.edge if self._ctx is not None else "top"
        if mode == IslandMode.BUMP:
            return (0.0, 0.0, 0.0, 0.0)
        if edge in ("left", "right"):
            py = float(cfg.flare_radius + cfg.compact_padding_y if mode == IslandMode.COMPACT else cfg.flare_radius + cfg.expanded_padding)
            if mode == IslandMode.COMPACT:
                px_a = float(cfg.compact_padding_x)
                px_f = float(cfg.compact_padding_x)
            else:
                px_a = float(cfg.expanded_padding)
                px_f = float(cfg.expanded_bottom_padding)
            return (py, px_f, py, px_a) if edge == "left" else (py, px_a, py, px_f)

        if mode == IslandMode.COMPACT:
            pad = (
                float(cfg.compact_padding_y),
                float(cfg.compact_shell_padding_x),
                float(cfg.compact_padding_y),
                float(cfg.compact_shell_padding_x),
            )
            return pad
        if mode == IslandMode.EXPANDED:
            if edge == "bottom":
                return (
                    float(cfg.expanded_menu_bottom_padding),
                    float(cfg.expanded_shell_padding_x),
                    float(cfg.expanded_header_padding_y),
                    float(cfg.expanded_shell_padding_x),
                )
            return (
                float(cfg.expanded_header_padding_y),
                float(cfg.expanded_shell_padding_x),
                float(cfg.expanded_menu_bottom_padding),
                float(cfg.expanded_shell_padding_x),
            )
        if edge == "bottom":
            return (
                float(cfg.expanded_bottom_padding),
                float(cfg.expanded_shell_padding_x),
                float(cfg.expanded_padding),
                float(cfg.expanded_shell_padding_x),
            )
        return (
            float(cfg.expanded_padding),
            float(cfg.expanded_shell_padding_x),
            float(cfg.expanded_bottom_padding),
            float(cfg.expanded_shell_padding_x),
        )

    def describe_snapshot(self, snap: IslandSnapshot, _prev_mode: str | None) -> ModePresentation:
        kb_mode = (
            "none"
            if not snap.revealed_by_user
            or snap.mode
            in (
                IslandMode.BUMP,
                IslandMode.BAR_ONLY,
                IslandMode.NOTIFICATION_POPUP,
                IslandMode.MUSIC_POPUP,
            )
            else "on-demand"
        )
        above = snap.mode in (IslandMode.BUMP, IslandMode.COMPACT, IslandMode.EXPANDED)
        pad = self._padding_for_mode(snap.mode)

        def _with_hover(base: tuple[str, ...]) -> tuple[str, ...]:
            return base + ("hovered",) if snap.hovered and snap.mode != IslandMode.BUMP else base

        if snap.mode == IslandMode.BUMP:
            if self.compact_pill is not None:
                self.compact_pill.set_expanded(False)
            return ModePresentation(
                stack_child="bump",
                expanded=False,
                style_classes=("bump",),
                bottom_radius=4.0,
                border_width=0.0,
                padding=pad,
                top_click_above_child=True,
                keyboard_mode="none",
                enable_1s_tick=False,
                clear_focus=True,
            )

        if snap.mode == IslandMode.BAR_ONLY and snap.bar_payload is not None:
            if self.compact_pill is not None:
                self.compact_pill.set_expanded(False)
            if self.bar_view is not None:
                self.bar_view.update_level(
                    kind=snap.bar_kind or "volume",
                    percentage=int(snap.bar_payload.get("percentage", 0)),
                    muted=bool(snap.bar_payload.get("muted", False)),
                )
            return ModePresentation(
                stack_child="bar_only",
                expanded=False,
                style_classes=_with_hover(("bar-only",)),
                bottom_radius=14.0,
                padding=pad,
                top_click_above_child=above,
                keyboard_mode=kb_mode,
                enable_1s_tick=False,
            )

        if snap.mode == IslandMode.NOTIFICATION_POPUP and snap.popup_records:
            if self.compact_pill is not None:
                self.compact_pill.set_expanded(False)
            if self.popup_view is not None:
                self.popup_view.show_notifications(snap.popup_records)
            has_crit = any(r.urgency == "critical" for r in snap.popup_records)
            cls = "temp-notification-critical" if has_crit else "temp-notification"
            return ModePresentation(
                stack_child="notification",
                expanded=False,
                style_classes=_with_hover((cls,)),
                bottom_radius=16.0,
                padding=pad,
                top_click_above_child=above,
                keyboard_mode=kb_mode,
                enable_1s_tick=False,
            )

        if snap.mode == IslandMode.MUSIC_POPUP:
            if self.compact_pill is not None:
                self.compact_pill.set_expanded(False)
            return ModePresentation(
                stack_child="music",
                expanded=False,
                style_classes=_with_hover(("temp-music",)),
                bottom_radius=16.0,
                padding=pad,
                top_click_above_child=above,
                keyboard_mode=kb_mode,
                enable_1s_tick=True,
            )

        if snap.mode == IslandMode.EXPANDED:
            if self.compact_pill is not None and self.battery_service is not None:
                self.compact_pill.update_time()
                self.compact_pill.update_battery(self.battery_service.get_battery())
                self.compact_pill.set_expanded(True)
            if self.audio_outputs_service is not None:
                self.audio_outputs_service.refresh_active()
            self.sync_expanded_sections()
            return ModePresentation(
                stack_child="preview",
                expanded=True,
                style_classes=_with_hover(("expanded",)),
                bottom_radius=16.0,
                padding=pad,
                top_click_above_child=above,
                keyboard_mode=kb_mode,
                enable_1s_tick=True,
            )

        # COMPACT
        if self.compact_pill is not None and self.battery_service is not None:
            self.compact_pill.update_time()
            self.compact_pill.update_battery(self.battery_service.get_battery())
            self.compact_pill.set_expanded(False)
        return ModePresentation(
            stack_child="preview",
            expanded=False,
            style_classes=_with_hover(("compact",)),
            bottom_radius=14.0,
            padding=pad,
            top_click_above_child=above,
            keyboard_mode=kb_mode,
            enable_1s_tick=True,
            clear_focus=not snap.focused,
        )

    def on_top_clicked(self, event: Gdk.EventButton | None, _mode_value: str) -> bool:
        if self.state is None or self._ctx is None:
            return False
        if self.state.mode == IslandMode.BUMP:
            self.state.set_hovered(True)
            return True
        if self.state.mode in (IslandMode.COMPACT, IslandMode.EXPANDED):
            self.state.click_time_pill()
            if self.state.mode in (IslandMode.COMPACT, IslandMode.EXPANDED):
                self._ctx.present_and_focus(False)
            return True
        return False

    def on_key_press(self, event: Gdk.EventKey, _mode_value: str) -> bool:
        if self.state is None:
            return False
        if self.state.mode == IslandMode.COMPACT and event.keyval in (
            Gdk.KEY_Return,
            Gdk.KEY_KP_Enter,
            Gdk.KEY_space,
        ):
            self.state.click_time_pill()
            self.on_focus_first()
            return True
        return False

    def on_focus_first(self) -> None:
        if (
            self.play_controls_view is not None
            and self.play_controls_view.get_visible()
            and not self.play_controls_view.collapsed
        ):
            if self.player_view is not None and self.player_view.get_visible() and self.player_view.play_btn.get_sensitive():
                self.player_view.play_btn.grab_focus()
                return
            if self.mpd_view is not None and self.mpd_view.get_visible() and self.mpd_view.play_btn.get_sensitive():
                self.mpd_view.play_btn.grab_focus()
                return
        if self.play_controls_view is not None and self.play_controls_view.get_visible():
            self.play_controls_view.collapse_btn.grab_focus()
            return
        if self.audio_outputs_view is not None and self.audio_outputs_view.get_visible():
            self.audio_outputs_view.collapse_btn.grab_focus()
            return
        if self.notif_view is not None and self.notif_view.get_visible():
            if not self.notif_view.collapsed and self.notif_view._cards:
                self.notif_view._cards[0].grab_focus()
            else:
                self.notif_view.collapse_btn.grab_focus()

    def on_apply_constraints(self, safe_max_w: int, _safe_max_h: int) -> None:
        safe_content_w = self.config.expanded_content_width(safe_max_w)
        content_w = max(280, self.config.notification_content_width(safe_max_w))
        if self.popup_view is not None:
            self.popup_view.set_popup_width(min(520, content_w))
        if self.music_popup_view is not None:
            self.music_popup_view.set_popup_width(min(520, max(280, safe_content_w)))
        if self.audio_outputs_view is not None:
            self.audio_outputs_view.scroll.set_min_content_width(content_w)
            self.audio_outputs_view.scroll.set_max_content_width(content_w)
        if self.notif_view is not None:
            self.notif_view.scroll.set_min_content_width(content_w)
            self.notif_view.scroll.set_max_content_width(content_w)

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if (
            self.audio_outputs_view is None
            or self.notif_view is None
            or self.notif_service is None
            or self.player_view is None
            or self.mpd_view is None
        ):
            return
        has_audio_list = (
            self.audio_outputs_view.get_visible() and not self.audio_outputs_view.collapsed
        )
        has_notif_list = (
            bool(self.notif_service.history)
            and self.notif_view.get_visible()
            and not self.notif_view.collapsed
        )

        if not has_audio_list:
            self.audio_outputs_view.scroll.set_min_content_height(0)
            self.audio_outputs_view.scroll.set_max_content_height(0)
        if not has_notif_list:
            self.notif_view.scroll.set_min_content_height(0)
            self.notif_view.scroll.set_max_content_height(0)
        if not has_audio_list and not has_notif_list:
            return

        nat_pc = (
            self.play_controls_view.get_preferred_height()[1]
            if self.play_controls_view is not None and self.play_controls_view.get_visible()
            else 0
        )
        nat_aud_hdr = (
            self.audio_outputs_view.header_row.get_preferred_height()[1]
            if self.audio_outputs_view.get_visible()
            else 0
        )
        nat_nh = (
            self.notif_view.header_row.get_preferred_height()[1]
            if self.notif_view.get_visible()
            else 0
        )
        available = max(120, safe_available_h - (nat_pc + nat_aud_hdr + nat_nh + 12))

        aud_nat_h = 0
        if has_audio_list:
            aud_w = self.audio_outputs_view.list_box.get_allocated_width()
            aud_mw = (
                aud_w
                if aud_w >= 260
                else self.audio_outputs_view.scroll.get_max_content_width()
            )
            aud_nat_h = self.audio_outputs_view.list_box.get_preferred_height_for_width(aud_mw)[1]

        notif_nat_h = 0
        if has_notif_list:
            notif_w = self.notif_view.list_box.get_allocated_width()
            notif_mw = (
                notif_w if notif_w >= 260 else self.notif_view.scroll.get_max_content_width()
            )
            notif_nat_h = self.notif_view.list_box.get_preferred_height_for_width(notif_mw)[1]

        if has_audio_list and has_notif_list:
            aud_cap = max(80, min(180, available // 2 if notif_nat_h > 120 else available - 80))
            target_aud_h = max(1, min(aud_nat_h, aud_cap))
            notif_cap = max(100, min(300, available - target_aud_h))
            target_notif_h = max(1, min(notif_nat_h, notif_cap))
        elif has_audio_list:
            target_aud_h = max(1, min(aud_nat_h, min(260, available)))
            target_notif_h = 0
        else:
            target_aud_h = 0
            target_notif_h = max(1, min(notif_nat_h, min(300, available)))

        if has_audio_list:
            self.audio_outputs_view.scroll.set_min_content_height(0)
            self.audio_outputs_view.scroll.set_max_content_height(target_aud_h)
            self.audio_outputs_view.scroll.set_min_content_height(target_aud_h)
        if has_notif_list:
            self.notif_view.scroll.set_min_content_height(0)
            self.notif_view.scroll.set_max_content_height(target_notif_h)
            self.notif_view.scroll.set_min_content_height(target_notif_h)

    def on_tick_1s(self) -> None:
        if self.state is None or self.audio_outputs_service is None:
            return
        snap = self.state.snapshot()
        all_audio_streams = self.audio_outputs_service.get_all_streams()
        if snap.mode == IslandMode.MUSIC_POPUP and self.music_popup_view is not None:
            if self._music_popup_source == "mpd" and self.mpd_service is not None:
                st = self.mpd_service.refresh_position()
                self.music_popup_view.refresh(
                    st,
                    source_name="MPD",
                    audio_stream=self._audio_stream_for_mpd(st, all_audio_streams),
                )
            elif self.mpris_service is not None:
                st = self.mpris_service.refresh_position()
                self.music_popup_view.refresh(
                    st,
                    audio_stream=self._audio_stream_for_mpris(st, all_audio_streams),
                )
            return

        if self.compact_pill is not None:
            self.compact_pill.update_time()
        if snap.mode == IslandMode.EXPANDED:
            self.audio_outputs_service.refresh_active()
            all_audio_streams = self.audio_outputs_service.get_all_streams()
            active_audio_streams = self.audio_outputs_service.get_streams()
            if self.player_view is not None and self.player_view.get_visible() and self.mpris_service is not None:
                st = self.mpris_service.refresh_position()
                self.player_view.refresh(
                    st,
                    audio_stream=self._audio_stream_for_mpris(st, all_audio_streams),
                )
            if self.mpd_view is not None and self.mpd_view.get_visible() and self.mpd_service is not None:
                st = self.mpd_service.refresh_position()
                self.mpd_view.refresh(
                    st,
                    audio_stream=self._audio_stream_for_mpd(st, all_audio_streams),
                )
            if self.audio_outputs_view is not None:
                self.audio_outputs_view.refresh(active_audio_streams)
            if self.notif_view is not None and self.notif_service is not None and self.notif_service.history:
                self.notif_view.refresh(self.notif_service.history)

    # ------------------------------------------------------------------
    # Provider helpers & media/notification actions
    # ------------------------------------------------------------------
    def _audio_stream_for_mpris(
        self,
        state: MprisState,
        streams: tuple[AudioOutputStream, ...] | None = None,
    ) -> AudioOutputStream | None:
        if not state.has_player or self.audio_outputs_service is None:
            return None
        pool = self.audio_outputs_service.get_all_streams() if streams is None else streams
        return find_matching_audio_stream(
            pool,
            app_name=state.player_name,
            desktop_entry=state.desktop_entry,
            bus_name=state.bus_name,
            title=state.title,
        )

    def _audio_stream_for_mpd(
        self,
        state: MpdState,
        streams: tuple[AudioOutputStream, ...] | None = None,
    ) -> AudioOutputStream | None:
        if not state.active or self.audio_outputs_service is None:
            return None
        pool = self.audio_outputs_service.get_all_streams() if streams is None else streams
        return find_matching_audio_stream(
            pool,
            is_mpd=True,
            app_name="Music Player Daemon",
            title=state.title,
        )

    def _toggle_mpris_mute(self) -> None:
        if self.mpris_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpris(self.mpris_service.get_state())
        if stream is not None:
            self.audio_outputs_service.toggle_mute(stream.stream_id)

    def _set_mpris_volume(self, pct: float) -> None:
        if self.mpris_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpris(self.mpris_service.get_state())
        if stream is not None:
            self.audio_outputs_service.set_volume(stream.stream_id, pct)

    def _toggle_mpd_mute(self) -> None:
        if self.mpd_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpd(self.mpd_service.get_state())
        if stream is not None:
            self.audio_outputs_service.toggle_mute(stream.stream_id)

    def _set_mpd_volume(self, pct: float) -> None:
        if self.mpd_service is None or self.audio_outputs_service is None:
            return
        stream = self._audio_stream_for_mpd(self.mpd_service.get_state())
        if stream is not None:
            self.audio_outputs_service.set_volume(stream.stream_id, pct)

    def sync_expanded_sections(self) -> None:
        if (
            not self._services_ready
            or self.mpris_service is None
            or self.mpd_service is None
            or self.audio_outputs_service is None
            or self.notif_service is None
            or self.player_view is None
            or self.mpd_view is None
            or self.notif_view is None
            or self.audio_outputs_view is None
            or self.mpd_divider is None
            or self.section_divider is None
            or self.audio_divider is None
        ):
            return
        mpris_state = self.mpris_service.get_state()
        mpd_state = self.mpd_service.get_state()
        all_audio_streams = self.audio_outputs_service.get_all_streams()
        active_audio_streams = self.audio_outputs_service.get_streams()
        has_audio = bool(active_audio_streams)
        has_notifs = bool(self.notif_service.history)

        self.player_view.refresh(
            mpris_state,
            audio_stream=self._audio_stream_for_mpris(mpris_state, all_audio_streams),
        )
        self.mpd_view.refresh(
            mpd_state,
            audio_stream=self._audio_stream_for_mpd(mpd_state, all_audio_streams),
        )
        self.notif_view.refresh(self.notif_service.history)
        self.audio_outputs_view.refresh(active_audio_streams)

        show_mpd = mpd_state.active
        show_mpris = mpris_state.has_player or (not show_mpd and not has_audio and not has_notifs)

        if self.play_controls_view is not None:
            self.play_controls_view.sync_visibility(show_mpris=show_mpris, show_mpd=show_mpd)
        else:
            self.player_view.set_visible(show_mpris)
            self.mpd_view.set_visible(show_mpd)
            self.mpd_divider.set_visible(show_mpris and show_mpd)
        self.section_divider.set_visible(has_notifs and (show_mpris or show_mpd))
        self.audio_divider.set_visible(has_audio and (show_mpris or show_mpd or has_notifs))

        if self.state is not None and self.state.mode == IslandMode.EXPANDED and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def _on_expanded_section_collapsed_changed(self) -> None:
        self.sync_expanded_sections()
        if self.state is not None and self.state.mode == IslandMode.EXPANDED and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def _on_audio_outputs_changed(self, _streams: tuple[AudioOutputStream, ...]) -> None:
        self.sync_expanded_sections()

    def _focus_mpris_player_window(self) -> None:
        if self.mpris_service is None or self._ctx is None:
            return
        st = self.mpris_service.get_state()
        if not st.has_player:
            return
        self._ctx.niri.focus_player_window(
            app_name=st.player_name,
            desktop_entry=st.desktop_entry,
            bus_name=st.bus_name,
            pid=st.pid,
            title=st.title,
        )

    def _can_focus_audio_stream(self, stream: AudioOutputStream) -> bool:
        if self._ctx is None:
            return False
        return self._ctx.niri.can_focus_player_window(
            app_name=stream.name,
            desktop_entry=stream.application_id,
            title=stream.description,
        )

    def _focus_audio_stream_window(self, stream: AudioOutputStream) -> None:
        if self._ctx is None:
            return
        self._ctx.niri.focus_player_window(
            app_name=stream.name,
            desktop_entry=stream.application_id,
            title=stream.description,
        )

    def _on_new_notification(self, record: NotificationRecord) -> None:
        self.sync_expanded_sections()
        if self.notif_service is not None and self.state is not None and self.notif_service.should_popup():
            self.state.trigger_event("notification", {"record": record})

    def _refresh_notifications_view(self) -> None:
        self.sync_expanded_sections()

    def _dismiss_popup_notification(self, local_id: int) -> None:
        if self.notif_service is not None:
            self.notif_service.dismiss(local_id)
        if self.state is not None:
            self.state.dismiss_popup_notification(local_id)

    def _can_open_notification_app(self, record: NotificationRecord) -> bool:
        if self._ctx is None:
            return False
        return self._ctx.niri.can_activate_application(
            app_name=record.app_name,
            desktop_entry=record.desktop_entry,
            pid=record.sender_pid,
        )

    def _open_notification_app(self, record: NotificationRecord) -> None:
        if self._ctx is None:
            return
        self._ctx.niri.activate_application(
            app_name=record.app_name,
            desktop_entry=record.desktop_entry,
            pid=record.sender_pid,
        )

    def _on_notification_clicked_to_expand(self) -> None:
        if self.state is None or self._ctx is None:
            return
        self.state.expand_from_notification()
        if self.state.mode == IslandMode.EXPANDED:
            self._ctx.present_and_focus(False)

    def _on_music_clicked_to_expand(self) -> None:
        if self.state is None or self._ctx is None:
            return
        self.state.expand_from_music()
        if self.state.mode == IslandMode.EXPANDED:
            self._ctx.present_and_focus(False)

    def dismiss_from_action(self) -> None:
        if self.state is None or self.notif_service is None:
            return
        snap = self.state.snapshot()
        target_id: int | None = None
        if snap.mode == IslandMode.NOTIFICATION_POPUP and snap.popup_records:
            target_id = snap.popup_records[0].local_id
        elif snap.mode == IslandMode.BAR_ONLY and self.state._pre_bar_state is not None:
            pre = self.state._pre_bar_state
            if pre.mode == IslandMode.NOTIFICATION_POPUP and pre.popup_records:
                target_id = pre.popup_records[0].local_id
        if target_id is None and self.notif_service.history:
            target_id = self.notif_service.history[0].local_id
        if target_id is None:
            return
        self.notif_service.dismiss(target_id)
        self.state.dismiss_popup_notification(target_id)

    def restore_from_action(self) -> None:
        if self.notif_service is None or self.state is None:
            return
        rec = self.notif_service.restore_last()
        if rec is None:
            return
        self.sync_expanded_sections()
        if self.state.mode != IslandMode.EXPANDED and not self.notif_service.should_popup():
            self.state.trigger_event("notification", {"record": rec})

    def _cancel_intentional_music(self) -> None:
        self._intentional_music_source = None
        self._intentional_music_until_us = 0
        if self._intentional_music_fallback_id is not None:
            try:
                GLib.source_remove(self._intentional_music_fallback_id)
            except Exception:
                pass
            self._intentional_music_fallback_id = None

    def _consume_intentional_music(self, source: str) -> bool:
        if (
            self._intentional_music_source == source
            and GLib.get_monotonic_time() <= self._intentional_music_until_us
        ):
            self._cancel_intentional_music()
            return True
        return False

    def _on_intentional_music_fallback(self, source: str) -> bool:
        self._intentional_music_fallback_id = None
        if not self._consume_intentional_music(source):
            return False
        if source == "mpd" and self.mpd_service is not None:
            st = self.mpd_service.get_state()
            if st.active:
                self._show_music_popup(st, source="mpd")
        elif self.mpris_service is not None:
            st = self.mpris_service.get_state()
            if st.has_player:
                self._show_music_popup(st, source="mpris")
        return False

    def trigger_media_action(self, source: str, action: str) -> None:
        src = (source or "mpd").strip().lower()
        act = (action or "play-pause").strip().lower()
        if src not in ("mpd", "mpris"):
            return

        if act == "preview":
            self._cancel_intentional_music()
            if src == "mpd" and self.mpd_service is not None:
                st = self.mpd_service.get_state()
                if st.active:
                    self._show_music_popup(st, source="mpd")
            elif self.mpris_service is not None:
                st = self.mpris_service.get_state()
                if st.has_player:
                    self._show_music_popup(st, source="mpris")
            return

        self._cancel_intentional_music()
        self._intentional_music_source = src
        self._intentional_music_until_us = GLib.get_monotonic_time() + 1_500_000
        self._intentional_music_fallback_id = GLib.timeout_add(
            180, lambda s=src: self._on_intentional_music_fallback(s)
        )

        svc = self.mpd_service if src == "mpd" else self.mpris_service
        if svc is None:
            return
        if act in ("play-pause", "toggle"):
            svc.play_pause()
        elif act in ("previous", "prev"):
            svc.previous()
        elif act == "next":
            svc.next()

    def on_mpris_state_changed(self, mpris_state: MprisState) -> None:
        if self._services_ready and self.audio_outputs_service is not None:
            self.audio_outputs_service.refresh_active()
        self.sync_expanded_sections()
        if self._consume_intentional_music("mpris"):
            if mpris_state.has_player:
                self._show_music_popup(mpris_state, source="mpris")
            return
        if (
            self.state is not None
            and self.state.mode == IslandMode.MUSIC_POPUP
            and self._music_popup_source == "mpris"
            and self.music_popup_view is not None
        ):
            self.music_popup_view.refresh(
                mpris_state,
                audio_stream=self._audio_stream_for_mpris(mpris_state),
            )
            if self._ctx is not None:
                self._ctx.schedule_size_sync()

    _on_mpris_state_changed = on_mpris_state_changed

    def _show_music_popup(self, state: MprisState | MpdState, *, source: str) -> None:
        if self.music_popup_view is None or self.state is None:
            return
        self._music_popup_source = source
        if source == "mpd":
            self.music_popup_view.set_controls(
                on_previous=lambda: self.trigger_media_action("mpd", "previous"),
                on_play_pause=lambda: self.trigger_media_action("mpd", "play-pause"),
                on_next=lambda: self.trigger_media_action("mpd", "next"),
                on_seek=lambda frac: (
                    self.mpd_service.seek_to_fraction(frac) if self.mpd_service else None,
                    self.state.trigger_event(
                        "music",
                        {"source": "mpd", "state": self.mpd_service.get_state() if self.mpd_service else state},
                    ),
                ),
                on_toggle_mute=self._toggle_mpd_mute,
                on_set_volume=self._set_mpd_volume,
                on_art_click=None,
            )
            self.music_popup_view.refresh(
                state,
                source_name="MPD",
                audio_stream=self._audio_stream_for_mpd(state),
            )
        else:
            self.music_popup_view.set_controls(
                on_previous=lambda: self.trigger_media_action("mpris", "previous"),
                on_play_pause=lambda: self.trigger_media_action("mpris", "play-pause"),
                on_next=lambda: self.trigger_media_action("mpris", "next"),
                on_seek=lambda frac: (
                    self.mpris_service.seek_to_fraction(frac) if self.mpris_service else None,
                    self.state.trigger_event(
                        "music",
                        {"source": "mpris", "state": self.mpris_service.get_state() if self.mpris_service else state},
                    ),
                ),
                on_toggle_mute=self._toggle_mpris_mute,
                on_set_volume=self._set_mpris_volume,
                on_art_click=self._focus_mpris_player_window,
            )
            self.music_popup_view.refresh(
                state,
                audio_stream=self._audio_stream_for_mpris(state),
            )
        self.state.trigger_event("music", {"source": source, "state": state})

    def on_mpd_state_changed(self, mpd_state: MpdState) -> None:
        if self._services_ready and self.audio_outputs_service is not None:
            self.audio_outputs_service.refresh_active()
        self.sync_expanded_sections()
        if self._consume_intentional_music("mpd"):
            if mpd_state.active:
                self._show_music_popup(mpd_state, source="mpd")
            return
        if (
            self.state is not None
            and self.state.mode == IslandMode.MUSIC_POPUP
            and self._music_popup_source == "mpd"
            and self.music_popup_view is not None
        ):
            self.music_popup_view.refresh(
                mpd_state,
                source_name="MPD",
                audio_stream=self._audio_stream_for_mpd(mpd_state),
            )
            if self._ctx is not None:
                self._ctx.schedule_size_sync()

    _on_mpd_state_changed = on_mpd_state_changed

    def _on_battery_changed(self, info) -> None:
        if self.compact_pill is not None:
            self.compact_pill.update_battery(info)

    def _on_volume_changed(self, fb: FeedbackState) -> None:
        if self.state is not None:
            self.state.trigger_event(
                "volume",
                {"percentage": fb.percentage, "muted": fb.muted},
            )

    def _on_brightness_changed(self, fb: FeedbackState) -> None:
        if self.state is not None:
            self.state.trigger_event(
                "brightness",
                {"percentage": fb.percentage, "muted": False},
            )

    def shutdown(self) -> None:
        self._cancel_intentional_music()
        if self.audio_outputs_service is not None:
            self.audio_outputs_service.shutdown()
        if self.feedback is not None:
            self.feedback.shutdown()
        if self.battery_service is not None:
            self.battery_service.shutdown()
        if self.mpd_service is not None:
            self.mpd_service.shutdown()
        if self.mpris_service is not None:
            self.mpris_service.shutdown()
        if self.notif_service is not None:
            self.notif_service.shutdown()
