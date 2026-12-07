"""Center Dynamic Island widget module: clock/battery preview + unified transient popups."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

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
from .transient import BarOnlyView, MultiNotificationPopupView, MusicPopupView


class CenterModule(WidgetModule):
    """Center widget: clock/battery preview and unified host for notification, OSD, and music popups."""

    module_id = "center"
    has_preview = True
    expandable = False
    handles_hover_delays = False

    def __init__(
        self,
        config: IslandConfig,
        *,
        on_open_notifications: Callable[[], None] | None = None,
        on_open_audio_visual: Callable[[], None] | None = None,
        on_notifications_changed: Callable[[], None] | None = None,
        on_media_changed: Callable[[], None] | None = None,
        on_audio_outputs_changed: Callable[[], None] | None = None,
        on_brightness_changed: Callable[[int], None] | None = None,
        on_volume_changed: Callable[[int, bool], None] | None = None,
    ):
        self.config = config
        self._ctx: ModuleContext | None = None
        self.state: IslandStateMachine | None = None
        self._services_ready = False
        self._music_popup_source = "mpris"
        self._intentional_music_source: str | None = None
        self._intentional_music_until_us: int = 0
        self._intentional_music_fallback_id: int | None = None

        self._on_open_notifications = on_open_notifications
        self._on_open_audio_visual = on_open_audio_visual
        self._on_notifications_changed_cb = on_notifications_changed
        self._on_media_changed_cb = on_media_changed
        self._on_audio_outputs_changed_cb = on_audio_outputs_changed
        self._on_brightness_changed_cb = on_brightness_changed
        self._on_volume_changed_cb = on_volume_changed

        self.compact_pill: CompactPill | None = None
        self.popup_view: MultiNotificationPopupView | None = None
        self.music_popup_view: MusicPopupView | None = None
        self.bar_view: BarOnlyView | None = None

        self.notif_service: NotificationService | None = None
        self.mpris_service: MprisService | None = None
        self.mpd_service: MpdService | None = None
        self.battery_service: BatteryService | None = None
        self.feedback: FeedbackWatcher | None = None
        self.audio_outputs_service: AudioOutputsService | None = None

    def set_navigation_callbacks(
        self,
        *,
        on_open_notifications: Callable[[], None] | None = None,
        on_open_audio_visual: Callable[[], None] | None = None,
        on_notifications_changed: Callable[[], None] | None = None,
        on_media_changed: Callable[[], None] | None = None,
        on_audio_outputs_changed: Callable[[], None] | None = None,
        on_brightness_changed: Callable[[int], None] | None = None,
        on_volume_changed: Callable[[int, bool], None] | None = None,
    ) -> None:
        if on_open_notifications is not None:
            self._on_open_notifications = on_open_notifications
        if on_open_audio_visual is not None:
            self._on_open_audio_visual = on_open_audio_visual
        if on_notifications_changed is not None:
            self._on_notifications_changed_cb = on_notifications_changed
        if on_media_changed is not None:
            self._on_media_changed_cb = on_media_changed
        if on_audio_outputs_changed is not None:
            self._on_audio_outputs_changed_cb = on_audio_outputs_changed
        if on_brightness_changed is not None:
            self._on_brightness_changed_cb = on_brightness_changed
        if on_volume_changed is not None:
            self._on_volume_changed_cb = on_volume_changed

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
        self._ensure_services(ctx)
        assert self.battery_service is not None
        self.compact_pill.update_battery(self.battery_service.get_battery())
        return self.compact_pill

    def build_expanded(self, _ctx: ModuleContext) -> Gtk.Widget | None:
        return None

    def _ensure_services(self, ctx: ModuleContext) -> None:
        if self._services_ready:
            return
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

    def build_transients(self, ctx: ModuleContext) -> dict[str, Gtk.Widget]:
        self._ctx = ctx
        self._ensure_services(ctx)
        popup_w = ctx.config.notification_card_width()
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
        self.bar_view = BarOnlyView(on_click=self._on_bar_clicked_to_expand)
        return {
            "notification": self.popup_view,
            "music": self.music_popup_view,
            "bar_only": self.bar_view,
        }

    def _padding_for_mode(self, mode: IslandMode) -> tuple[float, float, float, float]:
        cfg = self.config
        tc = self._ctx.tab_config if self._ctx is not None else cfg.center
        edge = tc.edge
        if mode == IslandMode.BUMP:
            return (0.0, 0.0, 0.0, 0.0)
        if tc.is_floating(cfg):
            if mode == IslandMode.COMPACT:
                return (
                    float(cfg.compact_padding_y),
                    float(cfg.compact_padding_x),
                    float(cfg.compact_padding_y),
                    float(cfg.compact_padding_x),
                )
            pad = float(cfg.expanded_padding)
            return (pad, pad, pad, pad)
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
            return (
                float(cfg.compact_padding_y),
                float(cfg.compact_shell_padding_x),
                float(cfg.compact_padding_y),
                float(cfg.compact_shell_padding_x),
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
        above = snap.mode == IslandMode.BUMP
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
                top_click_above_child=False,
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
                top_click_above_child=False,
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
                top_click_above_child=False,
                keyboard_mode=kb_mode,
                enable_1s_tick=True,
            )

        # COMPACT (preview)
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
            top_click_above_child=False,
            keyboard_mode=kb_mode,
            enable_1s_tick=True,
            clear_focus=not snap.focused,
        )

    def on_top_clicked(self, event: Gdk.EventButton | None, _mode_value: str) -> bool:
        if self.state is None:
            return False
        if self.state.mode == IslandMode.BUMP:
            self.state.set_hovered(True)
            return True
        if self.state.mode == IslandMode.COMPACT:
            # Preview-only center widget does not expand inline.
            return True
        if self.state.mode == IslandMode.NOTIFICATION_POPUP:
            self._on_notification_clicked_to_expand()
            return True
        if self.state.mode == IslandMode.MUSIC_POPUP:
            self._on_music_clicked_to_expand()
            return True
        if self.state.mode == IslandMode.BAR_ONLY:
            self._on_bar_clicked_to_expand()
            return True
        return False

    def on_apply_constraints(self, safe_max_w: int, _safe_max_h: int) -> None:
        safe_content_w = self.config.expanded_content_width(safe_max_w)
        content_w = max(280, self.config.notification_content_width(safe_max_w))
        if self.popup_view is not None:
            self.popup_view.set_popup_width(min(self.config.notification_card_width(), content_w))
        if self.music_popup_view is not None:
            self.music_popup_view.set_popup_width(min(420, max(280, safe_content_w)))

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

    def close_popups(self) -> None:
        if self.state is not None:
            self.state.close_popups()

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

    def _on_audio_outputs_changed(self, _streams: tuple[AudioOutputStream, ...]) -> None:
        if self._on_audio_outputs_changed_cb is not None:
            self._on_audio_outputs_changed_cb()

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

    def _on_new_notification(self, record: NotificationRecord) -> None:
        if self._on_notifications_changed_cb is not None:
            self._on_notifications_changed_cb()
        if self.notif_service is not None and self.state is not None and self.notif_service.should_popup():
            self.state.trigger_event("notification", {"record": record})

    def _refresh_notifications_view(self) -> None:
        if self._on_notifications_changed_cb is not None:
            self._on_notifications_changed_cb()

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
        if self.state is not None:
            self.state.close_popups()
        if self._on_open_notifications is not None:
            self._on_open_notifications()

    def _on_music_clicked_to_expand(self) -> None:
        if self.state is not None:
            self.state.close_popups()
        if self._on_open_audio_visual is not None:
            self._on_open_audio_visual()

    def _on_bar_clicked_to_expand(self) -> None:
        if self.state is not None:
            self.state.close_popups()
        if self._on_open_audio_visual is not None:
            self._on_open_audio_visual()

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
        self._refresh_notifications_view()
        if not self.notif_service.should_popup():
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
        if self._on_media_changed_cb is not None:
            self._on_media_changed_cb()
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
        if self._on_media_changed_cb is not None:
            self._on_media_changed_cb()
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
        if self._on_volume_changed_cb is not None:
            self._on_volume_changed_cb(fb.percentage, fb.muted)
        if self.state is not None:
            self.state.trigger_event(
                "volume",
                {"percentage": fb.percentage, "muted": fb.muted},
            )

    def _on_brightness_changed(self, fb: FeedbackState) -> None:
        if self._on_brightness_changed_cb is not None:
            self._on_brightness_changed_cb(fb.percentage)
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
