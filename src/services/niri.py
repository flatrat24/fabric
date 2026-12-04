"""Niri compositor state provider (persistent EventStream) and IPC action helper."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib


def _parse_float_pair(raw: Any) -> tuple[float, float] | None:
    if (
        isinstance(raw, (list, tuple))
        and len(raw) >= 2
        and isinstance(raw[0], (int, float))
        and isinstance(raw[1], (int, float))
    ):
        return (float(raw[0]), float(raw[1]))
    return None


def _parse_int_pair(raw: Any) -> tuple[int, int] | None:
    if (
        isinstance(raw, (list, tuple))
        and len(raw) >= 2
        and isinstance(raw[0], (int, float))
        and isinstance(raw[1], (int, float))
    ):
        return (int(round(raw[0])), int(round(raw[1])))
    return None


@dataclass(frozen=True)
class OutputInfo:
    """Normalized niri output logical geometry."""

    name: str
    x: int
    y: int
    width: int
    height: int
    scale: float = 1.0

    @classmethod
    def from_raw(cls, name_hint: str, raw: dict[str, Any]) -> OutputInfo | None:
        name = str(raw.get("name") or name_hint or "").strip()
        logical = raw.get("logical") if isinstance(raw.get("logical"), dict) else None
        if not name or logical is None:
            return None
        w = logical.get("width")
        h = logical.get("height")
        if not isinstance(w, (int, float)) or not isinstance(h, (int, float)) or w <= 0 or h <= 0:
            return None
        lx = logical.get("x", 0)
        ly = logical.get("y", 0)
        sc = logical.get("scale", 1.0)
        return cls(
            name=name,
            x=int(round(lx)) if isinstance(lx, (int, float)) else 0,
            y=int(round(ly)) if isinstance(ly, (int, float)) else 0,
            width=int(round(w)),
            height=int(round(h)),
            scale=float(sc) if isinstance(sc, (int, float)) and sc > 0 else 1.0,
        )


@dataclass(frozen=True)
class WindowInfo:
    """Normalized niri window metadata."""

    id: int
    title: str
    app_id: str
    pid: int | None
    workspace_id: int | None
    is_focused: bool
    is_floating: bool
    is_urgent: bool
    col: int | None
    row: int | None
    focus_timestamp_ns: int = 0
    tile_size: tuple[float, float] | None = None
    window_size: tuple[int, int] | None = None
    tile_pos_in_workspace_view: tuple[float, float] | None = None
    window_offset_in_tile: tuple[float, float] | None = None

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> WindowInfo | None:
        win_id = raw.get("id")
        if not isinstance(win_id, int):
            return None
        layout = raw.get("layout") if isinstance(raw.get("layout"), dict) else {}
        pos = layout.get("pos_in_scrolling_layout")
        col: int | None = None
        row: int | None = None
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            if isinstance(pos[0], int):
                col = pos[0]
            if isinstance(pos[1], int):
                row = pos[1]

        ts_ns = 0
        ft = raw.get("focus_timestamp")
        if isinstance(ft, dict):
            secs = ft.get("secs")
            nanos = ft.get("nanos")
            if isinstance(secs, int) and isinstance(nanos, int):
                ts_ns = secs * 1_000_000_000 + nanos

        ws_id = raw.get("workspace_id")
        pid = raw.get("pid")
        return cls(
            id=win_id,
            title=str(raw.get("title") or ""),
            app_id=str(raw.get("app_id") or ""),
            pid=pid if isinstance(pid, int) else None,
            workspace_id=ws_id if isinstance(ws_id, int) else None,
            is_focused=bool(raw.get("is_focused", False)),
            is_floating=bool(raw.get("is_floating", False)),
            is_urgent=bool(raw.get("is_urgent", False)),
            col=col,
            row=row,
            focus_timestamp_ns=ts_ns,
            tile_size=_parse_float_pair(layout.get("tile_size")),
            window_size=_parse_int_pair(layout.get("window_size")),
            tile_pos_in_workspace_view=_parse_float_pair(layout.get("tile_pos_in_workspace_view")),
            window_offset_in_tile=_parse_float_pair(layout.get("window_offset_in_tile")),
        )


@dataclass(frozen=True)
class WorkspaceInfo:
    """Normalized niri workspace with derived occupancy and window list."""

    id: int
    idx: int
    name: str | None
    output: str | None
    is_focused: bool
    is_active: bool
    is_urgent: bool
    active_window_id: int | None
    windows: tuple[WindowInfo, ...] = ()

    @property
    def label(self) -> str:
        if self.name is not None and self.name.strip():
            return self.name.strip()
        return str(self.idx)

    @property
    def is_occupied(self) -> bool:
        return bool(self.windows) or self.active_window_id is not None

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> WorkspaceInfo | None:
        ws_id = raw.get("id")
        idx = raw.get("idx")
        if not isinstance(ws_id, int) or not isinstance(idx, int):
            return None
        name_raw = raw.get("name")
        name = str(name_raw) if isinstance(name_raw, str) and name_raw.strip() else None
        out_raw = raw.get("output")
        output = str(out_raw) if isinstance(out_raw, str) and out_raw else None
        active_win = raw.get("active_window_id")
        return cls(
            id=ws_id,
            idx=idx,
            name=name,
            output=output,
            is_focused=bool(raw.get("is_focused", False)),
            is_active=bool(raw.get("is_active", False)),
            is_urgent=bool(raw.get("is_urgent", False)),
            active_window_id=active_win if isinstance(active_win, int) else None,
        )


@dataclass(frozen=True)
class ColumnGroup:
    """Single scrolling column on a workspace, containing 1+ tiled windows."""

    index: int
    windows: tuple[WindowInfo, ...]
    is_focused: bool
    has_urgent: bool
    primary_window_id: int

    @property
    def is_multi(self) -> bool:
        return len(self.windows) > 1


@dataclass(frozen=True)
class ColumnsSnapshot:
    """Derived tiled columns and floating windows for the active workspace."""

    workspace_id: int | None
    output: str | None
    columns: tuple[ColumnGroup, ...]
    floating_windows: tuple[WindowInfo, ...]


@dataclass(frozen=True)
class WorkspacesSnapshot:
    """Derived ordered workspaces for the active output."""

    output: str | None
    workspaces: tuple[WorkspaceInfo, ...]


@dataclass(frozen=True)
class NiriState:
    """Immutable compositor state maintained from niri snapshots and events."""

    workspaces: dict[int, WorkspaceInfo] = field(default_factory=dict)
    windows: dict[int, WindowInfo] = field(default_factory=dict)
    focused_output: str | None = None
    outputs: dict[str, OutputInfo] = field(default_factory=dict)

    def active_output(self) -> str | None:
        """Return currently focused output name based on workspace, focused window, or fallback."""
        for ws in self.workspaces.values():
            if ws.is_focused and ws.output:
                return ws.output
        for win in self.windows.values():
            if win.is_focused and win.workspace_id is not None:
                ws = self.workspaces.get(win.workspace_id)
                if ws is not None and ws.output:
                    return ws.output
        for ws in self.workspaces.values():
            if ws.is_active and ws.output:
                return ws.output
        return self.focused_output

    def active_workspace(self, output: str | None = None) -> WorkspaceInfo | None:
        """Return the focused workspace, or active workspace on the given output."""
        target_output = output or self.active_output()
        for ws in self.workspaces.values():
            if ws.is_focused and (target_output is None or ws.output == target_output):
                return ws
        for ws in self.workspaces.values():
            if ws.is_active and (target_output is None or ws.output == target_output):
                return ws
        for ws in self.workspaces.values():
            if ws.is_focused:
                return ws
        return None

    def _ordered_windows_for_workspace(self, workspace_id: int) -> tuple[WindowInfo, ...]:
        ws_wins = [w for w in self.windows.values() if w.workspace_id == workspace_id]
        tiled = [w for w in ws_wins if not w.is_floating]
        floating = [w for w in ws_wins if w.is_floating]
        tiled.sort(
            key=lambda w: (
                w.col if w.col is not None else 1_000_000,
                w.row if w.row is not None else 1_000_000,
                w.id,
            )
        )
        floating.sort(key=lambda w: (-w.focus_timestamp_ns, w.id))
        return tuple(tiled + floating)

    def columns_snapshot(self, output: str | None = None) -> ColumnsSnapshot:
        """Group active workspace windows into scrolling columns plus floating windows."""
        target_output = output or self.active_output()
        ws = self.active_workspace(target_output)
        return self.columns_snapshot_for_workspace(ws.id if ws is not None else None, output=target_output)

    def columns_snapshot_for_workspace(
        self, workspace_id: int | None, *, output: str | None = None
    ) -> ColumnsSnapshot:
        """Group a specific workspace's windows into scrolling columns plus floating windows."""
        target_output = output or self.active_output()
        ws = self.workspaces.get(workspace_id) if workspace_id is not None else None
        if ws is None:
            return ColumnsSnapshot(
                workspace_id=None,
                output=target_output,
                columns=(),
                floating_windows=(),
            )

        ws_wins = [w for w in self.windows.values() if w.workspace_id == ws.id]
        tiled = [w for w in ws_wins if not w.is_floating]
        floating = sorted(
            (w for w in ws_wins if w.is_floating),
            key=lambda w: (-w.focus_timestamp_ns, w.id),
        )

        grouped: dict[int, list[WindowInfo]] = {}
        unpositioned: list[WindowInfo] = []
        for win in tiled:
            if win.col is not None:
                grouped.setdefault(win.col, []).append(win)
            else:
                unpositioned.append(win)

        next_col = (max(grouped) + 1) if grouped else 1
        for win in sorted(unpositioned, key=lambda w: w.id):
            grouped.setdefault(next_col, []).append(win)
            next_col += 1

        columns: list[ColumnGroup] = []
        for col_idx in sorted(grouped):
            col_wins = sorted(
                grouped[col_idx],
                key=lambda w: (w.row if w.row is not None else 1_000_000, w.id),
            )
            focused_win = next((w for w in col_wins if w.is_focused), None)
            if focused_win is None and ws.active_window_id is not None:
                focused_win = next((w for w in col_wins if w.id == ws.active_window_id), None)
            if focused_win is None:
                focused_win = max(col_wins, key=lambda w: (w.focus_timestamp_ns, -w.id))
            columns.append(
                ColumnGroup(
                    index=col_idx,
                    windows=tuple(col_wins),
                    is_focused=any(w.is_focused for w in col_wins),
                    has_urgent=any(w.is_urgent for w in col_wins),
                    primary_window_id=focused_win.id,
                )
            )

        return ColumnsSnapshot(
            workspace_id=ws.id,
            output=ws.output or target_output,
            columns=tuple(columns),
            floating_windows=tuple(floating),
        )

    def workspaces_snapshot(self, output: str | None = None) -> WorkspacesSnapshot:
        """Return workspaces for the active output ordered by `idx` with attached windows."""
        target_output = output or self.active_output()
        candidates = [
            ws
            for ws in self.workspaces.values()
            if target_output is None or ws.output is None or ws.output == target_output
        ]
        candidates.sort(key=lambda ws: (ws.idx, ws.id))
        enriched = tuple(
            replace(ws, windows=self._ordered_windows_for_workspace(ws.id)) for ws in candidates
        )
        return WorkspacesSnapshot(output=target_output, workspaces=enriched)

    def _window_dimensions(self, win: WindowInfo) -> tuple[float, float] | None:
        if win.window_size is not None and win.window_size[0] > 0 and win.window_size[1] > 0:
            return float(win.window_size[0]), float(win.window_size[1])
        if win.tile_size is not None and win.tile_size[0] > 0 and win.tile_size[1] > 0:
            return win.tile_size
        return None

    def _active_output_geometry(self, output_name: str | None) -> tuple[str, int, int] | None:
        if output_name and (oi := self.outputs.get(output_name)) is not None:
            return (oi.name, oi.width, oi.height)
        for oi in self.outputs.values():
            if output_name is None or oi.name == output_name:
                return (oi.name, oi.width, oi.height)
        return None

    def visible_window_regions(self) -> dict[int, tuple[str, int, int, int, int]]:
        """Compute output-local logical `(output, x, y, w, h)` for all windows currently visible on outputs."""
        regions: dict[int, tuple[str, int, int, int, int]] = {}
        active_workspaces = [ws for ws in self.workspaces.values() if ws.is_active]
        for ws in active_workspaces:
            out_geom = self._active_output_geometry(ws.output or self.active_output())
            if out_geom is None:
                continue
            out_name, out_w, out_h = out_geom
            ws_wins = [w for w in self.windows.values() if w.workspace_id == ws.id]
            if not ws_wins:
                continue

            # 1. Floating (or explicit tile_pos_in_workspace_view) windows have exact viewport coords.
            for win in ws_wins:
                if win.tile_pos_in_workspace_view is None:
                    continue
                dims = self._window_dimensions(win)
                if dims is None:
                    continue
                tx, ty = win.tile_pos_in_workspace_view
                ox, oy = win.window_offset_in_tile or (0.0, 0.0)
                wx, wy = tx + ox, ty + oy
                ww, wh = dims
                clipped = self._clip_visible_rect(wx, wy, ww, wh, out_w, out_h, min_ratio=0.35)
                if clipped is not None:
                    regions[win.id] = (out_name, *clipped)

            # 2. Tiled scrolling columns on this active workspace.
            col_snap = self.columns_snapshot_for_workspace(ws.id, output=out_name)
            cols = col_snap.columns
            if not cols:
                continue

            # Identify active/focused column so scroll viewport is anchored accurately.
            active_idx: int | None = None
            for idx, col in enumerate(cols):
                if col.is_focused or (ws.active_window_id is not None and any(w.id == ws.active_window_id for w in col.windows)):
                    active_idx = idx
                    break
            if active_idx is None:
                best_ts = -1
                for idx, col in enumerate(cols):
                    ts = max((w.focus_timestamp_ns for w in col.windows), default=0)
                    if ts > best_ts:
                        best_ts = ts
                        active_idx = idx
            if active_idx is None:
                continue

            col_widths: list[float] = []
            col_gaps: list[float] = []
            for col in cols:
                cw = max(((w.tile_size[0] if w.tile_size else (float(w.window_size[0]) if w.window_size else float(out_w))) for w in col.windows), default=float(out_w))
                col_widths.append(max(40.0, cw))
                row_sum = sum((w.tile_size[1] if w.tile_size else (float(w.window_size[1]) if w.window_size else float(out_h))) for w in col.windows)
                g = max(0.0, min(24.0, (out_h - row_sum) / max(2, len(col.windows) + 1)))
                col_gaps.append(g)

            gap = col_gaps[active_idx] if col_gaps else 10.0
            total_strip_w = sum(col_widths) + gap * max(0, len(cols) - 1)

            col_lefts: list[float] = []
            if total_strip_w + 2.0 * gap <= out_w + 1.0:
                cur_x = max(0.0, (out_w - total_strip_w) * 0.5)
                for cw in col_widths:
                    col_lefts.append(cur_x)
                    cur_x += cw + gap
            else:
                ac_w = col_widths[active_idx]
                if active_idx == 0:
                    ac_x = min(gap, max(0.0, (out_w - ac_w) * 0.5))
                elif active_idx == len(cols) - 1:
                    ac_x = max(0.0, out_w - gap - ac_w)
                else:
                    left_ts = max((w.focus_timestamp_ns for w in cols[active_idx - 1].windows), default=0)
                    right_ts = max((w.focus_timestamp_ns for w in cols[active_idx + 1].windows), default=0)
                    if left_ts > right_ts:
                        ac_x = max(0.0, out_w - gap - ac_w)
                    elif right_ts > left_ts:
                        ac_x = min(gap, max(0.0, (out_w - ac_w) * 0.5))
                    else:
                        ac_x = max(0.0, (out_w - ac_w) * 0.5)

                col_lefts = [0.0] * len(cols)
                col_lefts[active_idx] = ac_x
                cur_x = ac_x
                for i in range(active_idx - 1, -1, -1):
                    cur_x -= gap + col_widths[i]
                    col_lefts[i] = cur_x
                cur_x = ac_x + ac_w + gap
                for i in range(active_idx + 1, len(cols)):
                    col_lefts[i] = cur_x
                    cur_x += col_widths[i] + gap

            for idx, col in enumerate(cols):
                cx = col_lefts[idx]
                row_heights = [
                    (w.tile_size[1] if w.tile_size else (float(w.window_size[1]) if w.window_size else float(out_h)))
                    for w in col.windows
                ]
                rgap = max(0.0, min(24.0, (out_h - sum(row_heights)) / max(2, len(col.windows) + 1)))
                cy = max(0.0, (out_h - (sum(row_heights) + rgap * max(0, len(col.windows) - 1))) * 0.5)
                for r_idx, win in enumerate(col.windows):
                    th = row_heights[r_idx]
                    if win.id not in regions:
                        dims = self._window_dimensions(win)
                        if dims is not None:
                            ox, oy = win.window_offset_in_tile or (0.0, 0.0)
                            ww, wh = dims
                            # Only capture tiled windows mostly inside output viewport so offscreen columns keep cache.
                            clipped = self._clip_visible_rect(cx + ox, cy + oy, ww, wh, out_w, out_h, min_ratio=0.5)
                            if clipped is not None:
                                regions[win.id] = (out_name, *clipped)
                    cy += th + rgap
        return regions

    @staticmethod
    def _clip_visible_rect(
        x: float,
        y: float,
        w: float,
        h: float,
        out_w: int,
        out_h: int,
        *,
        min_ratio: float = 0.5,
    ) -> tuple[int, int, int, int] | None:
        if w <= 0 or h <= 0 or out_w <= 0 or out_h <= 0:
            return None
        x1 = max(0, int(round(x)))
        y1 = max(0, int(round(y)))
        x2 = min(out_w, int(round(x + w)))
        y2 = min(out_h, int(round(y + h)))
        cw = x2 - x1
        ch = y2 - y1
        if cw < 48 or ch < 48:
            return None
        if (cw * ch) < (w * h * min_ratio):
            return None
        return (x1, y1, cw, ch)

    def resolve_visible_window_region(self, window_id: int) -> tuple[str, int, int, int, int] | None:
        """Return `(output_name, x, y, w, h)` if `window_id` is actively visible on display."""
        return self.visible_window_regions().get(window_id)


