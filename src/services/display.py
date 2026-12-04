"""Niri display output metadata and `wl-screenrec` screen recording service."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib

from ..config import (
    DEFAULT_RECORDING_EXTENSION,
    DEFAULT_RECORDING_FILENAME_FORMAT,
    RecordingConfig,
)
from .niri import NiriIntegration


@dataclass(frozen=True)
class OutputInfo:
    """Normalized display output metadata parsed from Niri `Outputs`."""

    name: str
    make: str = ""
    model: str = ""
    width: int = 0
    height: int = 0
    refresh_hz: float = 0.0
    scale: float = 1.0
    transform: str = "Normal"
    vrr_enabled: bool = False
    is_focused: bool = False


@dataclass(frozen=True)
class DisplaySnapshot:
    """Immutable snapshot of connected displays and screen recording state."""

    outputs: tuple[OutputInfo, ...]
    recording: bool
    recording_path: str | None
    recording_elapsed_s: int
    recorder_available: bool
    error: str | None = None
    countdown_s: int = 0
    finished_recording_path: str | None = None
    recording_output: str | None = None
    finished_recording_output: str | None = None


def parse_niri_outputs(raw_outputs: Any, *, focused_output: str | None = None) -> tuple[OutputInfo, ...]:
    """Parse Niri `Outputs` JSON payload into sorted `OutputInfo` entries."""
    if not isinstance(raw_outputs, dict):
        return ()
    if "Outputs" in raw_outputs and isinstance(raw_outputs["Outputs"], dict):
        raw_outputs = raw_outputs["Outputs"]

    items: list[OutputInfo] = []
    for key, val in raw_outputs.items():
        if not isinstance(val, dict):
            continue
        name = str(val.get("name") or key)
        make = str(val.get("make") or "").strip()
        model = str(val.get("model") or "").strip()

        width = 0
        height = 0
        refresh_hz = 0.0
        modes = val.get("modes")
        cur_idx = val.get("current_mode")
        if isinstance(modes, list) and isinstance(cur_idx, int) and 0 <= cur_idx < len(modes):
            mode = modes[cur_idx]
            if isinstance(mode, dict):
                width = int(mode.get("width") or 0)
                height = int(mode.get("height") or 0)
                rf_mhz = mode.get("refresh_rate")
                if isinstance(rf_mhz, (int, float)) and rf_mhz > 0:
                    refresh_hz = float(rf_mhz) / 1000.0

        logical = val.get("logical") if isinstance(val.get("logical"), dict) else {}
        if width <= 0 and isinstance(logical.get("width"), (int, float)):
            width = int(logical["width"])
        if height <= 0 and isinstance(logical.get("height"), (int, float)):
            height = int(logical["height"])
        scale = float(logical.get("scale") or 1.0)
        transform = str(logical.get("transform") or "Normal")
        vrr_enabled = bool(val.get("vrr_enabled", False))

        items.append(
            OutputInfo(
                name=name,
                make=make,
                model=model,
                width=width,
                height=height,
                refresh_hz=refresh_hz,
                scale=scale,
                transform=transform,
                vrr_enabled=vrr_enabled,
                is_focused=(focused_output == name),
            )
        )
    items.sort(key=lambda o: (not o.is_focused, o.name.lower()))
    return tuple(items)


_XDG_DOWNLOAD_LINE_RE = re.compile(r'^\s*XDG_DOWNLOAD_DIR\s*=\s*(.+?)\s*$')


def _expand_xdg_path(raw: str) -> Path:
    val = raw.strip()
    if (len(val) >= 2 and val[0] == val[-1] == '"') or (len(val) >= 2 and val[0] == val[-1] == "'"):
        val = val[1:-1]
    val = val.replace("$HOME", str(Path.home()))
    val = os.path.expandvars(val)
    return Path(val).expanduser()


def resolve_recordings_dir(configured_dir: str | None = None) -> Path:
    """Resolve the destination directory for screen recordings (defaults to XDG_DOWNLOAD_DIR)."""
    if configured_dir and configured_dir.strip():
        return _expand_xdg_path(configured_dir)

    if xdg_env := os.environ.get("XDG_DOWNLOAD_DIR"):
        if xdg_env.strip():
            return _expand_xdg_path(xdg_env)

    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    user_dirs = xdg_config / "user-dirs.dirs"
    if user_dirs.is_file():
        try:
            for line in user_dirs.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lstrip().startswith("#"):
                    continue
                m = _XDG_DOWNLOAD_LINE_RE.match(line)
                if m:
                    return _expand_xdg_path(m.group(1))
        except Exception:
            pass

    return Path.home() / "Downloads"


def _default_recordings_dir() -> Path:
    return resolve_recordings_dir(None)


def format_recording_filename(
    filename_format: str = DEFAULT_RECORDING_FILENAME_FORMAT,
    extension: str = DEFAULT_RECORDING_EXTENSION,
    *,
    now: float | None = None,
) -> str:
    """Format screen recording filename `<name>.<extension>` using strftime templates."""
    ext = (extension or DEFAULT_RECORDING_EXTENSION).strip().lstrip(".") or DEFAULT_RECORDING_EXTENSION
    tpl = (filename_format or DEFAULT_RECORDING_FILENAME_FORMAT).strip() or DEFAULT_RECORDING_FILENAME_FORMAT
    local_tm = time.localtime(now if now is not None else time.time())
    try:
        stem = time.strftime(tpl, local_tm)
    except Exception:
        stem = time.strftime(DEFAULT_RECORDING_FILENAME_FORMAT, local_tm)
    stem = stem.replace("/", "-").strip() or "Recording"
    suffix = f".{ext}"
    if stem.lower().endswith(suffix.lower()):
        return stem
    return f"{stem}{suffix}"


def open_path_with_program(command: str, target: str | Path) -> bool:
    """Launch `command` with `target` path asynchronously."""
    parts = shlex.split((command or "").strip()) or ["xdg-open"]
    try:
        subprocess.Popen(
            [*parts, str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


class DisplayService:
    """Provides Niri output information and manages `wl-screenrec` recording sessions."""

    def __init__(
        self,
        niri: NiriIntegration,
        *,
        recording_config: RecordingConfig | None = None,
        on_change: Callable[[DisplaySnapshot], None] | None = None,
        on_recording_finished: Callable[[Path], None] | None = None,
    ):
        self._niri = niri
        self._recording_config = recording_config or RecordingConfig()
        self._on_change = on_change
        self._on_recording_finished = on_recording_finished
        self._outputs: tuple[OutputInfo, ...] = ()
        self._proc: subprocess.Popen | None = None
        self._recording_path: Path | None = None
        self._finished_recording_path: Path | None = None
        self._started_at: float | None = None
        self._error: str | None = None
        self._poll_id: int | None = None
        self._countdown_id: int | None = None
        self._countdown_remaining: int = 0
        self._pending_output_name: str | None = None
        self._active_output_name: str | None = None
        self._finished_output_name: str | None = None
        self.refresh_outputs(emit=False)

    @property
    def recording_config(self) -> RecordingConfig:
        return self._recording_config

    def _recorder_bin(self) -> str | None:
        return shutil.which("wl-screenrec")

    def snapshot(self) -> DisplaySnapshot:
        elapsed = 0
        is_recording = self._proc is not None and self._proc.poll() is None
        if is_recording and self._started_at is not None:
            elapsed = max(0, int(time.monotonic() - self._started_at))
        return DisplaySnapshot(
            outputs=self._outputs,
            recording=is_recording,
            recording_path=str(self._recording_path) if self._recording_path else None,
            recording_elapsed_s=elapsed,
            recorder_available=(self._recorder_bin() is not None),
            error=self._error,
            countdown_s=max(0, int(self._countdown_remaining)),
            finished_recording_path=(
                str(self._finished_recording_path) if self._finished_recording_path else None
            ),
            recording_output=(
                self._active_output_name if (is_recording or self._countdown_remaining > 0) else None
            ),
            finished_recording_output=self._finished_output_name,
        )

    def _emit(self) -> None:
        if self._on_change is not None:
            self._on_change(self.snapshot())

    def refresh_outputs(self, *, emit: bool = True) -> DisplaySnapshot:
        raw = self._niri._query("Outputs")
        focused = self._niri.get_active_output_name()
        if raw is not None:
            self._outputs = parse_niri_outputs(raw, focused_output=focused)
        if emit:
            self._emit()
        return self.snapshot()

    def _start_poll(self) -> None:
        if self._poll_id is None:
            self._poll_id = GLib.timeout_add_seconds(1, self._on_poll_tick)

    def _stop_poll(self) -> None:
        if self._poll_id is not None:
            try:
                GLib.source_remove(self._poll_id)
            except Exception:
                pass
            self._poll_id = None

    def _stop_countdown(self) -> None:
        if self._countdown_id is not None:
            try:
                GLib.source_remove(self._countdown_id)
            except Exception:
                pass
            self._countdown_id = None
        self._countdown_remaining = 0
        self._pending_output_name = None

    def cancel_countdown(self) -> None:
        """Abort an active pre-recording countdown without launching wl-screenrec."""
        if self._countdown_remaining <= 0 and self._countdown_id is None:
            return
        self._stop_countdown()
        self._active_output_name = None
        self._emit()

    def _on_countdown_tick(self) -> bool:
        if self._countdown_remaining <= 1:
            output_name = self._pending_output_name
            self._stop_countdown()
            self.start_recording(output_name=output_name)
            return False
        self._countdown_remaining -= 1
        self._emit()
        return True

    def _complete_recording(self, out_path: Path | None, *, notify: bool) -> None:
        finished_out = self._active_output_name
        self._active_output_name = None
        if out_path is not None:
            self._finished_recording_path = out_path
            self._finished_output_name = finished_out
            if notify and self._on_recording_finished is not None:
                try:
                    self._on_recording_finished(out_path)
                except Exception:
                    pass

    def _on_poll_tick(self) -> bool:
        if self._proc is None:
            self._poll_id = None
            return False
        rc = self._proc.poll()
        if rc is not None:
            out_path = self._recording_path
            failed = rc != 0 and rc != -signal.SIGINT
            if failed:
                self._error = f"wl-screenrec exited ({rc})"
            self._proc = None
            self._started_at = None
            self._poll_id = None
            if not failed:
                self._complete_recording(out_path, notify=True)
            self._emit()
            return False
        self._emit()
        return True

    def request_start_recording(self, output_name: str | None = None) -> bool:
        """Start recording after the configured countdown (defaults to 3 seconds)."""
        if self._proc is not None and self._proc.poll() is None:
            return True
        if self._countdown_remaining > 0:
            return True
        if not self._recorder_bin():
            self._error = "wl-screenrec not found in PATH"
            self._emit()
            return False

        delay = max(0, int(self._recording_config.countdown_seconds))
        if delay <= 0:
            return self.start_recording(output_name=output_name)

        target = output_name or self._niri.get_active_output_name()
        self._finished_recording_path = None
        self._finished_output_name = None
        self._error = None
        self._countdown_remaining = delay
        self._pending_output_name = target
        self._active_output_name = target
        self._countdown_id = GLib.timeout_add_seconds(1, self._on_countdown_tick)
        self._emit()
        return True

    def start_recording(self, output_name: str | None = None) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            return True
        self._stop_countdown()
        bin_path = self._recorder_bin()
        if not bin_path:
            self._active_output_name = None
            self._error = "wl-screenrec not found in PATH"
            self._emit()
            return False

        out_dir = resolve_recordings_dir(self._recording_config.directory)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        filename = format_recording_filename(
            self._recording_config.filename_format,
            self._recording_config.extension,
        )
        out_path = out_dir / filename
        cmd = [bin_path, "-f", str(out_path)]
        if out_path.suffix.lower() in (".ogv", ".ogg"):
            cmd.extend(["--no-hw", "--codec", "vp8"])
        target = output_name or self._niri.get_active_output_name()
        if target:
            cmd.extend(["-o", target])

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._recording_path = out_path
            self._finished_recording_path = None
            self._finished_output_name = None
            self._active_output_name = target
            self._started_at = time.monotonic()
            self._error = None
            self._start_poll()
            self._emit()
            return True
        except Exception as exc:
            self._proc = None
            self._started_at = None
            self._active_output_name = None
            self._error = str(exc)
            self._emit()
            return False

    def stop_recording(self, *, notify: bool = True) -> None:
        self._stop_countdown()
        self._stop_poll()
        proc = self._proc
        if proc is None:
            self._emit()
            return
        out_path = self._recording_path
        if proc.poll() is None:
            try:
                proc.send_signal(signal.SIGINT)
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._proc = None
        self._started_at = None
        self._error = None
        self._complete_recording(out_path, notify=notify)
        self._emit()

    def dismiss_finished_recording(self) -> None:
        """Clear finished recording state and return the display card to idle."""
        if (
            self._finished_recording_path is not None
            or self._finished_output_name is not None
            or self._error is not None
        ):
            self._finished_recording_path = None
            self._finished_output_name = None
            self._error = None
            self._emit()

    def delete_finished_recording(self) -> bool:
        """Delete the completed recording file and clear finished recording state."""
        path = self._finished_recording_path
        if path is None:
            return False
        deleted = False
        try:
            path.unlink(missing_ok=True)
            deleted = True
        except Exception as exc:
            self._error = str(exc)
        self._finished_recording_path = None
        self._finished_output_name = None
        if deleted:
            self._error = None
        self._emit()
        return deleted

    def open_finished_recording(self) -> bool:
        """Open the last completed recording using the configured program."""
        if self._finished_recording_path is None:
            return False
        return open_path_with_program(
            self._recording_config.open_command,
            self._finished_recording_path,
        )

    def toggle_recording(self, output_name: str | None = None) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            self.stop_recording(notify=True)
            return False
        if self._countdown_remaining > 0:
            self.cancel_countdown()
            return False
        return self.request_start_recording(output_name=output_name)

    def shutdown(self) -> None:
        if self._proc is not None or self._countdown_remaining > 0 or self._countdown_id is not None:
            self.stop_recording(notify=False)
