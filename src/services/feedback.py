"""Event-driven volume (`pactl subscribe`) and brightness (sysfs + netlink uevent) watchers."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from .audio import PactlAudioBackend

NETLINK_KOBJECT_UEVENT = 15


@dataclass(frozen=True)
class FeedbackState:
    """Normalized volume or brightness feedback state."""

    percentage: int
    muted: bool = False


def pick_backlight_device(backlight_root: Path = Path("/sys/class/backlight")) -> Path | None:
    """Return the preferred available backlight device (`raw` > `platform` > `firmware`), or None."""
    if not backlight_root.is_dir():
        return None
    type_rank = {"raw": 0, "platform": 1, "firmware": 2}
    candidates: list[tuple[int, str, Path]] = []
    for entry in sorted(backlight_root.iterdir()):
        if (entry / "brightness").is_file() and (entry / "max_brightness").is_file():
            dev_type = ""
            type_file = entry / "type"
            if type_file.is_file():
                try:
                    dev_type = type_file.read_text(encoding="utf-8").strip().lower()
                except Exception:
                    dev_type = ""
            candidates.append((type_rank.get(dev_type, 3), entry.name, entry))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[0][2]


def read_backlight_percentage(device_dir: Path) -> int | None:
    """Read backlight brightness as an integer percentage 0..100."""
    try:
        cur = int((device_dir / "brightness").read_text(encoding="utf-8").strip())
        maximum = int((device_dir / "max_brightness").read_text(encoding="utf-8").strip())
        if maximum <= 0:
            return None
        return max(0, min(100, round((cur / maximum) * 100)))
    except Exception:
        return None


def _set_backlight_via_logind(device_name: str, raw: int) -> bool:
    """Set backlight brightness via systemd-logind D-Bus for unprivileged sessions."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        bus.call_sync(
            "org.freedesktop.login1",
            "/org/freedesktop/login1/session/auto",
            "org.freedesktop.login1.Session",
            "SetBrightness",
            GLib.Variant("(ssu)", ("backlight", device_name, max(0, int(raw)))),
            None,
            Gio.DBusCallFlags.NONE,
            500,
            None,
        )
        return True
    except Exception:
        return False


def _set_backlight_via_cli(device_name: str, clamped_pct: int) -> bool:
    """Fallback to `brightnessctl` if available when sysfs and logind are unavailable."""
    bctl = shutil.which("brightnessctl")
    if not bctl:
        return False
    try:
        proc = subprocess.run(
            [bctl, "-d", device_name, "set", f"{clamped_pct}%"],
            capture_output=True,
            timeout=0.5,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def write_backlight_percentage(device_dir: Path, percentage: int) -> bool:
    """Write backlight brightness percentage (0..100) via sysfs, logind, or brightnessctl."""
    try:
        maximum = int((device_dir / "max_brightness").read_text(encoding="utf-8").strip())
        if maximum <= 0:
            return False
        clamped = max(0, min(100, int(round(percentage))))
        raw = max(0, min(maximum, round((clamped / 100.0) * maximum)))
        try:
            (device_dir / "brightness").write_text(f"{raw}\n", encoding="utf-8")
            return True
        except OSError:
            if _set_backlight_via_logind(device_dir.name, raw):
                return True
            return _set_backlight_via_cli(device_dir.name, clamped)
    except Exception:
        return False


class FeedbackWatcher:
    """Listens to PipeWire/PulseAudio volume events and sysfs/udev backlight + power_supply events."""

    def __init__(
        self,
        *,
        on_volume: Callable[[FeedbackState], None] | None = None,
        on_brightness: Callable[[FeedbackState], None] | None = None,
        on_power_supply: Callable[[], None] | None = None,
    ):
        self._on_volume = on_volume
        self._on_brightness = on_brightness
        self._on_power_supply = on_power_supply

        self._audio: PactlAudioBackend | None = None
        self._audio_sub_id: int | None = None
        self._arm_timer_id: int | None = None
        self._last_volume: tuple[int, bool] | None = None
        self._audio_armed = False

        self._backlight_dir = pick_backlight_device()
        self._last_brightness: int | None = (
            read_backlight_percentage(self._backlight_dir) if self._backlight_dir else None
        )
        self._file_monitor: Gio.FileMonitor | None = None
        self._file_sig: int | None = None

        self._uevent_sock: socket.socket | None = None
        self._uevent_watch_id: int | None = None

        self._init_audio()
        self._init_backlight_monitor()
        self._init_uevent_socket()

    @property
    def audio_service(self) -> PactlAudioBackend | None:
        """Return the shared `PactlAudioBackend` instance if initialized."""
        return self._audio

    @property
    def has_backlight(self) -> bool:
        return self._backlight_dir is not None

    def get_brightness(self) -> int | None:
        if self._backlight_dir is None:
            return None
        pct = read_backlight_percentage(self._backlight_dir)
        if pct is not None:
            self._last_brightness = pct
        return self._last_brightness

    def set_brightness(self, percentage: int) -> bool:
        if self._backlight_dir is None:
            return False
        clamped = max(0, min(100, int(round(percentage))))
        ok = write_backlight_percentage(self._backlight_dir, clamped)
        if ok:
            actual = read_backlight_percentage(self._backlight_dir)
            self._last_brightness = clamped if actual is None else actual
        return ok

    def get_volume(self) -> tuple[int, bool] | None:
        if self._audio is None:
            return self._last_volume
        st = self._audio.get_speaker_state()
        if st is not None:
            self._last_volume = st
        return self._last_volume

    def set_volume(self, percentage: int | float) -> bool:
        if self._audio is None:
            return False
        clamped = max(0, min(150, int(round(float(percentage)))))
        ok = self._audio.set_speaker_volume(clamped)
        if ok:
            cur_muted = self._last_volume[1] if self._last_volume is not None else False
            self._last_volume = (clamped, cur_muted)
        return ok

    def toggle_mute(self) -> bool:
        if self._audio is None:
            return False
        ok = self._audio.toggle_speaker_mute()
        if ok:
            st = self._audio.get_speaker_state()
            if st is not None:
                self._last_volume = st
        return ok

    def _init_audio(self) -> None:
        try:
            self._audio = PactlAudioBackend(start_stream=True)
            self._audio_sub_id = self._audio.subscribe_speaker(self._on_speaker_changed)
            self._arm_timer_id = GLib.timeout_add(300, self._arm_audio)
        except Exception:
            self._audio = None

    def _arm_audio(self) -> bool:
        self._arm_timer_id = None
        if self._audio is not None:
            st = self._audio.get_speaker_state()
            if st is not None:
                self._last_volume = st
        self._audio_armed = True
        return False

    def _on_speaker_changed(self, pct: int, muted: bool) -> None:
        current = (max(0, min(150, int(pct))), bool(muted))
        if not self._audio_armed:
            self._last_volume = current
            return
        if current == self._last_volume:
            return
        self._last_volume = current
        if self._on_volume is not None:
            self._on_volume(FeedbackState(percentage=current[0], muted=current[1]))

    def _init_backlight_monitor(self) -> None:
        if self._backlight_dir is None:
            return
        try:
            bfile = Gio.File.new_for_path(str(self._backlight_dir / "brightness"))
            self._file_monitor = bfile.monitor_file(Gio.FileMonitorFlags.NONE, None)
            self._file_sig = self._file_monitor.connect(
                "changed", lambda *_: self._check_brightness()
            )
        except Exception:
            self._file_monitor = None

    def _init_uevent_socket(self) -> None:
        try:
            sock = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_KOBJECT_UEVENT)
            sock.setblocking(False)
            sock.bind((os.getpid(), 1))
            self._uevent_sock = sock
            self._uevent_watch_id = GLib.io_add_watch(
                sock.fileno(),
                GLib.IOCondition.IN,
                self._on_uevent_ready,
            )
        except Exception:
            self._uevent_sock = None

    def _on_uevent_ready(self, _fd: int, _cond: GLib.IOCondition) -> bool:
        if self._uevent_sock is None:
            return False
        try:
            raw = self._uevent_sock.recv(8192)
        except BlockingIOError:
            return True
        except Exception:
            return False

        text = raw.decode("utf-8", errors="ignore")
        if "SUBSYSTEM=backlight" in text:
            self._check_brightness()
        if "SUBSYSTEM=power_supply" in text and self._on_power_supply is not None:
            self._on_power_supply()
        return True

    def _check_brightness(self) -> None:
        if self._backlight_dir is None:
            return
        pct = read_backlight_percentage(self._backlight_dir)
        if pct is None or pct == self._last_brightness:
            return
        self._last_brightness = pct
        if self._on_brightness is not None:
            self._on_brightness(FeedbackState(percentage=pct, muted=False))

    def shutdown(self) -> None:
        """Disconnect audio signals, file monitors, and netlink watches."""
        if self._arm_timer_id is not None:
            try:
                GLib.source_remove(self._arm_timer_id)
            except Exception:
                pass
            self._arm_timer_id = None

        if self._audio is not None:
            if self._audio_sub_id is not None:
                try:
                    self._audio.unsubscribe(self._audio_sub_id)
                except Exception:
                    pass
                self._audio_sub_id = None
            self._audio.shutdown()
            self._audio = None

        if self._file_monitor is not None:
            if self._file_sig is not None:
                try:
                    self._file_monitor.disconnect(self._file_sig)
                except Exception:
                    pass
                self._file_sig = None
            try:
                self._file_monitor.cancel()
            except Exception:
                pass
            self._file_monitor = None

        if self._uevent_watch_id is not None:
            try:
                GLib.source_remove(self._uevent_watch_id)
            except Exception:
                pass
            self._uevent_watch_id = None

        if self._uevent_sock is not None:
            try:
                self._uevent_sock.close()
            except Exception:
                pass
            self._uevent_sock = None