def apply_niri_event(state: NiriState, event: Any) -> tuple[NiriState, bool]:
    """Apply a single parsed niri Event JSON object, returning `(new_state, changed)`."""
    if not isinstance(event, dict):
        return state, False

    if "WorkspacesChanged" in event and isinstance(event["WorkspacesChanged"], dict):
        raw_list = event["WorkspacesChanged"].get("workspaces")
        if not isinstance(raw_list, list):
            return state, False
        new_ws: dict[int, WorkspaceInfo] = {}
        for item in raw_list:
            if isinstance(item, dict) and (ws := WorkspaceInfo.from_raw(item)) is not None:
                new_ws[ws.id] = ws
        return replace(state, workspaces=new_ws), True

    if "WorkspaceUrgencyChanged" in event and isinstance(event["WorkspaceUrgencyChanged"], dict):
        payload = event["WorkspaceUrgencyChanged"]
        ws_id = payload.get("id")
        if isinstance(ws_id, int) and ws_id in state.workspaces:
            new_ws = dict(state.workspaces)
            new_ws[ws_id] = replace(new_ws[ws_id], is_urgent=bool(payload.get("urgent", False)))
            return replace(state, workspaces=new_ws), True
        return state, False

    if "WorkspaceActivated" in event and isinstance(event["WorkspaceActivated"], dict):
        payload = event["WorkspaceActivated"]
        ws_id = payload.get("id")
        focused = bool(payload.get("focused", False))
        if not isinstance(ws_id, int) or ws_id not in state.workspaces:
            return state, False
        target_output = state.workspaces[ws_id].output
        new_ws: dict[int, WorkspaceInfo] = {}
        for wid, ws in state.workspaces.items():
            is_target = wid == ws_id
            same_output = target_output is not None and ws.output == target_output
            new_active = True if is_target else (False if same_output else ws.is_active)
            new_focused = (True if is_target else False) if focused else ws.is_focused
            new_ws[wid] = replace(ws, is_active=new_active, is_focused=new_focused)
        return replace(state, workspaces=new_ws), True

    if "WorkspaceActiveWindowChanged" in event and isinstance(
        event["WorkspaceActiveWindowChanged"], dict
    ):
        payload = event["WorkspaceActiveWindowChanged"]
        ws_id = payload.get("workspace_id")
        active_win = payload.get("active_window_id")
        if isinstance(ws_id, int) and ws_id in state.workspaces:
            new_ws = dict(state.workspaces)
            new_ws[ws_id] = replace(
                new_ws[ws_id],
                active_window_id=active_win if isinstance(active_win, int) else None,
            )
            return replace(state, workspaces=new_ws), True
        return state, False

    if "WindowsChanged" in event and isinstance(event["WindowsChanged"], dict):
        raw_list = event["WindowsChanged"].get("windows")
        if not isinstance(raw_list, list):
            return state, False
        new_wins: dict[int, WindowInfo] = {}
        for item in raw_list:
            if isinstance(item, dict) and (win := WindowInfo.from_raw(item)) is not None:
                new_wins[win.id] = win
        return replace(state, windows=new_wins), True

    if "WindowOpenedOrChanged" in event and isinstance(event["WindowOpenedOrChanged"], dict):
        raw_win = event["WindowOpenedOrChanged"].get("window")
        if not isinstance(raw_win, dict):
            return state, False
        win = WindowInfo.from_raw(raw_win)
        if win is None:
            return state, False
        new_wins = dict(state.windows)
        if win.is_focused:
            for wid, existing in list(new_wins.items()):
                if wid != win.id and existing.is_focused:
                    new_wins[wid] = replace(existing, is_focused=False)
        new_wins[win.id] = win
        return replace(state, windows=new_wins), True

    if "WindowClosed" in event and isinstance(event["WindowClosed"], dict):
        win_id = event["WindowClosed"].get("id")
        if isinstance(win_id, int) and win_id in state.windows:
            new_wins = dict(state.windows)
            del new_wins[win_id]
            new_ws = dict(state.workspaces)
            for wid, ws in list(new_ws.items()):
                if ws.active_window_id == win_id:
                    new_ws[wid] = replace(ws, active_window_id=None)
            return replace(state, windows=new_wins, workspaces=new_ws), True
        return state, False

    if "WindowFocusChanged" in event and isinstance(event["WindowFocusChanged"], dict):
        win_id = event["WindowFocusChanged"].get("id")
        target_id = win_id if isinstance(win_id, int) else None
        new_wins: dict[int, WindowInfo] = {}
        changed = False
        for wid, win in state.windows.items():
            should_focus = wid == target_id
            if win.is_focused != should_focus:
                changed = True
                new_wins[wid] = replace(win, is_focused=should_focus)
            else:
                new_wins[wid] = win
        if not changed:
            return state, False
        return replace(state, windows=new_wins), True

    if "WindowFocusTimestampChanged" in event and isinstance(
        event["WindowFocusTimestampChanged"], dict
    ):
        payload = event["WindowFocusTimestampChanged"]
        win_id = payload.get("id")
        ft = payload.get("focus_timestamp")
        if isinstance(win_id, int) and win_id in state.windows and isinstance(ft, dict):
            secs = ft.get("secs")
            nanos = ft.get("nanos")
            if isinstance(secs, int) and isinstance(nanos, int):
                new_wins = dict(state.windows)
                new_wins[win_id] = replace(
                    new_wins[win_id], focus_timestamp_ns=secs * 1_000_000_000 + nanos
                )
                return replace(state, windows=new_wins), True
        return state, False

    if "WindowUrgencyChanged" in event and isinstance(event["WindowUrgencyChanged"], dict):
        payload = event["WindowUrgencyChanged"]
        win_id = payload.get("id")
        if isinstance(win_id, int) and win_id in state.windows:
            new_wins = dict(state.windows)
            new_wins[win_id] = replace(new_wins[win_id], is_urgent=bool(payload.get("urgent", False)))
            return replace(state, windows=new_wins), True
        return state, False

    if "OutputsChanged" in event and isinstance(event["OutputsChanged"], dict):
        raw_outs = event["OutputsChanged"].get("outputs")
        if not isinstance(raw_outs, dict):
            return state, False
        new_outs: dict[str, OutputInfo] = {}
        for k, v in raw_outs.items():
            if isinstance(v, dict) and (oi := OutputInfo.from_raw(str(k), v)) is not None:
                new_outs[oi.name] = oi
        if new_outs != state.outputs:
            return replace(state, outputs=new_outs), True
        return state, False

    if "WindowLayoutsChanged" in event and isinstance(event["WindowLayoutsChanged"], dict):
        changes = event["WindowLayoutsChanged"].get("changes")
        if not isinstance(changes, list):
            return state, False
        new_wins = dict(state.windows)
        changed = False
        for entry in changes:
            win_id: int | None = None
            layout: dict[str, Any] | None = None
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                if isinstance(entry[0], int) and isinstance(entry[1], dict):
                    win_id, layout = entry[0], entry[1]
            elif isinstance(entry, dict):
                if isinstance(entry.get("id"), int) and isinstance(entry.get("layout"), dict):
                    win_id, layout = entry["id"], entry["layout"]
            if win_id is None or layout is None or win_id not in new_wins:
                continue
            pos = layout.get("pos_in_scrolling_layout")
            col: int | None = None
            row: int | None = None
            if isinstance(pos, (list, tuple)) and len(pos) >= 2:
                if isinstance(pos[0], int):
                    col = pos[0]
                if isinstance(pos[1], int):
                    row = pos[1]
            tile_size = _parse_float_pair(layout.get("tile_size"))
            window_size = _parse_int_pair(layout.get("window_size"))
            tile_pos = _parse_float_pair(layout.get("tile_pos_in_workspace_view"))
            win_off = _parse_float_pair(layout.get("window_offset_in_tile"))
            cur = new_wins[win_id]
            updated = replace(
                cur,
                col=col,
                row=row,
                tile_size=tile_size if tile_size is not None else cur.tile_size,
                window_size=window_size if window_size is not None else cur.window_size,
                tile_pos_in_workspace_view=tile_pos,
                window_offset_in_tile=win_off if win_off is not None else cur.window_offset_in_tile,
            )
            if updated != cur:
                new_wins[win_id] = updated
                changed = True
        if not changed:
            return state, False
        return replace(state, windows=new_wins), True

    return state, False


