"""Edge Workspaces tab with click-to-focus workspaces and unified `UIWindowView` flyout."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Literal

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from fabric.widgets.box import Box
from fabric.widgets.eventbox import EventBox
from fabric.widgets.revealer import Revealer

from ..services.niri import NiriState, WorkspacesSnapshot, WorkspaceInfo
from .elements import UIButton, UIText, UIWindowView, clear_container
from .module_base import ModuleContext
from .shell import EdgeWidgetModule

if TYPE_CHECKING:
    from ..services.screencopy import WindowPreviewService


def _ws_state_classes(ws: WorkspaceInfo) -> list[str]:
    classes: list[str] = []
    if ws.is_focused:
        classes.append("focused")
    elif ws.is_active:
        classes.append("active")
    if ws.is_occupied:
        classes.append("occupied")
    else:
        classes.append("empty")
    if ws.is_urgent:
        classes.append("urgent")
    return classes


class WorkspacesTabView(Box):
    """Unified edge workspaces strip + flyout `UIWindowView` inside one shell."""

    def __init__(
        self,
        *,
        edge: str = "left",
        on_focus_workspace: Callable[[int], None],
        on_focus_window: Callable[[int], None],
        on_layout_changed: Callable[[], None] | None = None,
        is_animating: Callable[[], bool] | None = None,
        preview_service: WindowPreviewService | None = None,
        expanded_padding: int = 10,
        reduced_motion: bool = False,
        transition_ms: int = 200,
    ):
        self._edge = edge if edge in ("left", "right", "top", "bottom") else "left"
        is_vertical_strip = self._edge in ("left", "right")
        super().__init__(
            name="workspaces-tab-view",
            orientation="h" if is_vertical_strip else "v",
            spacing=0,
            h_align="start",
            v_align="start",
        )
        self._on_focus_workspace = on_focus_workspace
        self._on_layout_changed = on_layout_changed
        self._is_animating = is_animating
        self._expanded_padding = expanded_padding
        self._transition_ms = 0 if reduced_motion else transition_ms
        self._shell_widget: Gtk.Widget | None = None
        self._last_niri_state: NiriState | None = None
        self._ws_structure_sig: tuple | None = None
        self._ws_sig: tuple | None = None
        self._hovered_ws_id: int | None = None
        self._hovered_ws_ids: set[int] = set()
        self._flyout_clear_id: int | None = None
        self._flyout_hovered: bool = False
        self._ws_buttons: dict[int, UIButton] = {}

        self.ws_col = Box(
            name="workspaces-list-col",
            orientation="v" if is_vertical_strip else "h",
            spacing=5,
            h_align="start",
            v_align="start",
        )

        self.window_bar = UIWindowView(
            orientation="h" if is_vertical_strip else "v",
            edge="top" if is_vertical_strip else ("right" if self._edge == "right" else "left"),
            on_focus_window=on_focus_window,
            on_layout_changed=self._on_bar_layout_changed,
            is_animating=is_animating,
            preview_service=preview_service,
            reduced_motion=reduced_motion,
            transition_ms=transition_ms,
            empty_text=None,
        )
        self.flyout_box = Box(
            name="workspaces-flyout-bar",
            orientation="v",
            style_classes=["ws-flyout-bar"],
            h_align="start",
            v_align="start",
            children=[self.window_bar],
        )
        self.flyout_event_box = EventBox(
            events=["enter-notify", "leave-notify", "button-press"],
            child=self.flyout_box,
            h_align="start",
            v_align="start",
        )
        self.flyout_event_box.set_visible_window(False)
        self.flyout_event_box.set_above_child(False)
        self.flyout_event_box.connect("enter-notify-event", self._on_flyout_enter)
        self.flyout_event_box.connect("leave-notify-event", self._on_flyout_leave)

        rev_transition = "none" if reduced_motion else {
            "left": "slide-right",
            "right": "slide-left",
            "top": "slide-down",
            "bottom": "slide-up",
        }.get(self._edge, "slide-right")
        self.flyout_revealer = Revealer(
            transition_type=rev_transition,
            transition_duration=0 if reduced_motion else min(180, transition_ms),
            child_revealed=False,
            h_align="start",
            v_align="start",
            child=self.flyout_event_box,
        )
        self.flyout_revealer.set_no_show_all(True)
        self.flyout_revealer.hide()
        self.flyout_revealer.connect("notify::child-revealed", self._on_flyout_settled)

        if self._edge in ("right", "bottom"):
            self.add(self.flyout_revealer)
            self.add(self.ws_col)
        else:
            self.add(self.ws_col)
            self.add(self.flyout_revealer)

    def set_shell_widget(self, shell: Gtk.Widget) -> None:
        self._shell_widget = shell

    def get_arm_bounds(self) -> tuple[float, float, float] | None:
        """Return `(x_mid, y_arm_top, y_arm_bot)` in shell coordinates for unified Cairo drawing."""
        if self._shell_widget is None or not self.flyout_revealer.get_visible():
            return None
        fly_alloc = self.flyout_box.get_allocation()
        if fly_alloc.width <= 2 or fly_alloc.height <= 2:
            return None
        ws_alloc = self.ws_col.get_allocation()
        ws_coords = self.ws_col.translate_coordinates(self._shell_widget, 0, 0)
        fly_coords = self.flyout_box.translate_coordinates(self._shell_widget, 0, 0)
        if ws_coords is None or fly_coords is None:
            return None
        x_mid = float(ws_coords[0] + ws_alloc.width + self._expanded_padding)
        y_arm_top = float(fly_coords[1]) - 4.0
        y_arm_bot = float(fly_coords[1] + fly_alloc.height) + 4.0
        return (x_mid, y_arm_top, y_arm_bot)

    def _workspace_has_windows(self, ws_id: int) -> bool:
        if self._last_niri_state is None:
            return False
        snap = self._last_niri_state.columns_snapshot_for_workspace(ws_id)
        return bool(snap.columns or snap.floating_windows)

    def _on_bar_layout_changed(self) -> None:
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _on_flyout_settled(self, *_args) -> None:
        if not self.flyout_revealer.get_reveal_child() and not self.flyout_revealer.get_child_revealed():
            self.flyout_revealer.hide()
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _cancel_flyout_clear(self) -> None:
        if self._flyout_clear_id is not None:
            GLib.source_remove(self._flyout_clear_id)
            self._flyout_clear_id = None

    def has_active_hover(self) -> bool:
        return (
            self._hovered_ws_id is not None
            or self.flyout_revealer.get_visible()
            or self.window_bar._hovered_win_id is not None
            or self.window_bar.preview_revealer.get_visible()
        )

    def clear_hover(self) -> None:
        """Collapse the rightward workspace window bar and clear hover state."""
        self._cancel_flyout_clear()
        self._flyout_hovered = False
        self._hovered_ws_ids.clear()
        if self._hovered_ws_id is not None:
            prev_btn = self._ws_buttons.get(self._hovered_ws_id)
            if prev_btn is not None:
                prev_btn.get_style_context().remove_class("hovered")
            self._hovered_ws_id = None
        self.window_bar.clear_hover_preview()
        if self.flyout_revealer.get_visible() or self.flyout_revealer.get_reveal_child():
            self.flyout_revealer.set_reveal_child(False)
            if self._transition_ms <= 0:
                self.flyout_revealer.hide()
            if self._on_layout_changed is not None:
                self._on_layout_changed()

    def _align_flyout_to_button(self, btn: UIButton) -> bool:
        alloc = btn.get_allocation()
        if alloc.height <= 1:
            GLib.idle_add(self._align_flyout_to_button, btn)
            return False
        btn_h = max(22, alloc.height)
        y_offset = 0
        coords = btn.translate_coordinates(self.ws_col, 0, 0)
        if coords is not None:
            y_offset = max(0, int(coords[1]))
        self.flyout_box.set_margin_top(y_offset)
        self.window_bar.icons_row.set_size_request(-1, btn_h)
        if self._on_layout_changed is not None:
            self._on_layout_changed()
        return False

    def _show_workspace_flyout(self, ws_id: int) -> None:
        self._cancel_flyout_clear()
        if not self._workspace_has_windows(ws_id):
            self._hovered_ws_ids.discard(ws_id)
            if self._hovered_ws_id is not None:
                prev_btn = self._ws_buttons.get(self._hovered_ws_id)
                if prev_btn is not None:
                    prev_btn.get_style_context().remove_class("hovered")
                self._hovered_ws_id = None
            self.window_bar.clear_hover_preview()
            if self.flyout_revealer.get_visible() or self.flyout_revealer.get_reveal_child():
                self.flyout_revealer.set_reveal_child(False)
                if self._transition_ms <= 0:
                    self.flyout_revealer.hide()
                if self._on_layout_changed is not None:
                    self._on_layout_changed()
            return
        if self._hovered_ws_id != ws_id:
            if self._hovered_ws_id is not None and (prev := self._ws_buttons.get(self._hovered_ws_id)):
                prev.get_style_context().remove_class("hovered")
            self._hovered_ws_id = ws_id
            if cur := self._ws_buttons.get(ws_id):
                cur.get_style_context().add_class("hovered")
            self.window_bar.clear_hover_preview()

        if self._last_niri_state is not None:
            snap = self._last_niri_state.columns_snapshot_for_workspace(ws_id)
            self.window_bar.refresh(snap)

        if cur := self._ws_buttons.get(ws_id):
            self._align_flyout_to_button(cur)

        self.flyout_event_box.show_all()
        self.flyout_revealer.show()
        self.flyout_revealer.set_reveal_child(True)
        if self._on_layout_changed is not None:
            self._on_layout_changed()

    def _schedule_flyout_clear(self) -> None:
        self._cancel_flyout_clear()
        self._flyout_clear_id = GLib.timeout_add(140, self._commit_flyout_clear)

    def _commit_flyout_clear(self) -> bool:
        self._flyout_clear_id = None
        if (
            not self._flyout_hovered
            and not self._hovered_ws_ids
            and not self.window_bar._hovered_win_ids
        ):
            self.clear_hover()
        return False

    def _on_ws_enter(self, ws_id: int) -> bool:
        if self._is_animating is not None and self._is_animating():
            return False
        if not self._workspace_has_windows(ws_id):
            self.clear_hover()
            return False
        self._hovered_ws_ids.add(ws_id)
        self._show_workspace_flyout(ws_id)
        return False

    def _on_ws_leave(self, ws_id: int, event) -> bool:
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self._hovered_ws_ids.discard(ws_id)
        self._schedule_flyout_clear()
        return False

    def _on_flyout_enter(self, *_args) -> bool:
        if self._is_animating is not None and self._is_animating():
            return False
        self._cancel_flyout_clear()
        self._flyout_hovered = True
        return False

    def _on_flyout_leave(self, _widget, event) -> bool:
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self._flyout_hovered = False
        self._schedule_flyout_clear()
        return False

    @staticmethod
    def _sync_ws_button_classes(btn: UIButton, ws: WorkspaceInfo, *, is_hovered: bool) -> None:
        classes = _ws_state_classes(ws)
        if is_hovered:
            classes.append("hovered")
        btn.set_state_classes(
            classes,
            all_states=("focused", "active", "occupied", "empty", "urgent", "hovered"),
        )

    def _handle_ws_click(self, ws_id: int) -> None:
        if self._is_animating is not None and self._is_animating():
            return
        self._on_focus_workspace(ws_id)

    def refresh(self, nstate: NiriState, snap: WorkspacesSnapshot) -> bool:
        self._last_niri_state = nstate
        flyout_changed = False
        if self._hovered_ws_id is not None:
            col_snap = nstate.columns_snapshot_for_workspace(self._hovered_ws_id)
            flyout_changed = self.window_bar.refresh(col_snap)

        sig = (
            snap.output,
            tuple(
                (
                    ws.id,
                    ws.idx,
                    ws.label,
                    ws.is_focused,
                    ws.is_active,
                    ws.is_occupied,
                    ws.is_urgent,
                )
                for ws in snap.workspaces
            ),
        )
        if sig == self._ws_sig:
            return flyout_changed
        self._ws_sig = sig

        structure_sig = (snap.output, tuple((ws.id, ws.label) for ws in snap.workspaces))
        if structure_sig != self._ws_structure_sig:
            self._ws_structure_sig = structure_sig
            self._ws_buttons.clear()
            self._hovered_ws_ids.clear()
            clear_container(self.ws_col)

            if not snap.workspaces:
                self.ws_col.add(UIText("—", role="muted", xalign=0.5))
                self.ws_col.show_all()
                return True

            for ws in snap.workspaces:
                classes = ["ws-btn"] + _ws_state_classes(ws)
                if ws.id == self._hovered_ws_id:
                    classes.append("hovered")
                btn = UIButton(
                    label=ws.label,
                    variant="tile",
                    center_vertical=all(not ch.islower() for ch in ws.label),
                    style_classes=classes,
                    accessible_name=f"Switch to workspace {ws.label}",
                    on_clicked=lambda *_, wsid=ws.id: self._handle_ws_click(wsid),
                    on_hover_enter=lambda *_, wsid=ws.id: self._on_ws_enter(wsid),
                    on_hover_leave=lambda _w, ev, wsid=ws.id: self._on_ws_leave(wsid, ev),
                )
                self._ws_buttons[ws.id] = btn
                self.ws_col.add(btn)
            self.ws_col.show_all()
        else:
            for ws in snap.workspaces:
                if btn := self._ws_buttons.get(ws.id):
                    self._sync_ws_button_classes(btn, ws, is_hovered=(ws.id == self._hovered_ws_id))

        if self._hovered_ws_id is not None and (
            self._hovered_ws_id not in self._ws_buttons
            or not self._workspace_has_windows(self._hovered_ws_id)
        ):
            self.clear_hover()

        return True


class WorkspacesModule(EdgeWidgetModule):
    """Modular Workspaces widget populating the shared IslandModuleWindow."""

    module_id = "workspaces"
    expandable = False

    def __init__(self, *, preview_service: WindowPreviewService | None = None):
        self.view: WorkspacesTabView | None = None
        self._ctx: ModuleContext | None = None
        self._preview_service = preview_service

    def build_preview(self, ctx: ModuleContext) -> WorkspacesTabView:
        self._ctx = ctx

        def _focus_ws(workspace_id: int) -> None:
            ctx.niri.focus_workspace(workspace_id)
            if not ctx.is_hovered():
                ctx.dismiss_after_action()

        def _focus_ws_win(window_id: int) -> None:
            ctx.niri.focus_window(window_id)
            if not ctx.is_hovered():
                ctx.dismiss_after_action()

        self.view = WorkspacesTabView(
            edge=ctx.tab_config.edge,
            on_focus_workspace=_focus_ws,
            on_focus_window=_focus_ws_win,
            on_layout_changed=ctx.schedule_size_sync,
            is_animating=ctx.is_animating,
            preview_service=self._preview_service,
            expanded_padding=ctx.config.expanded_padding,
            reduced_motion=ctx.reduced_motion,
            transition_ms=ctx.transition_ms,
        )
        return self.view

    def get_arm_bounds(self) -> tuple[float, float, float] | None:
        if self.view is None or self._ctx is None:
            return None
        self.view.set_shell_widget(self._ctx.get_shell_widget())
        return self.view.get_arm_bounds()

    def is_hover_preview_active(self) -> bool:
        return self.view is not None and self.view.has_active_hover()

    def on_collapse_to_bump(self) -> None:
        if self.view is not None:
            self.view.clear_hover()

    def refresh(self, nstate: NiriState) -> bool:
        if self.view is None:
            return False
        return self.view.refresh(nstate, nstate.workspaces_snapshot(nstate.active_output()))
