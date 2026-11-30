"""Event-driven MPD client using the native MPD protocol (`idle player`) without polling."""

from __future__ import annotations

import os
import socket
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib


@dataclass(frozen=True)
class MpdState:
    """Snapshot of the current MPD playback state."""

    active: bool = False  # True only when Playing or Paused with a loaded track
    playback_status: str = "Stopped"  # "Playing" | "Paused" | "Stopped"
    title: str = ""
    artist: str = ""
    file_path: str = ""
    artwork_path: str | None = None
    length_us: int = 0
    position_us: int = 0


def parse_mpd_kv(lines: list[str]) -> dict[str, str]:
    """Parse `Key: Value` lines from an MPD response (preserving first/relevant tag)."""
    result: dict[str, str] = {}
    for line in lines:
        if ": " in line:
            k, v = line.split(": ", 1)
            key = k.strip().lower()
            if key not in result:
                result[key] = v.strip()
    return result


def find_local_mpd_artwork(song_file: str, music_dir: Path | None = None) -> str | None:
    """Look up local cover artwork inside the song's directory without network calls."""
    if not song_file or "://" in song_file:
        return None
    base = music_dir or Path(os.environ.get("XDG_MUSIC_DIR") or (Path.home() / "music"))
    song_dir = (base / song_file).parent
    if not song_dir.is_dir():
        return None
    for stem in ("cover", "folder", "front", "album", "Cover", "Folder", "Front"):
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            candidate = song_dir / f"{stem}{ext}"
            if candidate.is_file():
                return str(candidate)
    return None


def _resolve_mpd_endpoint() -> tuple[str, int, str | None]:
    raw_host = os.environ.get("MPD_HOST", "127.0.0.1")
    password: str | None = None
    if "@" in raw_host and not raw_host.startswith("/"):
        password, raw_host = raw_host.split("@", 1)
    port = int(os.environ.get("MPD_PORT", "6600"))
    return raw_host, port, password


def detect_mpd_event(
    *,
    state: MpdState,
    was_active: bool,
    prev_signature: tuple[str, str, str, str] | None,
) -> tuple[bool, bool, tuple[str, str, str, str] | None]:
    """Detect MPD playback activation, play/pause transitions, or track changes for popup display."""
    if not state.active or state.playback_status == "Stopped":
        return False, False, None

    sig = (state.playback_status, state.title, state.artist, state.file_path)
    has_displayable = bool(state.title or state.artist or state.file_path)
    should_emit = has_displayable and ((not was_active) or sig != prev_signature)
    return should_emit, True, sig


