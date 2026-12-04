"""Centralized visibility, bump/compact/expanded states, multi-notification popup, and bar-only morph."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from .config import IslandConfig


class IslandMode(str, Enum):
    """Explicit top-level visibility and interaction states."""

    BUMP = "bump"
    COMPACT = "compact"
    EXPANDED = "expanded"
    NOTIFICATION_POPUP = "notification_popup"
    MUSIC_POPUP = "music_popup"
    BAR_ONLY = "bar_only"


@dataclass(frozen=True)
class IslandSnapshot:
    """Immutable view model consumed by the GTK/Fabric renderer."""

    mode: IslandMode
    revealed_by_user: bool
    hovered: bool
    focused: bool
    popup_records: tuple[Any, ...]
    bar_kind: str | None
    bar_payload: dict[str, Any] | None
    coalesce_token: int


@dataclass(frozen=True)
class _SavedPreBarState:
    mode: IslandMode
    revealed_by_user: bool
    popup_records: tuple[Any, ...]


class TimerScheduler:
    """Protocol-like base for one-shot timers (GLib in runtime, fake in unit tests)."""

    def schedule(self, delay_seconds: float, callback: Callable[[], Any]) -> int:
        raise NotImplementedError

    def cancel(self, timer_id: int) -> None:
        raise NotImplementedError


class IslandStateMachine:
    """Deterministic state coordinator for bump, time pill, expanded menu, popups, and bar OSD."""

    def __init__(
        self,
        config: IslandConfig,
        scheduler: TimerScheduler,
        on_change: Callable[[IslandSnapshot], None] | None = None,
        on_restore_focus: Callable[[], None] | None = None,
        on_capture_focus: Callable[[], None] | None = None,
        on_expanded: Callable[[], None] | None = None,
    ):
        self.config = config
        self.scheduler = scheduler
        self._on_change = on_change
        self._on_restore_focus = on_restore_focus
        self._on_capture_focus = on_capture_focus
        self._on_expanded = on_expanded

        self.mode: IslandMode = IslandMode.BUMP
        self.revealed_by_user: bool = False
        self.hovered: bool = False
        self.focused: bool = False
        self.popup_records: list[Any] = []
        self.bar_kind: str | None = None
        self.bar_payload: dict[str, Any] | None = None

        self._timer_id: int | None = None
        self._timer_duration: float = 0.0
        self._coalesce_counter: int = 0
        self._focus_captured: bool = False
        self._pre_bar_state: _SavedPreBarState | None = None

    def snapshot(self) -> IslandSnapshot:
        """Return an immutable snapshot of the current island state."""
        return IslandSnapshot(
            mode=self.mode,
            revealed_by_user=self.revealed_by_user,
            hovered=self.hovered,
            focused=self.focused,
            popup_records=tuple(self.popup_records),
            bar_kind=self.bar_kind,
            bar_payload=dict(self.bar_payload) if self.bar_payload is not None else None,
            coalesce_token=self._coalesce_counter,
        )

    def _emit(self) -> None:
        if self._on_change is not None:
            self._on_change(self.snapshot())

    def _enter_expanded(self) -> None:
        """Transition into EXPANDED and notify coordinator without disturbing transient states."""
        self.mode = IslandMode.EXPANDED
        if self._on_expanded is not None:
            self._on_expanded()
        self._emit()

    def collapse_from_coordinator(self) -> None:
        """Collapse an expanded center island when another tab opens (without stealing focus)."""
        if self.mode != IslandMode.EXPANDED:
            return
        self._cancel_timer()
        self._focus_captured = False
        self._pre_bar_state = None
        self.mode = IslandMode.BUMP
        self.revealed_by_user = False
        self.hovered = False
        self.focused = False
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        self._emit()

    def _cancel_timer(self) -> None:
        if self._timer_id is not None:
            self.scheduler.cancel(self._timer_id)
            self._timer_id = None

    def _arm_timer(self, delay: float) -> None:
        self._cancel_timer()
        self._timer_duration = delay
        if self.hovered or self.focused:
            return
        if delay > 0:
            self._timer_id = self.scheduler.schedule(delay, self.on_timeout)

    def _resume_mode_timer(self) -> None:
        if self.mode == IslandMode.COMPACT:
            self._arm_timer(self.config.durations.compact_idle)
        elif self.mode == IslandMode.NOTIFICATION_POPUP:
            self._arm_timer(self.config.durations.notification)
        elif self.mode == IslandMode.MUSIC_POPUP:
            self._arm_timer(self.config.durations.music)
        elif self.mode == IslandMode.BAR_ONLY:
            self._arm_timer(self.config.durations.for_kind(self.bar_kind or "volume"))
        else:
            self._cancel_timer()

    def _capture_focus_once(self) -> None:
        if not self._focus_captured and self._on_capture_focus is not None:
            self._focus_captured = True
            self._on_capture_focus()

    def _shrink_to_bump(self) -> None:
        self._cancel_timer()
        should_restore = self._focus_captured
        self._focus_captured = False
        self._pre_bar_state = None
        self.mode = IslandMode.BUMP
        self.revealed_by_user = False
        self.hovered = False
        self.focused = False
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        self._emit()
        if should_restore and self._on_restore_focus is not None:
            self._on_restore_focus()

    # ------------------------------------------------------------------
    # Keybind & click transitions
    # ------------------------------------------------------------------
    def toggle(self) -> None:
        """Toggle between idle bump and compact time pill (or shrink expanded -> bump)."""
        if self.mode == IslandMode.BUMP or (
            self.mode in (IslandMode.NOTIFICATION_POPUP, IslandMode.MUSIC_POPUP, IslandMode.BAR_ONLY)
            and not self.revealed_by_user
        ):
            self._capture_focus_once()
            self._pre_bar_state = None
            self.revealed_by_user = True
            self.popup_records.clear()
            self.bar_kind = None
            self.bar_payload = None
            self.mode = IslandMode.COMPACT
            self._arm_timer(self.config.durations.compact_idle)
            self._emit()
            return

        self._shrink_to_bump()

    def toggle_expand(self) -> None:
        """Second keybind: expand into full menu, or collapse expanded -> bump."""
        if self.mode == IslandMode.EXPANDED:
            self._shrink_to_bump()
            return

        self._capture_focus_once()
        self._cancel_timer()
        self._pre_bar_state = None
        self.revealed_by_user = True
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        self._enter_expanded()

    def show_compact(self, capture_focus: bool = False) -> None:
        """Explicitly show the compact time pill."""
        if capture_focus:
            self._capture_focus_once()
        self._pre_bar_state = None
        self.focused = False
        self.revealed_by_user = True
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        self.mode = IslandMode.COMPACT
        self._arm_timer(self.config.durations.compact_idle)
        self._emit()

    def open_expanded(self) -> None:
        """Explicitly open the expanded center menu."""
        if self.mode == IslandMode.EXPANDED:
            return
        self._capture_focus_once()
        self._cancel_timer()
        self._pre_bar_state = None
        self.revealed_by_user = True
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        self._enter_expanded()

    def hide_to_bump(self) -> None:
        """Collapse the center island directly back to BUMP."""
        if self.mode != IslandMode.BUMP:
            self._shrink_to_bump()

    def click_time_pill(self) -> None:
        """Clicking compact time expands to full menu; clicking time in expanded returns to compact."""
        if self.mode == IslandMode.COMPACT:
            self._capture_focus_once()
            self._cancel_timer()
            self.revealed_by_user = True
            self._enter_expanded()
        elif self.mode == IslandMode.EXPANDED:
            self.focused = False
            self.mode = IslandMode.COMPACT
            self._arm_timer(self.config.durations.compact_idle)
            self._emit()

    def expand_from_notification(self) -> None:
        """Clicking a popup notification expands into the full menu."""
        self._capture_focus_once()
        self._cancel_timer()
        self._pre_bar_state = None
        self.revealed_by_user = True
        self.popup_records.clear()
        self._enter_expanded()

    def expand_from_music(self) -> None:
        """Clicking the non-expanded music popup expands into the full menu."""
        self.expand_from_notification()

    def dismiss_popup_notification(self, local_id: int) -> None:
        """Remove a notification from the active popup stack (including behind BAR_ONLY)."""
        if self.mode == IslandMode.BAR_ONLY and self._pre_bar_state is not None:
            if self._pre_bar_state.mode == IslandMode.NOTIFICATION_POPUP:
                filtered = tuple(
                    r for r in self._pre_bar_state.popup_records if getattr(r, "local_id", None) != local_id
                )
                fallback_mode = (
                    IslandMode.NOTIFICATION_POPUP
                    if filtered
                    else (IslandMode.COMPACT if self._pre_bar_state.revealed_by_user else IslandMode.BUMP)
                )
                self._pre_bar_state = _SavedPreBarState(
                    mode=fallback_mode,
                    revealed_by_user=self._pre_bar_state.revealed_by_user,
                    popup_records=filtered,
                )
            return

        if self.mode != IslandMode.NOTIFICATION_POPUP:
            return
        self.popup_records = [r for r in self.popup_records if getattr(r, "local_id", None) != local_id]
        if not self.popup_records:
            self._cancel_timer()
            if self.revealed_by_user:
                self.mode = IslandMode.COMPACT
                self._arm_timer(self.config.durations.compact_idle)
            else:
                self._shrink_to_bump()
                return
        self._emit()

    def close_popups(self) -> None:
        """Close any active popup (notification, volume, brightness, music) immediately."""
        if self.mode not in (
            IslandMode.BAR_ONLY,
            IslandMode.NOTIFICATION_POPUP,
            IslandMode.MUSIC_POPUP,
        ):
            return
        self._cancel_timer()
        self._pre_bar_state = None
        self.popup_records.clear()
        self.bar_kind = None
        self.bar_payload = None
        if self.hovered:
            self.mode = IslandMode.COMPACT
            self._emit()
        else:
            self._shrink_to_bump()

    # ------------------------------------------------------------------
    # Hover / focus / outside / escape
    # ------------------------------------------------------------------
    def set_hovered(self, hovered: bool) -> None:
        """Hovering bump expands to compact preview; hovering pauses idle/popup timers."""
        if self.hovered == hovered:
            return
        self.hovered = hovered

        if hovered:
            self._cancel_timer()
            if self.mode == IslandMode.BUMP:
                self.mode = IslandMode.COMPACT
        elif not self.focused:
            if self.mode == IslandMode.COMPACT:
                self._shrink_to_bump()
                return
            self._resume_mode_timer()
        self._emit()

    def set_focused(self, focused: bool) -> None:
        """Track keyboard focus inside the island; pauses idle/popup timers while focused."""
        if self.focused == focused:
            return
        self.focused = focused

        if focused:
            self._cancel_timer()
        elif not self.hovered:
            self._resume_mode_timer()
        self._emit()

    def click_outside(self) -> None:
        """Expanded island stays open on outside click (loses focus); preview/popups dismiss when unhovered."""
        if self.mode == IslandMode.EXPANDED:
            changed = self.hovered or self.focused
            self.hovered = False
            self.focused = False
            if changed:
                self._emit()
        elif self.mode == IslandMode.COMPACT and not self.hovered and not self.focused:
            self._shrink_to_bump()
        elif (
            self.mode in (IslandMode.BAR_ONLY, IslandMode.NOTIFICATION_POPUP, IslandMode.MUSIC_POPUP)
            and not self.hovered
            and not self.focused
        ):
            self.on_timeout()

    def press_escape(self) -> None:
        """Escape closes focused expanded -> compact/bump, compact -> bump, popup/bar -> prior/bump."""
        if self.mode == IslandMode.EXPANDED:
            if not self.focused:
                return
            self.focused = False
            if self.hovered:
                self.mode = IslandMode.COMPACT
                self._emit()
            else:
                self._shrink_to_bump()
            return
        if self.mode in (IslandMode.BAR_ONLY, IslandMode.NOTIFICATION_POPUP, IslandMode.MUSIC_POPUP):
            self.on_timeout()
            return
        if self.mode == IslandMode.COMPACT:
            self._shrink_to_bump()

    # ------------------------------------------------------------------
    # System events
    # ------------------------------------------------------------------
    def trigger_event(self, kind: str, payload: dict[str, Any]) -> None:
        """Handle notification, music, volume, and brightness events."""
        if kind == "notification":
            rec = payload.get("record")
            if self.mode == IslandMode.EXPANDED:
                # Already expanded: keep expanded panel open; history updates in place.
                return
            if self.mode == IslandMode.BAR_ONLY and self._pre_bar_state is not None:
                # Preserve arriving notification in saved popup/expanded state when bar finishes.
                if self._pre_bar_state.mode == IslandMode.EXPANDED:
                    return
                if rec is not None:
                    updated = (rec,) + self._pre_bar_state.popup_records
                    limit = self.config.max_popup_notifications
                    self._pre_bar_state = _SavedPreBarState(
                        mode=IslandMode.NOTIFICATION_POPUP,
                        revealed_by_user=self._pre_bar_state.revealed_by_user,
                        popup_records=updated[:limit],
                    )
                return
            if rec is not None:
                self.popup_records.insert(0, rec)
                del self.popup_records[self.config.max_popup_notifications :]
            self.mode = IslandMode.NOTIFICATION_POPUP
            self._arm_timer(self.config.durations.notification)
            self._emit()
            return

        if kind == "music":
            if self.mode == IslandMode.EXPANDED:
                # Never disturb an already-open expanded menu.
                return
            if self.mode == IslandMode.NOTIFICATION_POPUP:
                # Do not clobber unread notification popups with background track changes.
                return
            if self.mode == IslandMode.BAR_ONLY and self._pre_bar_state is not None:
                if self._pre_bar_state.mode in (IslandMode.EXPANDED, IslandMode.NOTIFICATION_POPUP):
                    return
                self._pre_bar_state = _SavedPreBarState(
                    mode=IslandMode.MUSIC_POPUP,
                    revealed_by_user=self._pre_bar_state.revealed_by_user,
                    popup_records=(),
                )
                return
            self.mode = IslandMode.MUSIC_POPUP
            self._arm_timer(self.config.durations.music)
            self._emit()
            return

        if kind in ("volume", "brightness"):
            if self.mode != IslandMode.BAR_ONLY:
                self._pre_bar_state = _SavedPreBarState(
                    mode=self.mode,
                    revealed_by_user=self.revealed_by_user,
                    popup_records=tuple(self.popup_records),
                )
                self._coalesce_counter += 1
            self.mode = IslandMode.BAR_ONLY
            self.bar_kind = kind
            self.bar_payload = dict(payload)
            self._arm_timer(self.config.durations.for_kind(kind))
            self._emit()

    def on_timeout(self) -> None:
        """Handle expiration of compact-idle, notification-popup, or bar-only timers."""
        self._timer_id = None
        if self.mode == IslandMode.BAR_ONLY:
            saved = self._pre_bar_state
            self._pre_bar_state = None
            self.bar_kind = None
            self.bar_payload = None
            if saved is None or saved.mode == IslandMode.BUMP:
                self._shrink_to_bump()
                return
            self.revealed_by_user = saved.revealed_by_user
            self.popup_records = list(saved.popup_records)
            self.mode = saved.mode
            self._resume_mode_timer()
            self._emit()
            return

        if self.hovered or self.focused:
            return

        if self.mode == IslandMode.COMPACT:
            self._shrink_to_bump()
            return

        if self.mode in (IslandMode.NOTIFICATION_POPUP, IslandMode.MUSIC_POPUP):
            self.popup_records.clear()
            if self.revealed_by_user:
                self.mode = IslandMode.COMPACT
                self._arm_timer(self.config.durations.compact_idle)
                self._emit()
            else:
                self._shrink_to_bump()

    def shutdown(self) -> None:
        """Cancel pending timers on unload."""
        self._cancel_timer()


class EdgeTabMode(str, Enum):
    """Three-state interaction model shared by edge-attached tabs."""

    BUMP = "bump"
    PREVIEW = "preview"
    EXPANDED = "expanded"


@dataclass(frozen=True)
class EdgeTabSnapshot:
    """Immutable view model for an edge tab's visibility and interaction state."""

    mode: EdgeTabMode
    hovered: bool
    focused: bool


