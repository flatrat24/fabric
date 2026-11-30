"""Asynchronous connectivity services provider: NetworkManager, BlueZ, WireGuard, and remote hosts."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from ..config import RemoteHostConfig


@dataclass(frozen=True)
class NetworkStatus:
    """NetworkManager Wi-Fi / wired connectivity summary."""

    available: bool
    wireless_enabled: bool | None = None
    connected: bool = False
    has_internet: bool | None = None
    connectivity: str = "unknown"
    connection_type: str = "unavailable"
    connection_name: str | None = None
    ssid: str | None = None
    signal_strength: int | None = None
    ipv4: str | None = None
    ipv6: str | None = None
    error: str | None = None

    @property
    def is_good(self) -> bool:
        """True when connected with verified full internet connectivity."""
        return self.available and self.connected and (self.has_internet is True)


@dataclass(frozen=True)
class BluetoothStatus:
    """BlueZ adapter and connected-device summary."""

    available: bool
    adapter_name: str | None = None
    adapter_path: str | None = None
    powered: bool | None = None
    discoverable: bool | None = None
    connected_devices: tuple[str, ...] = ()
    error: str | None = None

    @property
    def is_good(self) -> bool:
        """True when powered with at least one connected Bluetooth device."""
        return self.available and bool(self.powered) and len(self.connected_devices) > 0


@dataclass(frozen=True)
class WireGuardPeerInfo:
    """Single WireGuard peer summary."""

    public_key: str
    endpoint: str | None = None
    latest_handshake_epoch: int | None = None
    rx_bytes: int = 0
    tx_bytes: int = 0


@dataclass(frozen=True)
class WireGuardStatus:
    """WireGuard `wg0` interface status."""

    available: bool
    interface: str = "wg0"
    is_up: bool = False
    address: str | None = None
    listen_port: int | None = None
    peers: tuple[WireGuardPeerInfo, ...] = ()
    detail: str | None = None
    error: str | None = None

    @property
    def is_good(self) -> bool:
        """True when the WireGuard interface is configured and up."""
        return self.available and self.is_up


@dataclass(frozen=True)
class RemoteHostStatus:
    """Configured remote machine connectivity and reachability."""

    name: str
    address: str
    reachable: bool | None = None
    latency_ms: float | None = None
    probing: bool = False
    last_checked_at: float | None = None
    error: str | None = None

    @property
    def is_good(self) -> bool:
        """True when the remote host was reached successfully."""
        return self.reachable is True


@dataclass(frozen=True)
class ServicesSnapshot:
    """Combined status snapshot for the Services tab."""

    network: NetworkStatus
    bluetooth: BluetoothStatus
    wireguard: WireGuardStatus
    hosts: tuple[RemoteHostStatus, ...]


# ----------------------------------------------------------------------
# Pure parsers (unit-tested without D-Bus or subprocesses)
# ----------------------------------------------------------------------
def decode_ssid(raw_ssid: Any) -> str | None:
    """Decode NetworkManager byte-array SSID into a clean UTF-8 string."""
    if isinstance(raw_ssid, (bytes, bytearray)):
        text = raw_ssid.decode("utf-8", errors="replace").strip("\x00").strip()
        return text or None
    if isinstance(raw_ssid, list):
        try:
            text = bytes(int(b) & 0xFF for b in raw_ssid).decode("utf-8", errors="replace").strip("\x00").strip()
            return text or None
        except (TypeError, ValueError):
            return None
    if isinstance(raw_ssid, str):
        text = raw_ssid.strip()
        return text or None
    return None


def parse_nm_state(
    *,
    nm_props: dict[str, Any] | None,
    active_conn_props: dict[str, Any] | None = None,
    ip4_props: dict[str, Any] | None = None,
    ip6_props: dict[str, Any] | None = None,
    ap_props: dict[str, Any] | None = None,
    error: str | None = None,
) -> NetworkStatus:
    """Normalize NetworkManager D-Bus property dicts into a `NetworkStatus`."""
    if nm_props is None:
        return NetworkStatus(available=False, connection_type="unavailable", error=error)

    wireless_enabled = (
        bool(nm_props["WirelessEnabled"])
        if "WirelessEnabled" in nm_props and nm_props["WirelessEnabled"] is not None
        else None
    )

    raw_conn_state = nm_props.get("Connectivity")
    if raw_conn_state == 4:
        has_internet, connectivity = True, "full"
    elif raw_conn_state == 3:
        has_internet, connectivity = False, "limited"
    elif raw_conn_state == 2:
        has_internet, connectivity = False, "portal"
    elif raw_conn_state == 1:
        has_internet, connectivity = False, "none"
    else:
        has_internet, connectivity = None, "unknown"

    if not active_conn_props:
        return NetworkStatus(
            available=True,
            wireless_enabled=wireless_enabled,
            connected=False,
            has_internet=has_internet,
            connectivity=connectivity,
            connection_type="none",
        )

    raw_type = str(active_conn_props.get("Type") or "")
    if "wireless" in raw_type or "wifi" in raw_type:
        conn_type = "wifi"
    elif "ethernet" in raw_type:
        conn_type = "ethernet"
    elif "wireguard" in raw_type or "vpn" in raw_type or "tun" in raw_type:
        conn_type = raw_type
    elif raw_type:
        conn_type = raw_type
    else:
        conn_type = "connected"

    conn_name = str(active_conn_props.get("Id") or "").strip() or None

    ipv4: str | None = None
    if ip4_props:
        addr_data = ip4_props.get("AddressData")
        if isinstance(addr_data, list) and addr_data:
            first = addr_data[0]
            if isinstance(first, dict) and first.get("address"):
                prefix = first.get("prefix")
                ipv4 = (
                    f"{first['address']}/{prefix}"
                    if isinstance(prefix, int)
                    else str(first["address"])
                )

    ipv6: str | None = None
    if ip6_props:
        addr_data = ip6_props.get("AddressData")
        if isinstance(addr_data, list):
            for entry in addr_data:
                if isinstance(entry, dict) and entry.get("address"):
                    addr_str = str(entry["address"])
                    if addr_str.startswith("fe80:"):
                        continue
                    prefix = entry.get("prefix")
                    ipv6 = f"{addr_str}/{prefix}" if isinstance(prefix, int) else addr_str
                    break

    ssid = decode_ssid(ap_props.get("Ssid")) if ap_props else None
    strength_raw = ap_props.get("Strength") if ap_props else None
    strength = int(strength_raw) if isinstance(strength_raw, (int, float)) else None

    return NetworkStatus(
        available=True,
        wireless_enabled=wireless_enabled,
        connected=True,
        has_internet=has_internet,
        connectivity=connectivity,
        connection_type=conn_type,
        connection_name=conn_name,
        ssid=ssid or (conn_name if conn_type == "wifi" else None),
        signal_strength=strength,
        ipv4=ipv4,
        ipv6=ipv6,
    )


def parse_bluez_objects(objects: dict[str, Any] | None, *, error: str | None = None) -> BluetoothStatus:
    """Normalize BlueZ ObjectManager `GetManagedObjects` mapping into `BluetoothStatus`."""
    if objects is None:
        return BluetoothStatus(available=False, error=error)

    adapter_path: str | None = None
    adapter_name: str | None = None
    powered: bool | None = None
    discoverable: bool | None = None
    connected_devices: list[str] = []

    for path, ifaces in sorted(objects.items()):
        if not isinstance(ifaces, dict):
            continue
        if "org.bluez.Adapter1" in ifaces and adapter_path is None:
            ad = ifaces["org.bluez.Adapter1"]
            if isinstance(ad, dict):
                adapter_path = path
                adapter_name = str(ad.get("Alias") or ad.get("Name") or "Bluetooth")
                powered = bool(ad.get("Powered")) if "Powered" in ad else None
                discoverable = bool(ad.get("Discoverable")) if "Discoverable" in ad else None

        if "org.bluez.Device1" in ifaces:
            dev = ifaces["org.bluez.Device1"]
            if isinstance(dev, dict) and dev.get("Connected"):
                label = str(dev.get("Alias") or dev.get("Name") or dev.get("Address") or "Device")
                connected_devices.append(label)

    if adapter_path is None:
        return BluetoothStatus(available=False, error=error or "No Bluetooth adapter found")

    return BluetoothStatus(
        available=True,
        adapter_name=adapter_name,
        adapter_path=adapter_path,
        powered=powered,
        discoverable=discoverable,
        connected_devices=tuple(connected_devices),
    )


def parse_wg_dump(output: str, interface: str = "wg0") -> WireGuardStatus:
    """Parse `wg show <iface> dump` output into `WireGuardStatus`."""
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        return WireGuardStatus(available=True, interface=interface, is_up=False)

    iface_fields = lines[0].split("\t")
    listen_port: int | None = None
    if len(iface_fields) >= 3:
        try:
            port_val = int(iface_fields[2])
            if port_val > 0:
                listen_port = port_val
        except ValueError:
            pass

    peers: list[WireGuardPeerInfo] = []
    for peer_line in lines[1:]:
        cols = peer_line.split("\t")
        if not cols:
            continue
        pub = cols[0].strip()
        endpoint = cols[2].strip() if len(cols) > 2 and cols[2].strip() not in ("", "(none)") else None
        handshake: int | None = None
        if len(cols) > 4:
            try:
                hs = int(cols[4])
                if hs > 0:
                    handshake = hs
            except ValueError:
                pass
        rx = int(cols[5]) if len(cols) > 5 and cols[5].isdigit() else 0
        tx = int(cols[6]) if len(cols) > 6 and cols[6].isdigit() else 0
        peers.append(
            WireGuardPeerInfo(
                public_key=pub,
                endpoint=endpoint,
                latest_handshake_epoch=handshake,
                rx_bytes=rx,
                tx_bytes=tx,
            )
        )

    return WireGuardStatus(
        available=True,
        interface=interface,
        is_up=True,
        listen_port=listen_port,
        peers=tuple(peers),
    )


def parse_ip_addr_json(output: str, interface: str = "wg0", *, detail: str | None = None) -> WireGuardStatus:
    """Parse `ip -j addr show <iface>` JSON into `WireGuardStatus` (works unprivileged)."""
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return WireGuardStatus(available=False, interface=interface, error="Failed to parse interface data")

    if not isinstance(parsed, list) or not parsed:
        return WireGuardStatus(available=True, interface=interface, is_up=False, detail=detail)

    entry = parsed[0] if isinstance(parsed[0], dict) else {}
    flags = entry.get("flags") if isinstance(entry.get("flags"), list) else []
    is_up = "UP" in flags or "LOWER_UP" in flags
    address: str | None = None
    addr_info = entry.get("addr_info") if isinstance(entry.get("addr_info"), list) else []
    for item in addr_info:
        if isinstance(item, dict) and item.get("local"):
            local = str(item["local"])
            prefix = item.get("prefixlen")
            address = f"{local}/{prefix}" if isinstance(prefix, int) else local
            break

    return WireGuardStatus(
        available=True,
        interface=interface,
        is_up=is_up,
        address=address,
        detail=detail,
    )


def parse_ping_latency_ms(output: str) -> float | None:
    """Extract round-trip latency in ms from `ping` stdout."""
    match = re.search(r"time[=<]\s*([0-9]+(?:\.[0-9]+)?)\s*ms", output)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None


# ----------------------------------------------------------------------
# Live asynchronous ServicesProvider
# ----------------------------------------------------------------------
class ServicesProvider:
    """Asynchronous provider for NetworkManager, BlueZ, WireGuard, and remote host probes."""

    def __init__(
        self,
        *,
        remote_hosts: tuple[RemoteHostConfig, ...] = (),
        exclude_self_host: bool = True,
        wg_interface: str = "wg0",
        on_change: Callable[[ServicesSnapshot], None] | None = None,
    ):
        self._wg_interface = wg_interface
        self._on_change = on_change
        self._stop_event = threading.Event()
        self._action_error: str | None = None

        self._network = NetworkStatus(available=False, error="Loading…")
        self._bluetooth = BluetoothStatus(available=False, error="Loading…")
        self._wireguard = WireGuardStatus(available=False, interface=wg_interface, error="Loading…")
        local_host = socket.gethostname().split(".", 1)[0].strip().lower() if exclude_self_host else ""
        filtered_hosts = [
            h for h in remote_hosts
            if not local_host or h.name.strip().lower() != local_host
        ]
        self._hosts: dict[str, RemoteHostStatus] = {
            h.name: RemoteHostStatus(name=h.name, address=h.address) for h in filtered_hosts
        }

        self._sys_bus: Gio.DBusConnection | None = None
        self._dbus_sub_ids: list[int] = []
        self._started = False

    @property
    def action_error(self) -> str | None:
        return self._action_error

    def snapshot(self) -> ServicesSnapshot:
        return ServicesSnapshot(
            network=self._network,
            bluetooth=self._bluetooth,
            wireguard=self._wireguard,
            hosts=tuple(self._hosts.values()),
        )

    def _emit(self) -> None:
        if self._on_change is not None and not self._stop_event.is_set():
            self._on_change(self.snapshot())

    def start(self) -> None:
        """Initialize async D-Bus subscriptions and initial non-blocking status queries."""
        if self._started:
            return
        self._started = True
        self._stop_event.clear()
        Gio.bus_get(Gio.BusType.SYSTEM, None, self._on_system_bus_ready)
        self.refresh_wireguard_async()
        self.probe_remote_hosts_async()

    def refresh_all(self, *, probe_hosts: bool = False) -> None:
        """Refresh NetworkManager, BlueZ, WireGuard, and optionally probe remote hosts."""
        if self._sys_bus is not None:
            self._query_network_async()
            self._query_bluetooth_async()
        else:
            Gio.bus_get(Gio.BusType.SYSTEM, None, self._on_system_bus_ready)
        self.refresh_wireguard_async()
        if probe_hosts:
            self.probe_remote_hosts_async()

    def _on_system_bus_ready(self, _source, result) -> None:
        if self._stop_event.is_set():
            return
        try:
            self._sys_bus = Gio.bus_get_finish(result)
        except Exception as exc:
            err = f"System D-Bus unavailable: {exc}"
            self._network = NetworkStatus(available=False, error=err)
            self._bluetooth = BluetoothStatus(available=False, error=err)
            self._emit()
            return

        self._subscribe_dbus_signals()
        self._query_network_async()
        self._query_bluetooth_async()

    def _subscribe_dbus_signals(self) -> None:
        if self._sys_bus is None or self._dbus_sub_ids:
            return
        for sender, iface, member, path in (
            ("org.freedesktop.NetworkManager", "org.freedesktop.DBus.Properties", "PropertiesChanged", None),
            ("org.freedesktop.NetworkManager", "org.freedesktop.NetworkManager", "StateChanged", "/org/freedesktop/NetworkManager"),
            ("org.bluez", "org.freedesktop.DBus.Properties", "PropertiesChanged", None),
            ("org.bluez", "org.freedesktop.DBus.ObjectManager", "InterfacesAdded", "/"),
            ("org.bluez", "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", "/"),
        ):
            sid = self._sys_bus.signal_subscribe(
                sender,
                iface,
                member,
                path,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_dbus_signal,
            )
            self._dbus_sub_ids.append(sid)

    def _on_dbus_signal(self, _conn, sender, _path, _iface, _signal, _params) -> None:
        if self._stop_event.is_set():
            return
        if sender and "NetworkManager" in sender:
            self._query_network_async()
        elif sender and "bluez" in sender:
            self._query_bluetooth_async()

    # ------------------------------------------------------------------
    # NetworkManager async queries + toggle
    # ------------------------------------------------------------------
    def _dbus_get_all(
        self,
        bus_name: str,
        obj_path: str,
        iface: str,
        callback: Callable[[dict[str, Any] | None, str | None], None],
    ) -> None:
        if self._sys_bus is None:
            callback(None, "System D-Bus unavailable")
            return
        self._sys_bus.call(
            bus_name,
            obj_path,
            "org.freedesktop.DBus.Properties",
            "GetAll",
            GLib.Variant("(s)", (iface,)),
            GLib.VariantType("(a{sv})"),
            Gio.DBusCallFlags.NONE,
            1500,
            None,
            lambda _c, res: self._handle_get_all(res, callback),
        )

    @staticmethod
    def _handle_get_all(
        result, callback: Callable[[dict[str, Any] | None, str | None], None]
    ) -> None:
        try:
            unpacked = result.get_source_object().call_finish(result).unpack()
            props = unpacked[0] if unpacked and isinstance(unpacked[0], dict) else {}
            callback(props, None)
        except Exception as exc:
            callback(None, str(exc))

    def _query_network_async(self) -> None:
        def _got_nm(nm_props: dict[str, Any] | None, err: str | None) -> None:
            if self._stop_event.is_set():
                return
            if nm_props is None:
                self._network = parse_nm_state(nm_props=None, error=err or "NetworkManager unavailable")
                self._emit()
                return

            primary_path = nm_props.get("PrimaryConnection")
            if not isinstance(primary_path, str) or not primary_path or primary_path == "/":
                self._network = parse_nm_state(nm_props=nm_props)
                self._emit()
                return

            self._dbus_get_all(
                "org.freedesktop.NetworkManager",
                primary_path,
                "org.freedesktop.NetworkManager.Connection.Active",
                lambda ac_props, _ac_err: _got_active_conn(nm_props, ac_props),
            )

        def _got_active_conn(nm_props: dict[str, Any], ac_props: dict[str, Any] | None) -> None:
            if self._stop_event.is_set():
                return
            if not ac_props:
                self._network = parse_nm_state(nm_props=nm_props)
                self._emit()
                return

            state: dict[str, Any] = {
                "ip4": None,
                "ip6": None,
                "ap": None,
                "pending": 0,
            }

            def _maybe_finish() -> None:
                if state["pending"] > 0 or self._stop_event.is_set():
                    return
                self._network = parse_nm_state(
                    nm_props=nm_props,
                    active_conn_props=ac_props,
                    ip4_props=state["ip4"],
                    ip6_props=state["ip6"],
                    ap_props=state["ap"],
                )
                self._emit()

            ip4_path = ac_props.get("Ip4Config")
            ip6_path = ac_props.get("Ip6Config")
            devices = ac_props.get("Devices") if isinstance(ac_props.get("Devices"), list) else []
            is_wifi = "wireless" in str(ac_props.get("Type") or "")

            if isinstance(ip4_path, str) and ip4_path and ip4_path != "/":
                state["pending"] += 1
                self._dbus_get_all(
                    "org.freedesktop.NetworkManager",
                    ip4_path,
                    "org.freedesktop.NetworkManager.IP4Config",
                    lambda p, _e: (state.__setitem__("ip4", p), state.__setitem__("pending", state["pending"] - 1), _maybe_finish()),
                )
            if isinstance(ip6_path, str) and ip6_path and ip6_path != "/":
                state["pending"] += 1
                self._dbus_get_all(
                    "org.freedesktop.NetworkManager",
                    ip6_path,
                    "org.freedesktop.NetworkManager.IP6Config",
                    lambda p, _e: (state.__setitem__("ip6", p), state.__setitem__("pending", state["pending"] - 1), _maybe_finish()),
                )
            if is_wifi and devices and isinstance(devices[0], str):
                state["pending"] += 1
                self._dbus_get_all(
                    "org.freedesktop.NetworkManager",
                    devices[0],
                    "org.freedesktop.NetworkManager.Device.Wireless",
                    lambda wp, _e: _got_wireless_dev(wp),
                )

            def _got_wireless_dev(wp: dict[str, Any] | None) -> None:
                ap_path = wp.get("ActiveAccessPoint") if wp else None
                if isinstance(ap_path, str) and ap_path and ap_path != "/":
                    self._dbus_get_all(
                        "org.freedesktop.NetworkManager",
                        ap_path,
                        "org.freedesktop.NetworkManager.AccessPoint",
                        lambda ap, _e: (state.__setitem__("ap", ap), state.__setitem__("pending", state["pending"] - 1), _maybe_finish()),
                    )
                else:
                    state["pending"] -= 1
                    _maybe_finish()

            _maybe_finish()

        self._dbus_get_all(
            "org.freedesktop.NetworkManager",
            "/org/freedesktop/NetworkManager",
            "org.freedesktop.NetworkManager",
            _got_nm,
        )

    def toggle_wifi_async(self) -> None:
        """Toggle NetworkManager WirelessEnabled asynchronously, surfacing any error."""
        if self._sys_bus is None or not self._network.available or self._network.wireless_enabled is None:
            self._action_error = "Wi-Fi toggle unavailable"
            self._emit()
            return
        self._action_error = None
        target = not self._network.wireless_enabled
        self._sys_bus.call(
            "org.freedesktop.NetworkManager",
            "/org/freedesktop/NetworkManager",
            "org.freedesktop.DBus.Properties",
            "Set",
            GLib.Variant("(ssv)", ("org.freedesktop.NetworkManager", "WirelessEnabled", GLib.Variant("b", target))),
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
            self._on_toggle_finished,
        )

    # ------------------------------------------------------------------
    # BlueZ async queries + toggle
    # ------------------------------------------------------------------
    def _query_bluetooth_async(self) -> None:
        if self._sys_bus is None:
            return
        self._sys_bus.call(
            "org.bluez",
            "/",
            "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects",
            None,
            GLib.VariantType("(a{oa{sa{sv}}})"),
            Gio.DBusCallFlags.NONE,
            1500,
            None,
            self._on_bluez_objects,
        )

    def _on_bluez_objects(self, _conn, result) -> None:
        if self._stop_event.is_set():
            return
        try:
            unpacked = result.get_source_object().call_finish(result).unpack()
            objects = unpacked[0] if unpacked and isinstance(unpacked[0], dict) else {}
            self._bluetooth = parse_bluez_objects(objects)
        except Exception as exc:
            self._bluetooth = parse_bluez_objects(None, error=f"BlueZ unavailable: {exc}")
        self._emit()

    def toggle_bluetooth_async(self) -> None:
        """Toggle BlueZ adapter Powered property asynchronously, surfacing any error."""
        if (
            self._sys_bus is None
            or not self._bluetooth.available
            or not self._bluetooth.adapter_path
            or self._bluetooth.powered is None
        ):
            self._action_error = "Bluetooth toggle unavailable"
            self._emit()
            return
        self._action_error = None
        target = not self._bluetooth.powered
        self._sys_bus.call(
            "org.bluez",
            self._bluetooth.adapter_path,
            "org.freedesktop.DBus.Properties",
            "Set",
            GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", target))),
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
            self._on_toggle_finished,
        )

    def _on_toggle_finished(self, conn, result) -> None:
        try:
            conn.call_finish(result)
            self._action_error = None
        except Exception as exc:
            self._action_error = str(exc)
        self._query_network_async()
        self._query_bluetooth_async()

    # ------------------------------------------------------------------
    # WireGuard & remote host checks (non-blocking worker threads)
    # ------------------------------------------------------------------
    def refresh_wireguard_async(self) -> None:
        """Query WireGuard interface state off the GTK main loop."""
        threading.Thread(
            target=self._query_wireguard_worker,
            name="fabric-wg-check",
            daemon=True,
        ).start()

    def _query_wireguard_worker(self) -> None:
        status = self._inspect_wireguard_sync(self._wg_interface)
        if not self._stop_event.is_set():
            GLib.idle_add(self._apply_wireguard_status, status)

    @staticmethod
    def _inspect_wireguard_sync(interface: str) -> WireGuardStatus:
        wg_bin = shutil.which("wg")
        ip_bin = shutil.which("ip")
        wg_perm_denied = False

        if wg_bin:
            try:
                res = subprocess.run(
                    [wg_bin, "show", interface, "dump"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                if res.returncode == 0 and res.stdout.strip():
                    parsed = parse_wg_dump(res.stdout, interface=interface)
                    # Enrich with interface address if `ip` is available
                    if ip_bin:
                        ip_res = subprocess.run(
                            [ip_bin, "-j", "addr", "show", interface],
                            capture_output=True,
                            text=True,
                            timeout=1.5,
                        )
                        if ip_res.returncode == 0 and ip_res.stdout.strip():
                            ip_parsed = parse_ip_addr_json(ip_res.stdout, interface=interface)
                            return replace(parsed, address=ip_parsed.address, is_up=parsed.is_up or ip_parsed.is_up)
                    return parsed
                err_txt = (res.stderr or "").strip()
                if "Operation not permitted" in err_txt or "Permission denied" in err_txt:
                    wg_perm_denied = True
                elif "No such device" in err_txt:
                    return WireGuardStatus(available=True, interface=interface, is_up=False)
            except Exception:
                pass

        if ip_bin:
            try:
                res = subprocess.run(
                    [ip_bin, "-j", "addr", "show", interface],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                if res.returncode == 0 and res.stdout.strip():
                    detail = "Peer stats require elevated permissions" if wg_perm_denied else None
                    return parse_ip_addr_json(res.stdout, interface=interface, detail=detail)
                if "does not exist" in (res.stderr or ""):
                    return WireGuardStatus(available=True, interface=interface, is_up=False)
            except Exception:
                pass

        sys_path = f"/sys/class/net/{interface}"
        if os.path.isdir(sys_path):
            try:
                with open(os.path.join(sys_path, "flags"), "r", encoding="utf-8") as fh:
                    flags = int(fh.read().strip(), 16)
                is_up = bool(flags & 0x1)
                detail = "Peer stats require elevated permissions" if wg_perm_denied else None
                return WireGuardStatus(available=True, interface=interface, is_up=is_up, detail=detail)
            except Exception:
                pass

        if not wg_bin and not ip_bin:
            return WireGuardStatus(available=False, interface=interface, error="WireGuard tools unavailable")
        return WireGuardStatus(available=False, interface=interface, error=f"Unable to query {interface}")

    def _apply_wireguard_status(self, status: WireGuardStatus) -> bool:
        if not self._stop_event.is_set():
            self._wireguard = status
            self._emit()
        return False

    def probe_single_host_async(self, name: str) -> None:
        """Probe one configured remote host asynchronously if not already probing."""
        host_cfg = self._hosts.get(name)
        if host_cfg is None or host_cfg.probing:
            return
        self._hosts[name] = replace(host_cfg, probing=True, error=None)
        self._emit()
        threading.Thread(
            target=self._probe_single_host_worker,
            args=(host_cfg.name, host_cfg.address),
            name=f"fabric-probe-{host_cfg.name}",
            daemon=True,
        ).start()

    def probe_remote_hosts_async(self) -> None:
        """Probe configured remote WireGuard hosts asynchronously (on expand / refresh)."""
        if not self._hosts:
            return
        for name in list(self._hosts):
            cur = self._hosts[name]
            self._hosts[name] = replace(cur, probing=True, error=None)
        self._emit()

        for host_cfg in list(self._hosts.values()):
            threading.Thread(
                target=self._probe_single_host_worker,
                args=(host_cfg.name, host_cfg.address),
                name=f"fabric-probe-{host_cfg.name}",
                daemon=True,
            ).start()

    def _probe_single_host_worker(self, name: str, address: str) -> None:
        ping_bin = shutil.which("ping")
        checked_at = time.time()
        if not ping_bin:
            status = RemoteHostStatus(
                name=name,
                address=address,
                reachable=None,
                probing=False,
                last_checked_at=checked_at,
                error="ping unavailable",
            )
        else:
            try:
                res = subprocess.run(
                    [ping_bin, "-c", "1", "-W", "1", address],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                )
                if res.returncode == 0:
                    status = RemoteHostStatus(
                        name=name,
                        address=address,
                        reachable=True,
                        latency_ms=parse_ping_latency_ms(res.stdout),
                        probing=False,
                        last_checked_at=checked_at,
                    )
                else:
                    status = RemoteHostStatus(
                        name=name,
                        address=address,
                        reachable=False,
                        probing=False,
                        last_checked_at=checked_at,
                    )
            except Exception as exc:
                status = RemoteHostStatus(
                    name=name,
                    address=address,
                    reachable=None,
                    probing=False,
                    last_checked_at=checked_at,
                    error=str(exc),
                )

        if not self._stop_event.is_set():
            GLib.idle_add(self._apply_host_status, status)

    def _apply_host_status(self, status: RemoteHostStatus) -> bool:
        if not self._stop_event.is_set() and status.name in self._hosts:
            self._hosts[status.name] = status
            self._emit()
        return False

    def shutdown(self) -> None:
        """Unsubscribe from D-Bus signals and stop background probes."""
        self._stop_event.set()
        if self._sys_bus is not None:
            for sid in self._dbus_sub_ids:
                try:
                    self._sys_bus.signal_unsubscribe(sid)
                except Exception:
                    pass
        self._dbus_sub_ids.clear()
        self._sys_bus = None
