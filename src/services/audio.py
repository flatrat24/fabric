"""Active PipeWire/PulseAudio application output streams and volume service via `pactl`."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Any, Callable

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib


_PCT_RE = re.compile(r"(\d+)\s*%")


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


def parse_pactl_volume(stdout: str) -> int | None:
    """Parse average volume percentage (0..150) from `pactl get-sink-volume` output."""
    text = (stdout or "").strip()
    if not text:
        return None
    if text.startswith("{") or text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                vols = data.get("volume") or data
                if isinstance(vols, dict):
                    pcts = []
                    for ch in vols.values():
                        if isinstance(ch, dict):
                            m = _PCT_RE.search(str(ch.get("value_percent") or ""))
                            if m:
                                pcts.append(int(m.group(1)))
                    if pcts:
                        return max(0, min(150, round(sum(pcts) / len(pcts))))
        except Exception:
            pass
    matches = _PCT_RE.findall(text)
    if not matches:
        return None
    vals = [int(m) for m in matches]
    return max(0, min(150, round(sum(vals) / len(vals))))


def parse_pactl_mute(stdout: str) -> bool | None:
    """Parse mute boolean from `pactl get-sink-mute` output."""
    text = (stdout or "").strip().lower()
    if not text:
        return None
    if text.startswith("{"):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and "mute" in data:
                return bool(data["mute"])
        except Exception:
            pass
    if "yes" in text or "true" in text:
        return True
    if "no" in text or "false" in text:
        return False
    return None


def parse_pactl_sink_inputs(
    raw_json: str,
    *,
    running_serials: set[int] | None = None,
) -> tuple[AudioOutputStream, ...]:
    """Parse `pactl -f json list sink-inputs` into sorted `AudioOutputStream` tuples."""
    text = (raw_json or "").strip()
    if not text:
        return ()
    try:
        entries = json.loads(text)
    except Exception:
        return ()
    if not isinstance(entries, list):
        return ()

    items: list[AudioOutputStream] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        props = entry.get("properties")
        if not isinstance(props, dict):
            props = {}
        if str(props.get("media.role") or "").strip().lower() == "event":
            continue

        try:
            stream_id = int(entry.get("index", 0))
        except (TypeError, ValueError):
            continue

        name = str(props.get("application.name") or props.get("node.name") or "").strip()
        description = str(props.get("media.name") or props.get("media.title") or "").strip()
        app_id = str(
            props.get("application.id") or props.get("application.process.binary") or ""
        ).strip()
        icon_name = str(props.get("application.icon_name") or "").strip()

        pcts: list[int] = []
        raw_vol = entry.get("volume")
        if isinstance(raw_vol, dict):
            for ch in raw_vol.values():
                if isinstance(ch, dict):
                    m = _PCT_RE.search(str(ch.get("value_percent") or ""))
                    if m:
                        pcts.append(int(m.group(1)))
        vol = max(0, min(150, round(sum(pcts) / len(pcts)))) if pcts else 100
        muted = bool(entry.get("mute", False))

        serial: int | None = None
        if props.get("object.serial") is not None:
            try:
                serial = int(props["object.serial"])
            except (TypeError, ValueError):
                serial = None

        if running_serials is not None and serial is not None:
            running = serial in running_serials
        else:
            running = not bool(entry.get("corked", False))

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

    items.sort(key=lambda item: (item.name.lower(), item.stream_id))
    return tuple(items)


class PactlAudioBackend:
    """Lightweight event-driven PipeWire/PulseAudio backend via `pactl` and `pactl subscribe`."""

    def __init__(self, *, start_stream: bool = True):
        self._pactl = shutil.which("pactl")
        self._speaker_subs: dict[int, Callable[[int, bool], None]] = {}
        self._stream_subs: dict[int, Callable[[], None]] = {}
        self._next_sub_id = 1

        self._proc: subprocess.Popen[str] | None = None
        self._thread: threading.Thread | None = None
        self._stop = False
        self._stop_event = threading.Event()
        self._idle_lock = threading.RLock()
        self._speaker_idle_id: int | None = None
        self._speaker_pending = False
        self._speaker_gen = 0
        self._streams_idle_id: int | None = None
        self._streams_pending = False
        self._streams_gen = 0

        if start_stream and self._pactl is not None:
            self._start_subscribe()

    @staticmethod
    def _pactl_env() -> dict[str, str]:
        env = dict(os.environ)
        env["LC_ALL"] = "C"
        return env

    @property
    def available(self) -> bool:
        return self._pactl is not None

    def subscribe_speaker(self, callback: Callable[[int, bool], None]) -> int:
        sid = self._next_sub_id
        self._next_sub_id += 1
        self._speaker_subs[sid] = callback
        return sid

    def subscribe_streams(self, callback: Callable[[], None]) -> int:
        sid = self._next_sub_id
        self._next_sub_id += 1
        self._stream_subs[sid] = callback
        return sid

    def unsubscribe(self, sub_id: int) -> None:
        self._speaker_subs.pop(sub_id, None)
        self._stream_subs.pop(sub_id, None)

    def _run_pactl(self, args: list[str], *, timeout: float = 0.5) -> str | None:
        if self._pactl is None:
            return None
        try:
            proc = subprocess.run(
                [self._pactl, *args],
                capture_output=True,
                text=True,
                env=self._pactl_env(),
                timeout=timeout,
                check=False,
            )
            if proc.returncode != 0:
                return None
            return proc.stdout
        except Exception:
            return None

    def get_speaker_state(self) -> tuple[int, bool] | None:
        """Query default sink volume percentage (0..150) and mute state."""
        vol_out = self._run_pactl(["get-sink-volume", "@DEFAULT_SINK@"])
        mute_out = self._run_pactl(["get-sink-mute", "@DEFAULT_SINK@"])
        vol = parse_pactl_volume(vol_out or "")
        muted = parse_pactl_mute(mute_out or "")
        if vol is None and muted is None:
            return None
        return (0 if vol is None else vol, bool(muted))

    def set_speaker_volume(self, percentage: float) -> bool:
        """Set default sink volume percentage (0..150)."""
        clamped = max(0, min(150, int(round(float(percentage)))))
        ok = self._run_pactl(["set-sink-volume", "@DEFAULT_SINK@", f"{clamped}%"]) is not None
        if ok:
            self._schedule_speaker_notify()
        return ok

    def toggle_speaker_mute(self) -> bool:
        """Toggle mute state on the default audio output sink."""
        ok = self._run_pactl(["set-sink-mute", "@DEFAULT_SINK@", "toggle"]) is not None
        if ok:
            self._schedule_speaker_notify()
        return ok

    def list_sink_inputs(
        self,
        *,
        running_serials: set[int] | None = None,
    ) -> tuple[AudioOutputStream, ...]:
        """Query active sink-inputs via `pactl -f json list sink-inputs`."""
        raw = self._run_pactl(["-f", "json", "list", "sink-inputs"])
        if raw is None:
            return ()
        return parse_pactl_sink_inputs(raw, running_serials=running_serials)

    def toggle_sink_input_mute(self, stream_id: int) -> bool:
        """Toggle mute state on a PulseAudio/PipeWire sink-input."""
        ok = self._run_pactl(["set-sink-input-mute", str(int(stream_id)), "toggle"]) is not None
        if ok:
            self._schedule_streams_notify()
        return ok

    def set_sink_input_volume(self, stream_id: int, percentage: float) -> bool:
        """Set volume percentage (0..150) on a PulseAudio/PipeWire sink-input."""
        clamped = max(0, min(150, int(round(float(percentage)))))
        ok = self._run_pactl(["set-sink-input-volume", str(int(stream_id)), f"{clamped}%"]) is not None
        if ok:
            self._schedule_streams_notify()
        return ok

    def _start_subscribe(self) -> None:
        if self._pactl is None or self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._subscribe_loop,
            name="fabric-pactl-subscribe",
            daemon=True,
        )
        self._thread.start()

    def _subscribe_loop(self) -> None:
        backoff_s = 0.5
        had_failure = False
        while not self._stop and self._pactl is not None:
            saw_event = False
            proc: subprocess.Popen[str] | None = None
            try:
                proc = subprocess.Popen(
                    [self._pactl, "subscribe"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=self._pactl_env(),
                    text=True,
                    bufsize=1,
                )
                self._proc = proc
                if proc.stdout is not None:
                    for line in proc.stdout:
                        if self._stop:
                            break
                        if not saw_event:
                            saw_event = True
                            backoff_s = 0.5
                            if had_failure:
                                had_failure = False
                                self._schedule_speaker_notify()
                                self._schedule_streams_notify()
                        lower = line.lower()
                        if " on sink " in lower or " on server " in lower:
                            self._schedule_speaker_notify()
                        if " on sink-input " in lower or " on server " in lower:
                            self._schedule_streams_notify()
            except Exception:
                pass
            finally:
                if proc is not None:
                    try:
                        if proc.poll() is None:
                            proc.terminate()
                        proc.wait(timeout=0.3)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    if proc.stdout is not None:
                        try:
                            proc.stdout.close()
                        except Exception:
                            pass
                if self._proc is proc:
                    self._proc = None

            if self._stop:
                break
            had_failure = True
            self._stop_event.wait(backoff_s)
            backoff_s = min(5.0, backoff_s * 2.0)

    def _schedule_speaker_notify(self) -> None:
        with self._idle_lock:
            if self._stop or not self._speaker_subs or self._speaker_pending:
                return
            self._speaker_pending = True
            self._speaker_gen += 1
            gen = self._speaker_gen
            sid = GLib.idle_add(self._emit_speaker_notify, gen)
            if self._speaker_pending and self._speaker_gen == gen:
                self._speaker_idle_id = sid

    def _emit_speaker_notify(self, _gen: int | None = None) -> bool:
        with self._idle_lock:
            self._speaker_pending = False
            self._speaker_idle_id = None
        if self._stop:
            return False
        st = self.get_speaker_state()
        if st is not None:
            pct, muted = st
            for cb in list(self._speaker_subs.values()):
                try:
                    cb(pct, muted)
                except Exception:
                    pass
        return False

    def _schedule_streams_notify(self) -> None:
        with self._idle_lock:
            if self._stop or not self._stream_subs or self._streams_pending:
                return
            self._streams_pending = True
            self._streams_gen += 1
            gen = self._streams_gen
            sid = GLib.idle_add(self._emit_streams_notify, gen)
            if self._streams_pending and self._streams_gen == gen:
                self._streams_idle_id = sid

    def _emit_streams_notify(self, _gen: int | None = None) -> bool:
        with self._idle_lock:
            self._streams_pending = False
            self._streams_idle_id = None
        if self._stop:
            return False
        for cb in list(self._stream_subs.values()):
            try:
                cb()
            except Exception:
                pass
        return False

    def shutdown(self) -> None:
        """Stop `pactl subscribe` background watcher cleanly."""
        self._stop = True
        self._stop_event.set()
        with self._idle_lock:
            idle_ids = (self._speaker_idle_id, self._streams_idle_id)
            self._speaker_idle_id = None
            self._speaker_pending = False
            self._streams_idle_id = None
            self._streams_pending = False
        for sid in idle_ids:
            if sid is not None:
                try:
                    GLib.source_remove(sid)
                except Exception:
                    pass
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=0.3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
        self._speaker_subs.clear()
        self._stream_subs.clear()


class AudioOutputsService:
    """Tracks all active application audio output streams via `PactlAudioBackend`."""

    def __init__(
        self,
        *,
        audio: PactlAudioBackend | None = None,
        on_change: Callable[[tuple[AudioOutputStream, ...]], None] | None = None,
    ):
        self._owns_audio = audio is None
        self._audio = audio if audio is not None else PactlAudioBackend(start_stream=True)
        self._on_change = on_change
        self._sub_id: int | None = None
        self._snapshot: tuple[AudioOutputStream, ...] = ()
        self._notify_idle_id: int | None = None

        if self._audio is not None:
            self._bind_audio()

    def _bind_audio(self) -> None:
        if isinstance(self._audio, PactlAudioBackend):
            self._sub_id = self._audio.subscribe_streams(self._schedule_refresh)
        self._refresh_now()

    def _schedule_refresh(self) -> None:
        if self._notify_idle_id is not None:
            return
        self._notify_idle_id = GLib.idle_add(self._on_idle_refresh)

    def _on_idle_refresh(self) -> bool:
        self._notify_idle_id = None
        self._refresh_now()
        return False

    def _refresh_now(self) -> None:
        if self._audio is None or not isinstance(self._audio, PactlAudioBackend):
            return
        running_serials = query_running_pipewire_serials()
        new_snap = self._audio.list_sink_inputs(running_serials=running_serials)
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
        if isinstance(self._audio, PactlAudioBackend):
            self._audio.toggle_sink_input_mute(stream_id)
            self._schedule_refresh()

    def set_volume(self, stream_id: int, percentage: float) -> None:
        """Set volume percentage (0..150) on a specific application audio output stream."""
        if isinstance(self._audio, PactlAudioBackend):
            self._audio.set_sink_input_volume(stream_id, percentage)
            self._schedule_refresh()

    def shutdown(self) -> None:
        """Unsubscribe from backend events cleanly."""
        if self._notify_idle_id is not None:
            try:
                GLib.source_remove(self._notify_idle_id)
            except Exception:
                pass
            self._notify_idle_id = None
        if self._audio is not None and self._sub_id is not None:
            try:
                self._audio.unsubscribe(self._sub_id)
            except Exception:
                pass
            self._sub_id = None
        if self._owns_audio and isinstance(self._audio, PactlAudioBackend):
            self._audio.shutdown()