class EdgeTabStateMachine:
    """Deterministic state machine for BUMP -> PREVIEW -> EXPANDED edge tabs."""

    def __init__(
        self,
        *,
        tab_id: str,
        scheduler: TimerScheduler,
        hover_delay_ms: int = 120,
        leave_delay_ms: int = 200,
        compact_idle_ms: int = 5000,
        has_preview: bool = True,
        expandable: bool = True,
        on_change: Callable[[EdgeTabSnapshot], None] | None = None,
        on_expanded: Callable[[str], None] | None = None,
        on_capture_focus: Callable[[], None] | None = None,
        on_restore_focus: Callable[[], None] | None = None,
    ):
        self.tab_id = tab_id
        self.scheduler = scheduler
        self.hover_delay_s = max(0.0, float(hover_delay_ms) / 1000.0)
        self.leave_delay_s = max(0.0, float(leave_delay_ms) / 1000.0)
        self.compact_idle_s = max(0.05, float(compact_idle_ms) / 1000.0)
        self.has_preview = bool(has_preview)
        self.expandable = bool(expandable)
        self._on_change = on_change
        self._on_expanded = on_expanded
        self._on_capture_focus = on_capture_focus
        self._on_restore_focus = on_restore_focus

        self.mode: EdgeTabMode = EdgeTabMode.BUMP
        self.hovered: bool = False
        self.focused: bool = False
        self._hover_timer_id: int | None = None
        self._leave_timer_id: int | None = None
        self._idle_timer_id: int | None = None
        self._focus_captured: bool = False

    def snapshot(self) -> EdgeTabSnapshot:
        return EdgeTabSnapshot(mode=self.mode, hovered=self.hovered, focused=self.focused)

    def _emit(self) -> None:
        if self._on_change is not None:
            self._on_change(self.snapshot())

    def _cancel_hover_timer(self) -> None:
        if self._hover_timer_id is not None:
            self.scheduler.cancel(self._hover_timer_id)
            self._hover_timer_id = None

    def _cancel_leave_timer(self) -> None:
        if self._leave_timer_id is not None:
            self.scheduler.cancel(self._leave_timer_id)
            self._leave_timer_id = None

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer_id is not None:
            self.scheduler.cancel(self._idle_timer_id)
            self._idle_timer_id = None

    def _cancel_timers(self) -> None:
        self._cancel_hover_timer()
        self._cancel_leave_timer()
        self._cancel_idle_timer()

    def _capture_focus_once(self) -> None:
        if not self._focus_captured and self._on_capture_focus is not None:
            self._focus_captured = True
            self._on_capture_focus()

    def _collapse_to_bump(self, *, restore_focus: bool) -> None:
        self._cancel_timers()
        should_restore = restore_focus and self._focus_captured
        self._focus_captured = False
        changed = self.mode != EdgeTabMode.BUMP or self.hovered or self.focused
        self.mode = EdgeTabMode.BUMP
        self.hovered = False
        self.focused = False
        if changed:
            self._emit()
        if should_restore and self._on_restore_focus is not None:
            self._on_restore_focus()

    def _enter_preview(self) -> None:
        self._hover_timer_id = None
        if not self.has_preview or not self.hovered or self.mode != EdgeTabMode.BUMP:
            return
        self.mode = EdgeTabMode.PREVIEW
        self._emit()

    def _commit_leave(self) -> None:
        self._leave_timer_id = None
        if self.hovered:
            return
        if self.mode == EdgeTabMode.PREVIEW and not self.focused:
            self._collapse_to_bump(restore_focus=False)

    def _commit_idle(self) -> None:
        self._idle_timer_id = None
        if self.hovered or self.focused:
            return
        if self.mode == EdgeTabMode.PREVIEW:
            self._collapse_to_bump(restore_focus=False)

    def set_hovered(self, hovered: bool) -> None:
        """Apply hover/leave hysteresis: short delay to preview, configurable delay to collapse."""
        if self.hovered == hovered:
            return
        self.hovered = hovered

        if hovered:
            self._cancel_leave_timer()
            self._cancel_idle_timer()
            if self.mode == EdgeTabMode.BUMP and self.has_preview:
                self._cancel_hover_timer()
                if self.hover_delay_s <= 0.0:
                    self.mode = EdgeTabMode.PREVIEW
                    self._emit()
                else:
                    self._hover_timer_id = self.scheduler.schedule(
                        self.hover_delay_s, self._enter_preview
                    )
                    self._emit()
                return
        else:
            self._cancel_hover_timer()
            if self.mode == EdgeTabMode.PREVIEW and not self.focused:
                self._cancel_leave_timer()
                self._cancel_idle_timer()
                if self.leave_delay_s <= 0.0:
                    self._collapse_to_bump(restore_focus=False)
                else:
                    self._leave_timer_id = self.scheduler.schedule(
                        self.leave_delay_s, self._commit_leave
                    )
                    self._emit()
                return

        self._emit()

    def set_focused(self, focused: bool) -> None:
        """Track focus state; EXPANDED stays open regardless of focus loss."""
        if self.focused == focused:
            return
        self.focused = focused
        if focused:
            self._cancel_idle_timer()
        elif not self.hovered and self.mode == EdgeTabMode.PREVIEW:
            self._cancel_leave_timer()
            if self.leave_delay_s <= 0.0:
                self._collapse_to_bump(restore_focus=False)
                return
            self._leave_timer_id = self.scheduler.schedule(self.leave_delay_s, self._commit_leave)
        self._emit()

    def show_preview(self, *, from_user_action: bool = False) -> None:
        """Reveal PREVIEW (or collapse to BUMP if preview is disabled).

        If opened from keybind/CLI while unhovered, keeps preview visible for `compact_idle_s`.
        If collapsed from EXPANDED while unhovered, schedules `leave_delay_s` return to BUMP.
        """
        self._cancel_timers()
        if not self.has_preview:
            if self.mode != EdgeTabMode.BUMP:
                self._collapse_to_bump(restore_focus=(self.mode == EdgeTabMode.EXPANDED))
            return
        was_expanded = self.mode == EdgeTabMode.EXPANDED
        if was_expanded:
            self.focused = False
            self._focus_captured = False
        changed = self.mode != EdgeTabMode.PREVIEW
        self.mode = EdgeTabMode.PREVIEW
        if not self.hovered and not self.focused:
            if from_user_action:
                self._idle_timer_id = self.scheduler.schedule(self.compact_idle_s, self._commit_idle)
            elif was_expanded:
                if self.leave_delay_s <= 0.0:
                    self._collapse_to_bump(restore_focus=False)
                    return
                self._leave_timer_id = self.scheduler.schedule(self.leave_delay_s, self._commit_leave)
        if changed or was_expanded:
            self._emit()

    def hide_to_bump(self) -> None:
        """Collapse PREVIEW or EXPANDED directly back to BUMP."""
        if self.mode == EdgeTabMode.BUMP:
            return
        self._collapse_to_bump(restore_focus=(self.mode == EdgeTabMode.EXPANDED))

    def open_expanded(self) -> None:
        """Open EXPANDED from bump, preview, or external trigger (or PREVIEW if non-expandable)."""
        if not self.expandable:
            self.show_preview(from_user_action=True)
            return
        self._cancel_timers()
        self._capture_focus_once()
        already_expanded = self.mode == EdgeTabMode.EXPANDED
        self.mode = EdgeTabMode.EXPANDED
        if self._on_expanded is not None:
            self._on_expanded(self.tab_id)
        if not already_expanded:
            self._emit()

    def click_bump_or_preview(self) -> None:
        """Clicking bump/preview opens EXPANDED when expandable, or reveals PREVIEW."""
        if not self.expandable:
            if self.mode == EdgeTabMode.BUMP:
                self.show_preview(from_user_action=False)
            return
        if self.mode in (EdgeTabMode.BUMP, EdgeTabMode.PREVIEW):
            self.open_expanded()

    def toggle(self) -> None:
        """Explicit toggle action: EXPANDED -> BUMP (or PREVIEW <-> BUMP when non-expandable)."""
        if not self.expandable:
            if self.mode == EdgeTabMode.BUMP:
                self.show_preview(from_user_action=True)
            else:
                self._collapse_to_bump(restore_focus=False)
            return
        if self.mode == EdgeTabMode.EXPANDED:
            self._collapse_to_bump(restore_focus=True)
        else:
            self.open_expanded()

    def press_escape(self) -> None:
        """Escape closes EXPANDED only while focused; closes PREVIEW back to BUMP."""
        if self.mode == EdgeTabMode.BUMP:
            return
        if self.mode == EdgeTabMode.EXPANDED:
            if not self.focused:
                return
            self._collapse_to_bump(restore_focus=True)
            return
        self._collapse_to_bump(restore_focus=False)

    def click_outside(self) -> None:
        """Outside click keeps EXPANDED open (clearing focus/hover); closes unhovered PREVIEW."""
        if self.mode == EdgeTabMode.BUMP:
            return
        if self.mode == EdgeTabMode.EXPANDED:
            changed = self.focused or self.hovered
            self.focused = False
            self.hovered = False
            if changed:
                self._emit()
            return
        if not self.hovered and not self.focused:
            self._collapse_to_bump(restore_focus=False)

    def dismiss_after_action(self) -> None:
        """Dismiss tab after performing a navigation action (focus moves to target)."""
        self._focus_captured = False
        self._collapse_to_bump(restore_focus=False)

    def collapse_from_coordinator(self) -> None:
        """Collapse tab when explicitly requested by coordinator."""
        if self.mode != EdgeTabMode.BUMP:
            self._collapse_to_bump(restore_focus=False)

    def shutdown(self) -> None:
        """Cancel pending timers on unload."""
        self._cancel_timers()


