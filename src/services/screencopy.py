"""Live Wayland window preview capture (`zwlr_screencopy_manager_v1`) and off-screen caching."""

from __future__ import annotations

import array
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import mmap
import os
import socket
import struct
import threading
import time
from typing import Any

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib

from .niri import NiriIntegration, NiriState

WL_SHM_FORMAT_ARGB8888 = 0
WL_SHM_FORMAT_XRGB8888 = 1
WL_SHM_FORMAT_ABGR8888 = 0x34324241
WL_SHM_FORMAT_XBGR8888 = 0x34324258

_SCREENCOPY_FLAG_Y_INVERT = 1


def _pack_wl_str(value: str) -> bytes:
    raw = value.encode("utf-8") + b"\x00"
    pad = (-len(raw)) % 4
    return struct.pack("=I", len(raw)) + raw + (b"\x00" * pad)


def _unpack_wl_str(payload: bytes, offset: int) -> tuple[str, int]:
    length = struct.unpack_from("=I", payload, offset)[0]
    raw = payload[offset + 4 : offset + 4 + length].rstrip(b"\x00").decode("utf-8", "replace")
    pad = (-length) % 4
    return raw, offset + 4 + length + pad


def shm_bytes_to_scaled_pixbuf(
    raw_bytes: bytes | bytearray | memoryview,
    fmt: int,
    width: int,
    height: int,
    stride: int,
    flags: int = 0,
    *,
    max_width: int = 432,
    max_height: int = 272,
) -> GdkPixbuf.Pixbuf | None:
    """Convert raw `wl_shm` screencopy bytes into a crisp scaled `GdkPixbuf.Pixbuf`."""
    if width <= 0 or height <= 0 or stride < width * 4:
        return None
    needed = stride * height
    if len(raw_bytes) < needed:
        return None

    if fmt in (WL_SHM_FORMAT_ABGR8888, WL_SHM_FORMAT_XBGR8888):
        # Convert RGBA/RGBX -> BGRA/BGRX into mutable bytearray for Cairo.
        buf = bytearray(needed)
        mv = memoryview(raw_bytes)
        for row in range(height):
            row_start = row * stride
            row_end = row_start + width * 4
            row_slice = mv[row_start:row_end]
            buf[row_start + 0 : row_end : 4] = row_slice[2::4]
            buf[row_start + 1 : row_end : 4] = row_slice[1::4]
            buf[row_start + 2 : row_end : 4] = row_slice[0::4]
            buf[row_start + 3 : row_end : 4] = (
                row_slice[3::4] if fmt == WL_SHM_FORMAT_ABGR8888 else b"\xff" * width
            )
        cairo_fmt = cairo.FORMAT_ARGB32 if fmt == WL_SHM_FORMAT_ABGR8888 else cairo.FORMAT_RGB24
    elif fmt in (WL_SHM_FORMAT_ARGB8888, WL_SHM_FORMAT_XRGB8888):
        buf = bytearray(raw_bytes[:needed])
        cairo_fmt = cairo.FORMAT_ARGB32 if fmt == WL_SHM_FORMAT_ARGB8888 else cairo.FORMAT_RGB24
    else:
        return None

    src_surf = cairo.ImageSurface.create_for_data(buf, cairo_fmt, width, height, stride)
    scale = min(1.0, float(max_width) / float(width), float(max_height) / float(height))
    dst_w = max(1, int(round(width * scale)))
    dst_h = max(1, int(round(height * scale)))

    dst_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, dst_w, dst_h)
    cr = cairo.Context(dst_surf)
    sx = float(dst_w) / float(width)
    sy = float(dst_h) / float(height)
    if flags & _SCREENCOPY_FLAG_Y_INVERT:
        cr.translate(0.0, float(dst_h))
        cr.scale(sx, -sy)
    else:
        cr.scale(sx, sy)
    cr.set_source_surface(src_surf, 0.0, 0.0)
    pattern = cr.get_source()
    if hasattr(pattern, "set_filter"):
        pattern.set_filter(cairo.FILTER_BILINEAR)
    cr.paint()
    dst_surf.flush()
    return Gdk.pixbuf_get_from_surface(dst_surf, 0, 0, dst_w, dst_h)


