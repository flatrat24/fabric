"""Battery provider using UPower DisplayDevice and sysfs /sys/class/power_supply."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

UPOWER_BUS = "org.freedesktop.UPower"
UPOWER_DISPLAY_PATH = "/org/freedesktop/UPower/devices/DisplayDevice"
UPOWER_DEV_IFACE = "org.freedesktop.UPower.Device"


@dataclass(frozen=True)
class BatteryInfo:
    """Battery state summary."""

    present: bool = False
    percentage: int = 0
    state: str = "Unknown"  # "Charging" | "Discharging" | "Full" | "Not charging" | "Unknown"
    severity: str = "normal"  # "normal" | "warning" | "critical" | "charging"


def parse_uevent(text: str) -> dict[str, str]:
    """Parse key=value lines from a Linux sysfs uevent file."""
    data: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip()
    return data


def _safe_int(value: str | None, default: int = 0) -> int:
    if not value:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def read_battery_from_sysfs(
    power_supply_dir: Path = Path("/sys/class/power_supply"),
    warning_threshold: int = 20,
    critical_threshold: int = 10,
) -> BatteryInfo:
    """Aggregate system batteries (or primary battery) from sysfs."""
    if not power_supply_dir.is_dir():
        return BatteryInfo(present=False)

    batteries: list[dict[str, str]] = []
    for entry in sorted(power_supply_dir.iterdir()):
        if not entry.name.startswith("BAT"):
            continue
        uevent_path = entry / "uevent"
        if not uevent_path.is_file():
            continue
        try:
            kv = parse_uevent(uevent_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if kv.get("POWER_SUPPLY_TYPE", "").lower() != "battery":
            continue
        if kv.get("POWER_SUPPLY_SCOPE", "System").lower() == "device":
            continue
        if kv.get("POWER_SUPPLY_PRESENT", "1") == "0":
            continue
        batteries.append(kv)

    if not batteries:
        return BatteryInfo(present=False)

    total_now = 0
    total_full = 0
    weighted_cap = 0.0
    statuses: list[str] = []

    for kv in batteries:
        status = kv.get("POWER_SUPPLY_STATUS", "Unknown")
        statuses.append(status)
        cap = _safe_int(kv.get("POWER_SUPPLY_CAPACITY"), 0)
        now = _safe_int(kv.get("POWER_SUPPLY_ENERGY_NOW") or kv.get("POWER_SUPPLY_CHARGE_NOW"), 0)
        full = _safe_int(kv.get("POWER_SUPPLY_ENERGY_FULL") or kv.get("POWER_SUPPLY_CHARGE_FULL"), 0)
        if full > 0 and now >= 0:
            total_now += now
            total_full += full
        else:
            weighted_cap += cap

    if total_full > 0:
        pct = max(0, min(100, round((total_now / total_full) * 100)))
    else:
        pct = max(0, min(100, round(weighted_cap / len(batteries))))

    if "Charging" in statuses:
        state = "Charging"
    elif "Discharging" in statuses:
        state = "Discharging"
    elif all(s == "Full" for s in statuses):
        state = "Full"
    else:
        state = statuses[0]

    if state in ("Charging", "Full"):
        severity = "charging"
    elif pct <= critical_threshold:
        severity = "critical"
    elif pct <= warning_threshold:
        severity = "warning"
    else:
        severity = "normal"

    return BatteryInfo(
        present=True,
        percentage=pct,
        state=state,
        severity=severity,
    )


class BatteryService:
    """Provides event-driven battery percentage and charging state."""

    def __init__(
        self,
        *,
        warning_threshold: int = 20,
        critical_threshold: int = 10,
        on_battery_changed: Callable[[BatteryInfo], None] | None = None,
    ):
        self.warning_threshold = warning_threshold
        self.critical_threshold = critical_threshold
        self._on_battery_changed = on_battery_changed

        self._sys_bus: Gio.DBusConnection | None = None
        self._upower_proxy: Gio.DBusProxy | None = None
        self._upower_sig: int | None = None

        self._init_upower()

    def _init_upower(self) -> None:
        try:
            self._sys_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except Exception:
            self._sys_bus = None
            return

        try:
            res = self._sys_bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (UPOWER_BUS,)),
                GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE,
                400,
                None,
            )
            if res.unpack()[0]:
                self._upower_proxy = Gio.DBusProxy.new_sync(
                    self._sys_bus,
                    Gio.DBusProxyFlags.NONE,
                    None,
                    UPOWER_BUS,
                    UPOWER_DISPLAY_PATH,
                    UPOWER_DEV_IFACE,
                    None,
                )
                self._upower_sig = self._upower_proxy.connect(
                    "g-properties-changed",
                    lambda *_: self._emit_battery(),
                )
        except Exception:
            self._upower_proxy = None

    def _emit_battery(self) -> None:
        if self._on_battery_changed is not None:
            self._on_battery_changed(self.get_battery())

    def notify_power_supply_uevent(self) -> None:
        """Called by uevent watcher when power_supply changes."""
        self._emit_battery()

    def get_battery(self) -> BatteryInfo:
        """Read system battery via UPower DisplayDevice if active, otherwise sysfs."""
        sysfs_info = read_battery_from_sysfs(
            warning_threshold=self.warning_threshold,
            critical_threshold=self.critical_threshold,
        )
        # Non-laptops / desktops without an internal system battery display nothing.
        if not sysfs_info.present:
            return BatteryInfo(present=False)

        if self._upower_proxy is not None:
            try:
                dev_type = self._upower_proxy.get_cached_property("Type")
                if dev_type is not None and int(dev_type.unpack()) != 2:
                    return BatteryInfo(present=False)
                is_present = self._upower_proxy.get_cached_property("IsPresent")
                if is_present is None or not bool(is_present.unpack()):
                    return BatteryInfo(present=False)
                pct_v = self._upower_proxy.get_cached_property("Percentage")
                state_v = self._upower_proxy.get_cached_property("State")
                if pct_v is not None and state_v is not None:
                    pct = max(0, min(100, round(float(pct_v.unpack()))))
                    upower_state = int(state_v.unpack())
                    state_map = {
                        1: "Charging",
                        2: "Discharging",
                        3: "Discharging",
                        4: "Full",
                        5: "Charging",
                        6: "Not charging",
                    }
                    state = state_map.get(upower_state, "Unknown")
                    if upower_state == 0 and pct == 0:
                        raise ValueError("UPower DisplayDevice unpopulated")

                    if state in ("Charging", "Full"):
                        severity = "charging"
                    elif pct <= self.critical_threshold:
                        severity = "critical"
                    elif pct <= self.warning_threshold:
                        severity = "warning"
                    else:
                        severity = "normal"

                    return BatteryInfo(
                        present=True,
                        percentage=pct,
                        state=state,
                        severity=severity,
                    )
            except Exception:
                pass

        return sysfs_info

    def shutdown(self) -> None:
        if self._upower_proxy is not None and self._upower_sig is not None:
            try:
                self._upower_proxy.disconnect(self._upower_sig)
            except Exception:
                pass
            self._upower_sig = None
