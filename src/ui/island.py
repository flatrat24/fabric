"""Top-center Dynamic Island window built on the shared IslandModuleWindow + CenterModule."""

from __future__ import annotations

from ..config import IslandConfig
from ..services.niri import NiriIntegration
from ..state import IslandMode, TabCoordinator, TimerScheduler
from .center_module import CenterModule
from .shell import GLibTimerScheduler, IslandModuleWindow


class DynamicIslandWindow(IslandModuleWindow):
    """Dynamic Island window hosting `CenterModule` inside `IslandModuleWindow`."""

    def __init__(
        self,
        config: IslandConfig,
        *,
        niri: NiriIntegration | None = None,
        scheduler: TimerScheduler | None = None,
        coordinator: TabCoordinator | None = None,
    ):
        self.center_module = CenterModule(config)
        super().__init__(
            module=self.center_module,
            config=config,
            tab_config=config.center,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )

    # Expose CenterModule views/services & actions for tests and main.py compatibility
    @property
    def compact_pill(self):
        return self.center_module.compact_pill

    @property
    def popup_view(self):
        return self.center_module.popup_view

    @property
    def music_popup_view(self):
        return self.center_module.music_popup_view

    @property
    def bar_view(self):
        return self.center_module.bar_view

    @property
    def player_view(self):
        return self.center_module.player_view

    @property
    def play_controls_view(self):
        return self.center_module.play_controls_view

    @property
    def mpd_divider(self):
        return self.center_module.mpd_divider

    @property
    def mpd_view(self):
        return self.center_module.mpd_view

    @property
    def audio_divider(self):
        return self.center_module.audio_divider

    @property
    def audio_outputs_view(self):
        return self.center_module.audio_outputs_view

    @property
    def section_divider(self):
        return self.center_module.section_divider

    @property
    def notif_view(self):
        return self.center_module.notif_view

    @property
    def notif_service(self):
        return self.center_module.notif_service

    @property
    def mpris_service(self):
        return self.center_module.mpris_service

    @property
    def mpd_service(self):
        return self.center_module.mpd_service

    @property
    def battery_service(self):
        return self.center_module.battery_service

    @property
    def feedback(self):
        return self.center_module.feedback

    @property
    def audio_outputs_service(self):
        return self.center_module.audio_outputs_service

    @property
    def expanded_width_clip(self):
        return self.expanded_clip

    @property
    def _music_popup_source(self):
        return self.center_module._music_popup_source

    def _sync_expanded_sections(self) -> None:
        self.center_module.sync_expanded_sections()

    def _on_mpris_state_changed(self, state) -> None:
        self.center_module.on_mpris_state_changed(state)

    def _on_mpd_state_changed(self, state) -> None:
        self.center_module.on_mpd_state_changed(state)

    def toggle_from_keybind(self) -> None:
        """Primary keybind (`Mod+XF86Open`): toggles bump <-> compact time pill."""
        self.sync_monitor()
        self.state.toggle()
        if self.state.mode == IslandMode.COMPACT:
            self._present_and_focus(False)

    def expand_from_keybind(self) -> None:
        """Secondary keybind (`Mod+Shift+XF86Open`): opens full expanded menu or shrinks back to bump."""
        self.sync_monitor()
        self.state.toggle_expand()
        if self.state.mode == IslandMode.EXPANDED:
            self._present_and_focus(True)

    def show_from_action(self) -> None:
        """Explicit `preview` CLI/D-Bus action: reveals compact time pill."""
        self.sync_monitor()
        self.state.show_compact(capture_focus=True)
        if self.state.mode == IslandMode.COMPACT:
            self._present_and_focus(False)

    def open_expanded_from_action(self) -> None:
        """Explicit `expand` CLI/D-Bus action: opens full expanded menu."""
        self.sync_monitor()
        self.state.open_expanded()
        if self.state.mode == IslandMode.EXPANDED:
            self._present_and_focus(True)

    def dismiss_from_action(self) -> None:
        self.center_module.dismiss_from_action()

    def restore_from_action(self) -> None:
        self.center_module.restore_from_action()

    def trigger_media_action(self, source: str, action: str) -> None:
        self.center_module.trigger_media_action(source, action)