class _WaylandScreencopyClient:
    """Minimal pure-Python Wayland `zwlr_screencopy_manager_v1` client."""

    def __init__(self, *, timeout: float = 0.6):
        self._timeout = timeout
        self._sock: socket.socket | None = None
        self._buf = b""
        self._next_id = 1
        self._capture_count = 0
        self._shm_id: int | None = None
        self._screencopy_id: int | None = None
        self._screencopy_ver: int = 0
        self._xdg_out_mgr_id: int | None = None
        self._outputs_by_name: dict[str, int] = {}
        self._default_output_id: int | None = None

    def _alloc_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _send(self, obj_id: int, op: int, payload: bytes = b"", fds: tuple[int, ...] = ()) -> None:
        if self._sock is None:
            raise RuntimeError("Wayland socket closed")
        size = 8 + len(payload)
        msg = struct.pack("=IHH", obj_id, op, size) + payload
        if fds:
            self._sock.sendmsg([msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))])
        else:
            self._sock.sendall(msg)

    def _read_events(self, stop_fn: Callable[[], bool]):
        assert self._sock is not None
        while not stop_fn():
            while len(self._buf) >= 8:
                obj_id, size_op = struct.unpack_from("=II", self._buf, 0)
                size = size_op >> 16
                op = size_op & 0xFFFF
                if size < 8:
                    raise RuntimeError("Malformed Wayland event")
                if len(self._buf) < size:
                    break
                payload = self._buf[8:size]
                self._buf = self._buf[size:]
                yield obj_id, op, payload
                if stop_fn():
                    return
            if stop_fn():
                return
            chunk = self._sock.recv(65536)
            if not chunk:
                raise RuntimeError("Wayland EOF")
            self._buf += chunk

    def _connect(self) -> bool:
        self.close()
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
        display = os.environ.get("WAYLAND_DISPLAY")
        if not runtime_dir or not display:
            return False
        sock_path = os.path.join(runtime_dir, display) if not os.path.isabs(display) else display
        if not os.path.exists(sock_path):
            return False

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self._timeout)
        sock.connect(sock_path)
        self._sock = sock
        self._buf = b""
        self._next_id = 1
        self._capture_count = 0
        self._outputs_by_name.clear()
        self._default_output_id = None

        reg_id = self._alloc_id()  # 2
        sync_id = self._alloc_id()  # 3
        self._send(1, 1, struct.pack("=I", reg_id))
        self._send(1, 0, struct.pack("=I", sync_id))

        globals_found: dict[str, list[tuple[int, int]]] = {}
        sync_done = False
        for obj_id, op, payload in self._read_events(lambda: sync_done):
            if obj_id == reg_id and op == 0:
                gname = struct.unpack_from("=I", payload, 0)[0]
                iface, off = _unpack_wl_str(payload, 4)
                ver = struct.unpack_from("=I", payload, off)[0]
                globals_found.setdefault(iface, []).append((gname, ver))
            elif obj_id == sync_id and op == 0:
                sync_done = True

        shm_list = globals_found.get("wl_shm", [])
        sc_list = globals_found.get("zwlr_screencopy_manager_v1", [])
        out_list = globals_found.get("wl_output", [])
        if not shm_list or not sc_list or not out_list:
            self.close()
            return False

        def bind_global(name: int, iface: str, ver: int) -> int:
            oid = self._alloc_id()
            self._send(reg_id, 0, struct.pack("=I", name) + _pack_wl_str(iface) + struct.pack("=II", ver, oid))
            return oid

        self._shm_id = bind_global(shm_list[0][0], "wl_shm", 1)
        self._screencopy_ver = min(3, sc_list[0][1])
        self._screencopy_id = bind_global(sc_list[0][0], "zwlr_screencopy_manager_v1", self._screencopy_ver)

        xdg_list = globals_found.get("zxdg_output_manager_v1", [])
        self._xdg_out_mgr_id = (
            bind_global(xdg_list[0][0], "zxdg_output_manager_v1", min(3, xdg_list[0][1]))
            if xdg_list
            else None
        )

        wl_output_ids: dict[int, str] = {}
        xdg_to_wl_output: dict[int, int] = {}
        for gname, gver in out_list:
            oid = bind_global(gname, "wl_output", min(4, gver))
            if self._default_output_id is None:
                self._default_output_id = oid
            wl_output_ids[oid] = ""
            if self._xdg_out_mgr_id is not None:
                xid = self._alloc_id()
                self._send(self._xdg_out_mgr_id, 1, struct.pack("=II", xid, oid))
                xdg_to_wl_output[xid] = oid

        sync2 = self._alloc_id()
        self._send(1, 0, struct.pack("=I", sync2))
        sync2_done = False
        for obj_id, op, payload in self._read_events(lambda: sync2_done):
            if obj_id in xdg_to_wl_output and op == 3:  # zxdg_output_v1::name
                oname, _ = _unpack_wl_str(payload, 0)
                if oname:
                    wl_output_ids[xdg_to_wl_output[obj_id]] = oname
            elif obj_id in wl_output_ids and op == 4:  # wl_output::name (v4)
                oname, _ = _unpack_wl_str(payload, 0)
                if oname and not wl_output_ids[obj_id]:
                    wl_output_ids[obj_id] = oname
            elif obj_id == sync2 and op == 0:
                sync2_done = True

        for oid, oname in wl_output_ids.items():
            if oname:
                self._outputs_by_name[oname] = oid
        return True

    def ensure_connected(self) -> bool:
        if self._sock is not None and self._capture_count < 4000:
            return True
        try:
            return self._connect()
        except Exception:
            self.close()
            return False

    def _capture_frame(
        self,
        output_name: str,
        send_capture_request: Callable[[int, int], None],
        *,
        allow_default_fallback: bool = True,
    ) -> tuple[bytes, int, int, int, int, int] | None:
        if not self.ensure_connected():
            return None
        assert self._shm_id is not None and self._screencopy_id is not None
        wl_out = self._outputs_by_name.get(output_name)
        if wl_out is None:
            if allow_default_fallback or not self._outputs_by_name:
                wl_out = self._default_output_id
        if wl_out is None:
            return None

        frame_id = self._alloc_id()
        pool_id: int | None = None
        buf_id: int | None = None
        shm_fd: int | None = None

        try:
            send_capture_request(frame_id, wl_out)

            buf_spec: tuple[int, int, int, int] | None = None
            flags = 0
            ready = False
            failed = False
            copied = False

            def _submit_copy() -> None:
                nonlocal pool_id, buf_id, shm_fd, copied
                if copied or buf_spec is None:
                    return
                fmt, bw, bh, stride = buf_spec
                size_bytes = stride * bh
                if bw <= 0 or bh <= 0 or size_bytes <= 0:
                    return
                shm_fd = os.memfd_create("fabric-window-preview")
                os.ftruncate(shm_fd, size_bytes)
                pool_id = self._alloc_id()
                buf_id = self._alloc_id()
                self._send(self._shm_id, 0, struct.pack("=Ii", pool_id, size_bytes), fds=(shm_fd,))
                self._send(pool_id, 0, struct.pack("=IiiiiI", buf_id, 0, bw, bh, stride, fmt))
                self._send(frame_id, 0, struct.pack("=I", buf_id))
                copied = True

            for obj_id, op, payload in self._read_events(lambda: ready or failed):
                if obj_id == 1 and op == 0:  # wl_display::error
                    failed = True
                elif obj_id == frame_id:
                    if op == 0:  # buffer
                        buf_spec = struct.unpack_from("=IIII", payload, 0)
                        if self._screencopy_ver < 3:
                            _submit_copy()
                    elif op == 1:  # flags
                        flags = struct.unpack_from("=I", payload, 0)[0]
                    elif op == 2:  # ready
                        ready = True
                    elif op == 3:  # failed
                        failed = True
                    elif op == 6:  # buffer_done (v3)
                        _submit_copy()

            if not ready or buf_spec is None or shm_fd is None:
                return None
            fmt, bw, bh, stride = buf_spec
            size_bytes = stride * bh
            with mmap.mmap(shm_fd, size_bytes, access=mmap.ACCESS_READ) as mm:
                raw = bytes(mm[:size_bytes])
            self._capture_count += 1
            return (raw, fmt, bw, bh, stride, flags)
        except Exception:
            self.close()
            return None
        finally:
            if self._sock is not None:
                try:
                    self._send(frame_id, 1)  # zwlr_screencopy_frame_v1::destroy
                except Exception:
                    pass
                if buf_id is not None:
                    try:
                        self._send(buf_id, 0)  # wl_buffer::destroy
                    except Exception:
                        pass
                if pool_id is not None:
                    try:
                        self._send(pool_id, 1)  # wl_shm_pool::destroy
                    except Exception:
                        pass
            if shm_fd is not None:
                try:
                    os.close(shm_fd)
                except OSError:
                    pass

    def capture_output(self, output_name: str) -> tuple[bytes, int, int, int, int, int] | None:
        return self._capture_frame(
            output_name,
            lambda frame_id, wl_out: self._send(
                self._screencopy_id,  # type: ignore[arg-type]
                0,  # zwlr_screencopy_manager_v1::capture_output
                struct.pack("=IiI", frame_id, 0, wl_out),
            ),
            allow_default_fallback=False,
        )

    def capture_output_region(
        self,
        output_name: str,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> tuple[bytes, int, int, int, int, int] | None:
        if width <= 0 or height <= 0:
            return None
        return self._capture_frame(
            output_name,
            lambda frame_id, wl_out: self._send(
                self._screencopy_id,  # type: ignore[arg-type]
                1,  # zwlr_screencopy_manager_v1::capture_output_region
                struct.pack("=IiIiiii", frame_id, 0, wl_out, int(x), int(y), int(width), int(height)),
            ),
            allow_default_fallback=True,
        )

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._buf = b""
        self._shm_id = None
        self._screencopy_id = None
        self._xdg_out_mgr_id = None
        self._outputs_by_name.clear()
        self._default_output_id = None


@dataclass
class CachedWindowPreview:
    """Cached desktop capture thumbnail for a window."""

    pixbuf: GdkPixbuf.Pixbuf
    captured_at_s: float
    region: tuple[str, int, int, int, int]


@dataclass
class CachedOutputPreview:
    """Cached live capture thumbnail for a display output."""

    pixbuf: GdkPixbuf.Pixbuf
    captured_at_s: float


class WindowPreviewService:
    """Async live `zwlr_screencopy` capture & thumbnail cache for Niri windows and display outputs."""

    def __init__(
        self,
        *,
        niri: NiriIntegration | None = None,
        live_interval_ms: int = 250,
        cache_refresh_ms: int = 4000,
        settle_delay_ms: int = 160,
        thumb_max_width: int = 432,
        thumb_max_height: int = 272,
    ):
        self._niri = niri
        self._live_interval_ms = max(80, int(live_interval_ms))
        self._cache_refresh_ms = max(1000, int(cache_refresh_ms))
        self._settle_delay_ms = max(40, int(settle_delay_ms))
        self._thumb_max_w = max(120, int(thumb_max_width))
        self._thumb_max_h = max(80, int(thumb_max_height))

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._pending: dict[int, tuple[str, int, int, int, int]] = {}
        self._priority_win_id: int | None = None
        self._cache: dict[int, CachedWindowPreview] = {}
        self._pending_outputs: dict[str, None] = {}
        self._output_cache: dict[str, CachedOutputPreview] = {}
        self._live_outputs: tuple[str, ...] = ()
        self._latest_state: NiriState | None = niri.state if niri is not None else None
        self._hovered_win_id: int | None = None
        self._subscribers: list[Callable[[int], None]] = []
        self._output_subscribers: list[Callable[[str], None]] = []

        self._client = _WaylandScreencopyClient()
        self._stop = False
        self._worker: threading.Thread | None = None
        self._live_timer_id: int | None = None
        self._output_live_timer_id: int | None = None
        self._settle_timer_id: int | None = None
        self._cache_timer_id: int | None = None

    def start(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop = False
            self._worker = threading.Thread(
                target=self._worker_loop,
                name="window-screencopy-worker",
                daemon=True,
            )
            self._worker.start()
        if self._cache_timer_id is None:
            self._cache_timer_id = GLib.timeout_add(self._cache_refresh_ms, self._on_periodic_cache_tick)
        if self._latest_state is not None:
            self.on_niri_state(self._latest_state)

    def shutdown(self) -> None:
        for attr in ("_live_timer_id", "_output_live_timer_id", "_settle_timer_id", "_cache_timer_id"):
            tid = getattr(self, attr)
            if tid is not None:
                try:
                    GLib.source_remove(tid)
                except Exception:
                    pass
                setattr(self, attr, None)
        self._live_outputs = ()
        with self._lock:
            self._stop = True
            self._pending.clear()
            self._pending_outputs.clear()
            self._cond.notify_all()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=0.6)
        self._client.close()
        self._subscribers.clear()
        self._output_subscribers.clear()

    def subscribe(self, callback: Callable[[int], None]) -> None:
        if callback not in self._subscribers:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[int], None]) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def subscribe_output(self, callback: Callable[[str], None]) -> None:
        if callback not in self._output_subscribers:
            self._output_subscribers.append(callback)

    def unsubscribe_output(self, callback: Callable[[str], None]) -> None:
        if callback in self._output_subscribers:
            self._output_subscribers.remove(callback)

    def get_preview(
        self, window_id: int, state: NiriState | None = None
    ) -> tuple[GdkPixbuf.Pixbuf | None, bool]:
        """Return `(cached_or_live_pixbuf, is_currently_on_display)`."""
        st = state or (self._niri.state if self._niri is not None else self._latest_state)
        is_live = st.resolve_visible_window_region(window_id) is not None if st is not None else False
        with self._lock:
            entry = self._cache.get(window_id)
            return (entry.pixbuf if entry is not None else None, is_live)

    def get_output_preview(self, output_name: str) -> GdkPixbuf.Pixbuf | None:
        """Return latest cached `GdkPixbuf.Pixbuf` for a display output, if available."""
        with self._lock:
            entry = self._output_cache.get(output_name)
            return entry.pixbuf if entry is not None else None

    def set_hovered_window(self, window_id: int | None) -> None:
        """Enable live screencopy updates while hovering a window button."""
        if self._live_timer_id is not None:
            GLib.source_remove(self._live_timer_id)
            self._live_timer_id = None
        self._hovered_win_id = window_id
        if window_id is None:
            return
        self.start()
        self._enqueue_window(window_id, priority=True)
        self._live_timer_id = GLib.timeout_add(self._live_interval_ms, self._on_live_hover_tick)

    def set_live_outputs(self, output_names: Sequence[str]) -> None:
        """Enable or stop live screencopy updates for visible display cards."""
        names = tuple(dict.fromkeys(str(n) for n in output_names if n))
        if not names:
            if self._output_live_timer_id is not None:
                GLib.source_remove(self._output_live_timer_id)
                self._output_live_timer_id = None
            self._live_outputs = ()
            with self._lock:
                self._pending_outputs.clear()
            return
        changed = names != self._live_outputs
        self._live_outputs = names
        self.start()
        if changed or self._output_live_timer_id is None:
            self._enqueue_outputs(names)
        if self._output_live_timer_id is None:
            self._output_live_timer_id = GLib.timeout_add(self._live_interval_ms, self._on_live_output_tick)

    def on_niri_state(self, state: NiriState) -> None:
        """Prune closed windows/outputs and queue debounced cache captures for visible windows."""
        with self._lock:
            self._latest_state = state
            for wid in list(self._cache.keys()):
                if wid not in state.windows:
                    del self._cache[wid]
            for wid in list(self._pending.keys()):
                if wid not in state.windows:
                    del self._pending[wid]
            if state.outputs:
                for out_name in list(self._output_cache.keys()):
                    if out_name not in state.outputs:
                        del self._output_cache[out_name]
                for out_name in list(self._pending_outputs.keys()):
                    if out_name not in state.outputs:
                        del self._pending_outputs[out_name]
        if self._settle_timer_id is not None:
            GLib.source_remove(self._settle_timer_id)
        self._settle_timer_id = GLib.timeout_add(self._settle_delay_ms, self._on_settle_capture)

    def _on_settle_capture(self) -> bool:
        self._settle_timer_id = None
        self.capture_visible_windows()
        return False

    def _on_live_hover_tick(self) -> bool:
        wid = self._hovered_win_id
        if wid is None:
            self._live_timer_id = None
            return False
        self._enqueue_window(wid, priority=True)
        return True

    def _on_live_output_tick(self) -> bool:
        if not self._live_outputs:
            self._output_live_timer_id = None
            return False
        self._enqueue_outputs(self._live_outputs)
        return True

    def _on_periodic_cache_tick(self) -> bool:
        self.capture_visible_windows(max_age_s=max(1.0, self._cache_refresh_ms / 1000.0 - 0.5))
        return True

    def capture_visible_windows(self, *, max_age_s: float = 0.0) -> None:
        st = self._niri.state if self._niri is not None else self._latest_state
        if st is None:
            return
        regions = st.visible_window_regions()
        if not regions:
            return
        now = time.monotonic()
        with self._lock:
            for wid, reg in regions.items():
                if max_age_s > 0.0:
                    cur = self._cache.get(wid)
                    if cur is not None and (now - cur.captured_at_s) < max_age_s:
                        continue
                self._pending[wid] = reg
            if self._pending:
                self._cond.notify_all()

    def _enqueue_window(self, window_id: int, *, priority: bool = False) -> None:
        st = self._niri.state if self._niri is not None else self._latest_state
        if st is None:
            return
        reg = st.resolve_visible_window_region(window_id)
        if reg is None:
            return
        with self._lock:
            self._pending[window_id] = reg
            if priority:
                self._priority_win_id = window_id
            self._cond.notify_all()

    def _enqueue_outputs(self, output_names: Sequence[str]) -> None:
        with self._lock:
            for name in output_names:
                if name:
                    self._pending_outputs[name] = None
            if self._pending_outputs:
                self._cond.notify_all()

    def _capture_and_scale(
        self,
        captured: tuple[bytes, int, int, int, int, int] | None,
    ) -> GdkPixbuf.Pixbuf | None:
        if captured is None:
            return None
        raw_bytes, fmt, bw, bh, stride, flags = captured
        return shm_bytes_to_scaled_pixbuf(
            raw_bytes,
            fmt,
            bw,
            bh,
            stride,
            flags,
            max_width=self._thumb_max_w,
            max_height=self._thumb_max_h,
        )

    def _worker_loop(self) -> None:
        while True:
            task_kind: str
            win_task: tuple[int, tuple[str, int, int, int, int]] | None = None
            out_task: str | None = None
            with self._lock:
                while not self._stop and not self._pending and not self._pending_outputs:
                    self._cond.wait()
                if self._stop:
                    return
                wid = self._priority_win_id
                if wid is not None and wid in self._pending:
                    self._priority_win_id = None
                    task_kind = "window"
                    win_task = (wid, self._pending.pop(wid))
                elif self._pending_outputs:
                    task_kind = "output"
                    out_task = next(iter(self._pending_outputs))
                    del self._pending_outputs[out_name_key := out_task]
                else:
                    self._priority_win_id = None
                    task_kind = "window"
                    win_task = self._pending.popitem()

            if task_kind == "output" and out_task is not None:
                pixbuf = self._capture_and_scale(self._client.capture_output(out_task))
                if pixbuf is None:
                    continue
                entry_out = CachedOutputPreview(pixbuf=pixbuf, captured_at_s=time.monotonic())
                with self._lock:
                    self._output_cache[out_task] = entry_out
                GLib.idle_add(self._emit_output_updated_main, out_task)
                continue

            assert win_task is not None
            wid, reg = win_task
            out_name, rx, ry, rw, rh = reg
            pixbuf = self._capture_and_scale(self._client.capture_output_region(out_name, rx, ry, rw, rh))
            if pixbuf is None:
                continue

            entry = CachedWindowPreview(pixbuf=pixbuf, captured_at_s=time.monotonic(), region=reg)
            with self._lock:
                if wid not in (self._latest_state.windows if self._latest_state is not None else {}):
                    if self._latest_state is not None:
                        continue
                self._cache[wid] = entry

            GLib.idle_add(self._emit_updated_main, wid)

    def _emit_updated_main(self, window_id: int) -> bool:
        if self._stop:
            return False
        for cb in list(self._subscribers):
            try:
                cb(window_id)
            except Exception:
                pass
        return False

    def _emit_output_updated_main(self, output_name: str) -> bool:
        if self._stop:
            return False
        for cb in list(self._output_subscribers):
            try:
                cb(output_name)
            except Exception:
                pass
        return False