class MpdService:
    """Connects to MPD and listens via `idle player` without polling loops."""

    def __init__(
        self,
        on_state_changed: Callable[[MpdState], None] | None = None,
        on_meaningful_event: Callable[[MpdState], None] | None = None,
    ):
        self._on_state_changed = on_state_changed
        self._on_meaningful_event = on_meaningful_event
        self._host, self._port, self._password = _resolve_mpd_endpoint()
        self._lock = threading.Lock()
        self._state = MpdState()
        self._stop_event = threading.Event()
        self._idle_sock: socket.socket | None = None
        self._was_active: bool = False
        self._last_sig: tuple[str, str, str, str] | None = None

        self._thread = threading.Thread(target=self._run_loop, name="mpd-idle", daemon=True)
        self._thread.start()

    def _open_socket(self, timeout: float = 2.0) -> socket.socket:
        if self._host.startswith("/"):
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(self._host)
        else:
            sock = socket.create_connection((self._host, self._port), timeout=timeout)
            sock.settimeout(timeout)
        greeting = self._readline(sock)
        if not greeting.startswith("OK MPD"):
            sock.close()
            raise ConnectionError("Invalid MPD greeting")
        if self._password:
            self._command_lines(sock, f"password {self._password}")
        return sock

    @staticmethod
    def _readline(sock: socket.socket) -> str:
        buf = bytearray()
        while True:
            chunk = sock.recv(1)
            if not chunk:
                break
            if chunk == b"\n":
                break
            buf.extend(chunk)
        return buf.decode("utf-8", errors="replace").rstrip("\r")

    @classmethod
    def _command_lines(cls, sock: socket.socket, cmd: str) -> list[str]:
        sock.sendall((cmd + "\n").encode("utf-8"))
        lines: list[str] = []
        while True:
            line = cls._readline(sock)
            if not line or line == "OK" or line.startswith("ACK "):
                break
            lines.append(line)
        return lines

    def _fetch_state(self, sock: socket.socket) -> MpdState:
        status = parse_mpd_kv(self._command_lines(sock, "status"))
        song = parse_mpd_kv(self._command_lines(sock, "currentsong"))
        raw_state = status.get("state", "stop")
        if raw_state not in ("play", "pause") or not song:
            return MpdState(active=False, playback_status="Stopped")

        playback_status = "Playing" if raw_state == "play" else "Paused"
        file_path = song.get("file", "")
        title = song.get("title") or (Path(file_path).stem if file_path else "Unknown track")
        artist = song.get("artist") or song.get("albumartist") or ""

        try:
            elapsed_s = float(status.get("elapsed") or 0.0)
        except ValueError:
            elapsed_s = 0.0
        try:
            duration_s = float(status.get("duration") or song.get("duration") or 0.0)
        except ValueError:
            duration_s = 0.0

        return MpdState(
            active=True,
            playback_status=playback_status,
            title=title,
            artist=artist,
            file_path=file_path,
            artwork_path=find_local_mpd_artwork(file_path),
            length_us=max(0, int(round(duration_s * 1_000_000))),
            position_us=max(0, int(round(elapsed_s * 1_000_000))),
        )

    def _publish_state(self, state: MpdState, *, emit_event: bool) -> None:
        with self._lock:
            self._state = state

        def _dispatch() -> bool:
            if self._stop_event.is_set():
                return False
            if self._on_state_changed is not None:
                self._on_state_changed(state)
            should_emit, now_active, new_sig = detect_mpd_event(
                state=state,
                was_active=self._was_active,
                prev_signature=self._last_sig,
            )
            self._was_active = now_active
            if emit_event and should_emit:
                self._last_sig = new_sig
                if self._on_meaningful_event is not None:
                    self._on_meaningful_event(state)
            elif new_sig is None:
                self._last_sig = None
            elif not emit_event and self._last_sig is None:
                self._last_sig = new_sig
            return False

        GLib.idle_add(_dispatch)

    def _run_loop(self) -> None:
        initial = True
        while not self._stop_event.is_set():
            sock: socket.socket | None = None
            try:
                sock = self._open_socket(timeout=3.0)
                self._idle_sock = sock
                state = self._fetch_state(sock)
                self._publish_state(state, emit_event=not initial)
                initial = False

                while not self._stop_event.is_set():
                    sock.settimeout(None)
                    lines = self._command_lines(sock, "idle player")
                    if self._stop_event.is_set():
                        break
                    if lines:
                        sock.settimeout(3.0)
                        state = self._fetch_state(sock)
                        self._publish_state(state, emit_event=True)
            except Exception:
                self._publish_state(MpdState(), emit_event=False)
                if self._stop_event.wait(3.0):
                    break
            finally:
                self._idle_sock = None
                if sock is not None:
                    try:
                        sock.close()
                    except Exception:
                        pass

    def get_state(self) -> MpdState:
        """Return the latest MPD state snapshot."""
        with self._lock:
            return self._state

    def refresh_position(self) -> MpdState:
        """Query live elapsed time while expanded."""
        if self._stop_event.is_set():
            return self.get_state()
        if not self.get_state().active:
            return self.get_state()
        try:
            with self._open_socket(timeout=0.5) as sock:
                state = self._fetch_state(sock)
                with self._lock:
                    self._state = state
                return state
        except Exception:
            return self.get_state()

    def _send_control(self, cmd: str) -> None:
        try:
            with self._open_socket(timeout=0.8) as sock:
                self._command_lines(sock, cmd)
        except Exception:
            pass

    def play_pause(self) -> None:
        st = self.get_state()
        if st.active:
            self._send_control("pause 1" if st.playback_status == "Playing" else "pause 0")
        else:
            self._send_control("play")

    def previous(self) -> None:
        self._send_control("previous")

    def next(self) -> None:
        self._send_control("next")

    def seek_to_fraction(self, fraction: float) -> None:
        st = self.get_state()
        if not st.active or st.length_us <= 0:
            return
        target_sec = max(0.0, min(1.0, fraction)) * (st.length_us / 1_000_000.0)
        self._send_control(f"seekcur {target_sec:.3f}")

    def shutdown(self) -> None:
        """Stop the MPD idle listener thread cleanly."""
        self._stop_event.set()
        sock = self._idle_sock
        if sock is not None:
            try:
                sock.sendall(b"noidle\n")
            except Exception:
                pass
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass
