"""Event-driven volume (Fabric Audio/Cvc) and brightness (sysfs + netlink uevent) watchers."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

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

        self._audio = None
        self._audio_sig: int | None = None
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
    def audio_service(self):
        """Return the shared Fabric Audio service instance if initialized."""
        return self._audio

    def _init_audio(self) -> None:
        try:
            from fabric.audio.service import Audio

            self._audio = Audio()
            self._audio_sig = self._audio.connect("speaker-changed", self._on_speaker_changed)
            # Arm after initial stream discovery settles so startup stays hidden.
            self._arm_timer_id = GLib.timeout_add(800, self._arm_audio)
        except Exception:
            self._audio = None

    def _arm_audio(self) -> bool:
        self._arm_timer_id = None
        if self._audio is not None and self._audio.speaker is not None:
            spk = self._audio.speaker
            self._last_volume = (max(0, min(150, round(spk.volume))), bool(spk.muted))
        self._audio_armed = True
        return False

    def _on_speaker_changed(self, *_args) -> None:
        if self._audio is None or self._audio.speaker is None:
            return
        spk = self._audio.speaker
        pct = max(0, min(150, round(float(spk.volume))))
        muted = bool(spk.muted)
        current = (pct, muted)
        if not self._audio_armed:
            self._last_volume = current
            return
        if current == self._last_volume:
            return
        self._last_volume = current
        if self._on_volume is not None:
            self._on_volume(FeedbackState(percentage=pct, muted=muted))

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

        if self._audio is not None and self._audio_sig is not None:
            try:
                self._audio.disconnect(self._audio_sig)
            except Exception:
                pass
            self._audio_sig = None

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