class NiriIntegration:
    """Event-driven niri IPC provider with persistent EventStream and action queries."""

    def __init__(self, *, start_stream: bool = False):
        self._saved_window_id: int | None = None
        self._state = NiriState()
        self._subscribers: list[Callable[[NiriState], None]] = []
        self._stop_event = threading.Event()
        self._stream_sock: socket.socket | None = None
        self._stream_thread: threading.Thread | None = None
        self._sock_lock = threading.Lock()
        if start_stream:
            self.start_event_stream()

    @property
    def state(self) -> NiriState:
        return self._state

    def subscribe(self, callback: Callable[[NiriState], None]) -> None:
        """Subscribe to niri state updates (invoked on the GLib main thread)."""
        if callback not in self._subscribers:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[NiriState], None]) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def start_event_stream(self) -> None:
        """Start persistent EventStream listener thread if not already running."""
        if self._stream_thread is not None and self._stream_thread.is_alive():
            return
        self._stop_event.clear()
        self._seed_initial_snapshot()
        self._stream_thread = threading.Thread(
            target=self._event_stream_loop,
            name="niri-event-stream",
            daemon=True,
        )
        self._stream_thread.start()

    def _seed_initial_snapshot(self) -> None:
        outs_resp = self._query("Outputs")
        outs_dict = (
            outs_resp.get("Outputs")
            if isinstance(outs_resp, dict) and "Outputs" in outs_resp
            else outs_resp
        )
        if isinstance(outs_dict, dict):
            self._state, _ = apply_niri_event(self._state, {"OutputsChanged": {"outputs": outs_dict}})
        ws_resp = self._query("Workspaces")
        ws_list = ws_resp.get("Workspaces") if isinstance(ws_resp, dict) else ws_resp
        if isinstance(ws_list, list):
            self._state, _ = apply_niri_event(self._state, {"WorkspacesChanged": {"workspaces": ws_list}})
        win_resp = self._query("Windows")
        win_list = win_resp.get("Windows") if isinstance(win_resp, dict) else win_resp
        if isinstance(win_list, list):
            self._state, _ = apply_niri_event(self._state, {"WindowsChanged": {"windows": win_list}})
        out_resp = self._query("FocusedOutput")
        if isinstance(out_resp, dict):
            fo = out_resp.get("FocusedOutput")
            name = fo.get("name") if isinstance(fo, dict) else out_resp.get("name")
            if isinstance(name, str) and name:
                self._state = replace(self._state, focused_output=name)

    def _dispatch_event_main(self, event: dict[str, Any]) -> bool:
        if self._stop_event.is_set():
            return False
        new_state, changed = apply_niri_event(self._state, event)
        if changed:
            self._state = new_state
            for cb in list(self._subscribers):
                try:
                    cb(self._state)
                except Exception:
                    pass
        return False

    def _event_stream_loop(self) -> None:
        backoff = 0.5
        while not self._stop_event.is_set():
            sock_path = os.environ.get("NIRI_SOCKET")
            if not sock_path or not os.path.exists(sock_path):
                self._stop_event.wait(backoff)
                backoff = min(10.0, backoff * 2.0)
                continue

            sock: socket.socket | None = None
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.connect(sock_path)
                sock.sendall(b'"EventStream"\n')
                with self._sock_lock:
                    self._stream_sock = sock
                backoff = 0.5

                with sock.makefile("r", encoding="utf-8", errors="replace") as reader:
                    for line in reader:
                        if self._stop_event.is_set():
                            break
                        raw = line.strip()
                        if not raw:
                            continue
                        try:
                            parsed = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(parsed, dict) and ("Ok" in parsed or "Err" in parsed):
                            continue
                        if isinstance(parsed, dict):
                            GLib.idle_add(self._dispatch_event_main, parsed)
            except OSError:
                pass
            finally:
                with self._sock_lock:
                    if self._stream_sock is sock:
                        self._stream_sock = None
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

            if not self._stop_event.is_set():
                self._stop_event.wait(backoff)
                backoff = min(10.0, backoff * 2.0)

    def shutdown(self) -> None:
        """Stop the EventStream background thread and close open sockets."""
        self._stop_event.set()
        with self._sock_lock:
            if self._stream_sock is not None:
                try:
                    self._stream_sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    self._stream_sock.close()
                except OSError:
                    pass
                self._stream_sock = None
        if self._stream_thread is not None and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=0.5)
        self._subscribers.clear()

    @staticmethod
    def _query(command: Any) -> Any | None:
        sock_path = os.environ.get("NIRI_SOCKET")
        if sock_path and os.path.exists(sock_path):
            try:
                conn = Gio.SocketClient().connect(Gio.UnixSocketAddress.new(sock_path))
                out = Gio.DataOutputStream.new(conn.get_output_stream())
                inp = Gio.DataInputStream.new(conn.get_input_stream())
                payload = (json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8")
                out.write_all(payload, None)
                out.flush(None)
                raw, _ = inp.read_line(None)
                conn.close(None)
                if raw:
                    parsed = json.loads(raw.decode("utf-8"))
                    if isinstance(parsed, dict) and "Ok" in parsed:
                        return parsed["Ok"]
                    return parsed
            except Exception:
                pass

        if shutil.which("niri") and isinstance(command, str):
            cli_map = {
                "FocusedWindow": "focused-window",
                "FocusedOutput": "focused-output",
                "Workspaces": "workspaces",
                "Outputs": "outputs",
                "Windows": "windows",
            }
            if subcmd := cli_map.get(command):
                try:
                    res = subprocess.run(
                        ["niri", "msg", "--json", subcmd],
                        capture_output=True,
                        text=True,
                        timeout=1.5,
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        return json.loads(res.stdout)
                except Exception:
                    pass
        return None

    def focus_window(self, window_id: int) -> bool:
        """Focus a specific window by its niri ID and clear any previously saved window."""
        self._saved_window_id = None
        res = self._query({"Action": {"FocusWindow": {"id": int(window_id)}}})
        return res == "Handled" or res is not None

    def focus_workspace(self, workspace_id: int) -> bool:
        """Focus a workspace by its stable niri workspace ID."""
        self._saved_window_id = None
        res = self._query({"Action": {"FocusWorkspace": {"reference": {"Id": int(workspace_id)}}}})
        return res == "Handled" or res is not None

    def get_focused_window(self) -> dict[str, Any] | None:
        """Return currently focused niri window metadata if available."""
        for win in self._state.windows.values():
            if win.is_focused:
                return {"id": win.id, "workspace_id": win.workspace_id, "app_id": win.app_id}
        res = self._query("FocusedWindow")
        if isinstance(res, dict):
            if "FocusedWindow" in res:
                return res["FocusedWindow"]
            if "id" in res:
                return res
        return None

    def capture_focused_window(self) -> None:
        """Remember the currently focused application window before showing a tab."""
        win = self.get_focused_window()
        if isinstance(win, dict) and isinstance(win.get("id"), int):
            self._saved_window_id = win["id"]

    def restore_focused_window(self) -> None:
        """Restore focus to the previously focused application window if still present."""
        if self._saved_window_id is None:
            return
        win_id = self._saved_window_id
        self._saved_window_id = None
        self._query({"Action": {"FocusWindow": {"id": win_id}}})

    def get_active_output_name(self) -> str | None:
        """Return output name of focused window/workspace, or query niri if cache empty."""
        if out := self._state.active_output():
            return out

        win = self.get_focused_window()
        if isinstance(win, dict) and isinstance(win.get("workspace_id"), int):
            ws_resp = self._query("Workspaces")
            ws_list = ws_resp.get("Workspaces") if isinstance(ws_resp, dict) else ws_resp
            if isinstance(ws_list, list):
                for ws in ws_list:
                    if isinstance(ws, dict) and ws.get("id") == win["workspace_id"]:
                        if out := ws.get("output"):
                            return str(out)

        out_resp = self._query("FocusedOutput")
        if isinstance(out_resp, dict):
            if "FocusedOutput" in out_resp and isinstance(out_resp["FocusedOutput"], dict):
                return out_resp["FocusedOutput"].get("name")
            if name := out_resp.get("name"):
                return str(name)
        return None

    def resolve_active_gdk_monitor(self) -> Gdk.Monitor | None:
        """Select monitor: focused window/output -> pointer monitor -> primary monitor."""
        display = Gdk.Display.get_default()
        if display is None:
            return None

        n_monitors = display.get_n_monitors()
        if n_monitors <= 0:
            return None

        output_name = self.get_active_output_name()
        if output_name:
            for idx in range(n_monitors):
                mon = display.get_monitor(idx)
                if mon is not None and hasattr(mon, "get_connector"):
                    if mon.get_connector() == output_name:
                        return mon

        try:
            seat = display.get_default_seat()
            pointer = seat.get_pointer() if seat else None
            if pointer is not None:
                _screen, x, y = pointer.get_position()
                mon = display.get_monitor_at_point(x, y)
                if mon is not None:
                    return mon
        except Exception:
            pass

        return display.get_primary_monitor() or display.get_monitor(0)

    @staticmethod
    def get_monitor_workarea_size(mon: Gdk.Monitor | None) -> tuple[int, int] | None:
        """Return (width, height) of the monitor's usable workarea if available."""
        if mon is None:
            return None
        try:
            rect = mon.get_workarea()
            if rect.width > 0 and rect.height > 0:
                return int(rect.width), int(rect.height)
        except Exception:
            pass
        return None

    @staticmethod
    def _build_app_candidates(app_name: str, desktop_entry: str) -> list[str]:
        candidates: list[str] = []
        for raw in (desktop_entry, app_name):
            cleaned = (raw or "").strip().lower()
            if cleaned:
                candidates.append(cleaned)
                if cleaned.endswith(".desktop"):
                    candidates.append(cleaned[:-8])
        return candidates

    @staticmethod
    def _build_player_candidates(
        app_name: str, desktop_entry: str, bus_name: str = ""
    ) -> list[str]:
        candidates: list[str] = []

        def _add(val: str) -> None:
            cleaned = (val or "").strip().lower()
            if not cleaned:
                return
            if cleaned not in candidates:
                candidates.append(cleaned)
            if cleaned.endswith(".desktop"):
                stem = cleaned[:-8]
                if stem and stem not in candidates:
                    candidates.append(stem)

        _add(desktop_entry)
        if bus_name:
            short = bus_name.removeprefix("org.mpris.MediaPlayer2.").split(".")[0]
            _add(short)
        _add(app_name)
        for token in (app_name or "").replace("-", " ").split():
            if len(token) >= 3:
                _add(token)
        return candidates

    @staticmethod
    def _find_desktop_app_info(app_name: str, desktop_entry: str) -> Gio.DesktopAppInfo | None:
        for entry in (desktop_entry, app_name):
            cleaned = (entry or "").strip()
            if not cleaned:
                continue
            desktop_id = cleaned if cleaned.endswith(".desktop") else f"{cleaned}.desktop"
            try:
                app_info = Gio.DesktopAppInfo.new(desktop_id)
                if app_info is not None:
                    return app_info
            except Exception:
                pass
            try:
                matches = Gio.DesktopAppInfo.search(cleaned)
                for group in matches:
                    if group:
                        app_info = Gio.DesktopAppInfo.new(group[0])
                        if app_info is not None:
                            return app_info
            except Exception:
                pass
        return None

    def _find_matching_window_id(
        self,
        *,
        candidates: list[str],
        pid: int | None,
        title: str = "",
        query_live: bool = False,
    ) -> int | None:
        if pid is None and not candidates and not title:
            return None

        windows: list[dict[str, Any]] = []
        if query_live:
            win_resp = self._query("Windows")
            raw_wins = win_resp.get("Windows") if isinstance(win_resp, dict) else win_resp
            if isinstance(raw_wins, list):
                windows = [w for w in raw_wins if isinstance(w, dict)]
        if not windows and self.state.windows:
            windows = [
                {"id": w.id, "pid": w.pid, "app_id": w.app_id, "title": w.title}
                for w in self.state.windows.values()
            ]

        title_l = (title or "").strip().lower()

        def _pick_best(matches: list[dict[str, Any]]) -> int | None:
            if not matches:
                return None
            if title_l:
                for win in matches:
                    wt = str(win.get("title") or "").lower()
                    if wt and (title_l in wt or wt in title_l):
                        return win["id"]
            return matches[0]["id"]

        if pid is not None:
            pid_matches = [
                w for w in windows if w.get("pid") == pid and isinstance(w.get("id"), int)
            ]
            if best := _pick_best(pid_matches):
                return best

        app_matches: list[dict[str, Any]] = []
        for win in windows:
            win_id = win.get("id")
            if not isinstance(win_id, int):
                continue
            app_id = str(win.get("app_id") or "").lower()
            if app_id and any(cand == app_id or cand in app_id or app_id in cand for cand in candidates):
                app_matches.append(win)
        if best := _pick_best(app_matches):
            return best

        if title_l:
            for win in windows:
                win_id = win.get("id")
                wt = str(win.get("title") or "").lower()
                if isinstance(win_id, int) and wt and (title_l in wt or wt in title_l):
                    return win_id

        return None

    def can_focus_player_window(
        self,
        *,
        app_name: str = "",
        desktop_entry: str = "",
        bus_name: str = "",
        pid: int | None = None,
        title: str = "",
    ) -> bool:
        """Return whether an existing niri window matches the given media/audio player."""
        candidates = self._build_player_candidates(app_name, desktop_entry, bus_name=bus_name)
        return (
            self._find_matching_window_id(
                candidates=candidates, pid=pid, title=title, query_live=False
            )
            is not None
        )

    def focus_player_window(
        self,
        *,
        app_name: str = "",
        desktop_entry: str = "",
        bus_name: str = "",
        pid: int | None = None,
        title: str = "",
    ) -> bool:
        """Focus an existing niri window for a media/audio player without launching a new app."""
        candidates = self._build_player_candidates(app_name, desktop_entry, bus_name=bus_name)
        win_id = self._find_matching_window_id(
            candidates=candidates, pid=pid, title=title, query_live=True
        )
        if win_id is not None:
            return self.focus_window(win_id)
        return False

    def can_activate_application(
        self,
        *,
        app_name: str = "",
        desktop_entry: str = "",
        pid: int | None = None,
    ) -> bool:
        """Return whether there is a live window or launchable desktop entry to open/focus."""
        candidates = self._build_app_candidates(app_name, desktop_entry)
        if not candidates and pid is None:
            return False
        if self._find_matching_window_id(candidates=candidates, pid=pid, query_live=False) is not None:
            return True
        return self._find_desktop_app_info(app_name, desktop_entry) is not None

    def activate_application(
        self,
        *,
        app_name: str = "",
        desktop_entry: str = "",
        pid: int | None = None,
    ) -> bool:
        """Focus a matching window in niri or launch the corresponding desktop entry."""
        candidates = self._build_app_candidates(app_name, desktop_entry)
        if not candidates and pid is None:
            return False

        win_id = self._find_matching_window_id(candidates=candidates, pid=pid, query_live=True)
        if win_id is not None:
            self._query({"Action": {"FocusWindow": {"id": win_id}}})
            return True

        app_info = self._find_desktop_app_info(app_name, desktop_entry)
        if app_info is not None:
            try:
                app_info.launch([], None)
                return True
            except Exception:
                pass

        return False