LAYER_PRIORITY_BUMP = 0
LAYER_PRIORITY_NORMAL_PREVIEW = 1
LAYER_PRIORITY_REGULAR_EXPANDED = 2
LAYER_PRIORITY_HOVERED_EXPANDED = 3
LAYER_PRIORITY_FOCUSED_EXPANDED = 4
LAYER_PRIORITY_HOVERED_PREVIEW = 5


class TabCoordinator:
    """Coordinates registered widgets, multiple expanded panels, and 5-tier priority z-order.

    Priority ranking (highest -> lowest):
    hovered preview > focused expanded > hovered expanded > regular expanded > normal preview.
    """

    def __init__(self):
        self._tabs: dict[str, IslandStateMachine | EdgeTabStateMachine] = {}
        self._layer_callbacks: dict[str, Callable[[bool], None]] = {}
        self._top_tab_id: str | None = None
        self._seq: int = 0
        self._recency: dict[str, int] = {}
        self._last_signatures: dict[str, tuple[str, bool, bool]] = {}
        self._last_top_layer_id: str | None = None

    @staticmethod
    def _state_signature(machine: IslandStateMachine | EdgeTabStateMachine) -> tuple[str, bool, bool]:
        return (machine.mode.value, bool(machine.hovered), bool(machine.focused))

    @staticmethod
    def machine_priority_tier(machine: IslandStateMachine | EdgeTabStateMachine) -> int:
        """Compute z-order priority tier for a tab's current state."""
        mode = machine.mode
        hovered = bool(machine.hovered)
        focused = bool(machine.focused)
        if mode == EdgeTabMode.BUMP or mode == IslandMode.BUMP:
            return LAYER_PRIORITY_BUMP
        if mode == EdgeTabMode.EXPANDED or mode == IslandMode.EXPANDED:
            if focused:
                return LAYER_PRIORITY_FOCUSED_EXPANDED
            if hovered:
                return LAYER_PRIORITY_HOVERED_EXPANDED
            return LAYER_PRIORITY_REGULAR_EXPANDED
        # Preview or center transient/compact modes
        if hovered:
            return LAYER_PRIORITY_HOVERED_PREVIEW
        return LAYER_PRIORITY_NORMAL_PREVIEW

    def tab_priority(self, tab_id: str) -> tuple[int, int]:
        """Return `(tier, recency)` comparison key for `tab_id`."""
        machine = self._tabs.get(tab_id)
        if machine is None:
            return (LAYER_PRIORITY_BUMP, -1)
        return (self.machine_priority_tier(machine), self._recency.get(tab_id, 0))

    def prioritized_tabs(self) -> list[str]:
        """Return all registered non-bump tab IDs sorted highest priority first."""
        active = [
            tid
            for tid, machine in self._tabs.items()
            if self.machine_priority_tier(machine) > LAYER_PRIORITY_BUMP
        ]
        active.sort(key=self.tab_priority, reverse=True)
        return active

    def _bump_recency(self, tab_id: str) -> None:
        self._seq += 1
        self._recency[tab_id] = self._seq

    def _refresh_layers(self) -> None:
        ranked = self.prioritized_tabs()
        winner = ranked[0] if ranked else None
        self._last_top_layer_id = winner
        for tid, cb in list(self._layer_callbacks.items()):
            try:
                cb(tid == winner)
            except Exception:
                pass

    def _on_machine_state_changed(self, tab_id: str) -> None:
        machine = self._tabs.get(tab_id)
        if machine is None:
            return
        sig = self._state_signature(machine)
        prev = self._last_signatures.get(tab_id)
        if sig != prev:
            self._last_signatures[tab_id] = sig
            self._bump_recency(tab_id)
        self._refresh_layers()

    def register(self, tab_id: str, machine: IslandStateMachine | EdgeTabStateMachine) -> None:
        self._tabs[tab_id] = machine
        self._last_signatures[tab_id] = self._state_signature(machine)
        self._recency.setdefault(tab_id, 0)
        if not getattr(machine, "_coord_emit_wrapped", False):
            orig_emit = machine._emit

            def _wrapped_emit(_orig=orig_emit, _tid=tab_id) -> None:
                _orig()
                self._on_machine_state_changed(_tid)

            machine._emit = _wrapped_emit  # type: ignore[method-assign]
            machine._coord_emit_wrapped = True  # type: ignore[attr-defined]
        self._refresh_layers()

    def register_layer_callback(self, tab_id: str, set_on_top: Callable[[bool], None]) -> None:
        """Register a callback `set_on_top(bool)` used to raise the highest-priority widget."""
        self._layer_callbacks[tab_id] = set_on_top
        self._refresh_layers()

    def notify_focused(self, active_tab_id: str) -> None:
        """Record focus recency for `active_tab_id` and re-evaluate 5-tier z-order layers."""
        self._top_tab_id = active_tab_id
        self._bump_recency(active_tab_id)
        self._refresh_layers()

    def notify_expanded(self, active_tab_id: str) -> None:
        """Keep only one expanded widget open at a time and promote its priority."""
        for tid, machine in list(self._tabs.items()):
            if tid == active_tab_id:
                continue
            if isinstance(machine, IslandStateMachine):
                if machine.mode == IslandMode.EXPANDED:
                    machine.collapse_from_coordinator()
            elif machine.mode == EdgeTabMode.EXPANDED:
                machine.collapse_from_coordinator()
        self.notify_focused(active_tab_id)

    def active_expanded_tabs(self) -> list[str]:
        active: list[str] = []
        for tid, machine in self._tabs.items():
            if isinstance(machine, IslandStateMachine):
                if machine.mode == IslandMode.EXPANDED:
                    active.append(tid)
            elif machine.mode == EdgeTabMode.EXPANDED:
                active.append(tid)
        return active

    def active_expanded_tab(self) -> str | None:
        active = self.active_expanded_tabs()
        if self._top_tab_id in active:
            return self._top_tab_id
        return active[0] if active else None

    def collapse_all(self) -> None:
        """Collapse all registered tabs back to BUMP."""
        for machine in self._tabs.values():
            machine.hide_to_bump()

    def status_snapshot(self) -> dict[str, dict[str, Any]]:
        """Return a JSON-serializable summary of every registered tab's state."""
        result: dict[str, dict[str, Any]] = {}
        for tid, machine in self._tabs.items():
            result[tid] = {
                "mode": machine.mode.value,
                "hovered": machine.hovered,
                "focused": machine.focused,
            }
        return result
