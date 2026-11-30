"""Active PipeWire/PulseAudio application output streams service."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib


@dataclass(frozen=True)
class AudioOutputStream:
    """Immutable snapshot of a single active application audio output stream."""

    stream_id: int
    name: str
    description: str
    application_id: str
    icon_name: str
    volume: int
    muted: bool
    is_running: bool

    @property
    def display_title(self) -> str:
        """Primary label for the stream (video/track description or application name)."""
        return self.description or self.name or f"Audio {self.stream_id}"

    @property
    def display_app(self) -> str:
        """Secondary application label when distinct from the display title."""
        if self.name and self.description and self.name.lower() != self.description.lower():
            return self.name
        return self.application_id or ""


def query_running_pipewire_serials() -> set[int] | None:
    """Return PipeWire `object.serial` IDs for actively running output streams, or None if unavailable."""
    pw_dump = shutil.which("pw-dump")
    if not pw_dump:
        return None
    try:
        proc = subprocess.run(
            [pw_dump],
            capture_output=True,
            text=True,
            timeout=0.35,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        nodes = json.loads(proc.stdout)
    except Exception:
        return None

    running: set[int] = set()
    for obj in nodes:
        if not isinstance(obj, dict):
            continue
        info = obj.get("info")
        if not isinstance(info, dict):
            continue
        props = info.get("props")
        if not isinstance(props, dict):
            continue
        if props.get("media.class") != "Stream/Output/Audio":
            continue
        if str(info.get("state") or "").lower() != "running":
            continue
        serial = props.get("object.serial")
        if serial is not None:
            try:
                running.add(int(serial))
            except (TypeError, ValueError):
                pass
    return running


def normalize_audio_streams(
    raw_streams: list[Any],
    *,
    running_serials: set[int] | None = None,
) -> tuple[AudioOutputStream, ...]:
    """Convert raw AudioStream objects into a deterministically ordered tuple, filtering events."""
    items: list[AudioOutputStream] = []
    for st in raw_streams:
        try:
            raw_mixer = getattr(st, "stream", None)
            if raw_mixer is not None and hasattr(raw_mixer, "is_event_stream"):
                if raw_mixer.is_event_stream():
                    continue
            stream_id = int(getattr(st, "id", 0))
            name = str(getattr(st, "name", "") or "").strip()
            description = str(getattr(st, "description", "") or "").strip()
            app_id = str(getattr(st, "application_id", "") or "").strip()
            icon_name = str(getattr(st, "icon_name", "") or "").strip()
            vol = max(0, min(150, round(float(getattr(st, "volume", 0.0) or 0.0))))
            muted = bool(getattr(st, "muted", False))
            mixer_index: int | None = None
            if raw_mixer is not None and hasattr(raw_mixer, "get_index"):
                try:
                    mixer_index = int(raw_mixer.get_index())
                except Exception:
                    mixer_index = None
            if running_serials is not None and mixer_index is not None:
                running = mixer_index in running_serials
            else:
                running = bool(
                    raw_mixer.is_running()
                    if raw_mixer is not None and hasattr(raw_mixer, "is_running")
                    else False
                )
            items.append(
                AudioOutputStream(
                    stream_id=stream_id,
                    name=name,
                    description=description,
                    application_id=app_id,
                    icon_name=icon_name,
                    volume=vol,
                    muted=muted,
                    is_running=running,
                )
            )
        except Exception:
            continue

    items.sort(key=lambda item: (item.name.lower(), item.stream_id))
    return tuple(items)


def find_matching_audio_stream(
    streams: tuple[AudioOutputStream, ...],
    *,
    is_mpd: bool = False,
    app_name: str = "",
    desktop_entry: str = "",
    bus_name: str = "",
    title: str = "",
) -> AudioOutputStream | None:
    """Find the PipeWire/PulseAudio stream corresponding to an MPD or MPRIS player."""
    if not streams:
        return None
    if is_mpd:
        for st in streams:
            if st.name.lower() == "music player daemon" or st.icon_name.lower() == "mpd":
                return st
        return None

    candidates: list[str] = []
    for raw in (desktop_entry, app_name):
        cleaned = (raw or "").strip().lower()
        if cleaned:
            candidates.append(cleaned)
    if bus_name:
        short = bus_name.removeprefix("org.mpris.MediaPlayer2.").split(".")[0].strip().lower()
        if short:
            candidates.append(short)
    for token in (app_name or "").replace("-", " ").split():
        if len(token) >= 3:
            candidates.append(token.lower())

    matches: list[AudioOutputStream] = []
    for st in streams:
        hay = " ".join((st.name, st.application_id, st.icon_name)).lower()
        if any(cand in hay for cand in candidates):
            matches.append(st)

    if not matches:
        return None

    title_l = (title or "").strip().lower()
    if title_l:
        for st in matches:
            desc_l = st.description.lower()
            if desc_l and (title_l in desc_l or desc_l in title_l):
                return st
    return matches[0]


class AudioOutputsService:
    """Tracks all active application audio output streams from Fabric's Audio service."""

    def __init__(
        self,
        *,
        audio: Any | None = None,
        on_change: Callable[[tuple[AudioOutputStream, ...]], None] | None = None,
    ):
        self._audio = audio
        self._on_change = on_change
        self._audio_sigs: list[int] = []
        self._stream_sigs: dict[int, tuple[Any, int]] = {}
        self._streams_by_id: dict[int, Any] = {}
        self._snapshot: tuple[AudioOutputStream, ...] = ()
        self._notify_idle_id: int | None = None

        if self._audio is not None:
            self._bind_audio()

    def _bind_audio(self) -> None:
        for sig in ("stream-added", "stream-removed", "changed"):
            try:
                sid = self._audio.connect(sig, lambda *_: self._schedule_refresh())
                self._audio_sigs.append(sid)
            except Exception:
                pass
        self._refresh_now()

    def _schedule_refresh(self) -> None:
        if self._notify_idle_id is not None:
            return
        self._notify_idle_id = GLib.idle_add(self._on_idle_refresh)

    def _on_idle_refresh(self) -> bool:
        self._notify_idle_id = None
        self._refresh_now()
        return False

    def _sync_stream_signals(self, raw_apps: list[Any]) -> None:
        active_ids: set[int] = set()
        for st in raw_apps:
            try:
                sid = int(st.id)
            except Exception:
                continue
            active_ids.add(sid)
            self._streams_by_id[sid] = st
            if sid not in self._stream_sigs:
                try:
                    sig_id = st.connect("changed", lambda *_: self._schedule_refresh())
                    self._stream_sigs[sid] = (st, sig_id)
                except Exception:
                    pass

        for stale_id in list(self._stream_sigs):
            if stale_id not in active_ids:
                st_obj, sig_id = self._stream_sigs.pop(stale_id)
                self._streams_by_id.pop(stale_id, None)
                try:
                    st_obj.disconnect(sig_id)
                except Exception:
                    pass

    def _refresh_now(self) -> None:
        if self._audio is None:
            return
        try:
            raw_apps = list(self._audio.applications or [])
        except Exception:
            raw_apps = []
        self._sync_stream_signals(raw_apps)
        running_serials = query_running_pipewire_serials() if raw_apps else None
        new_snap = normalize_audio_streams(raw_apps, running_serials=running_serials)
        if new_snap != self._snapshot:
            prev_active = tuple(s for s in self._snapshot if s.is_running)
            next_active = tuple(s for s in new_snap if s.is_running)
            self._snapshot = new_snap
            if next_active != prev_active and self._on_change is not None:
                self._on_change(next_active)

    def refresh_active(self) -> None:
        """Refresh active running stream state (used when visible or on player changes)."""
        self._refresh_now()

    def get_all_streams(self) -> tuple[AudioOutputStream, ...]:
        """Return all non-event application streams (including paused/idle ones for player volume matching)."""
        return self._snapshot

    def get_streams(self) -> tuple[AudioOutputStream, ...]:
        """Return only actively running application audio output streams."""
        return tuple(s for s in self._snapshot if s.is_running)

    def toggle_mute(self, stream_id: int) -> None:
        """Toggle mute state on a specific application audio output stream."""
        st = self._streams_by_id.get(stream_id)
        if st is None:
            return
        try:
            st.muted = not bool(st.muted)
            self._schedule_refresh()
        except Exception:
            pass

    def set_volume(self, stream_id: int, percentage: float) -> None:
        """Set volume percentage (0..150) on a specific application audio output stream."""
        st = self._streams_by_id.get(stream_id)
        if st is None:
            return
        try:
            st.volume = max(0.0, min(150.0, float(percentage)))
            self._schedule_refresh()
        except Exception:
            pass

    def shutdown(self) -> None:
        """Disconnect signal handlers cleanly."""
        if self._notify_idle_id is not None:
            try:
                GLib.source_remove(self._notify_idle_id)
            except Exception:
                pass
            self._notify_idle_id = None
        if self._audio is not None:
            for sid in self._audio_sigs:
                try:
                    self._audio.disconnect(sid)
                except Exception:
                    pass
        self._audio_sigs.clear()
        for st_obj, sig_id in list(self._stream_sigs.values()):
            try:
                st_obj.disconnect(sig_id)
            except Exception:
                pass
        self._stream_sigs.clear()
        self._streams_by_id.clear()
