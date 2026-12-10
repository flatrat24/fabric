"""Tests for NetworkManager, BlueZ, WireGuard, and remote host service parsing/unavailable states."""

from __future__ import annotations

import json
import subprocess
import unittest
from unittest.mock import patch

from src.config import RemoteHostConfig
from src.services.services import (
    BluetoothStatus,
    NetworkStatus,
    RemoteHostStatus,
    ServicesProvider,
    ServicesSnapshot,
    WireGuardStatus,
    decode_ssid,
    parse_bluez_objects,
    parse_ip_addr_json,
    parse_nm_state,
    parse_ping_latency_ms,
    parse_wg_dump,
)
from src.ui.services_tab import (
    _bluetooth_status_class,
    _host_status_class,
    _network_status_class,
    _wireguard_status_class,
)


class ServicesTests(unittest.TestCase):
    def test_network_manager_parsing_and_unavailable(self):
        unavail = parse_nm_state(nm_props=None, error="DBus stopped")
        self.assertFalse(unavail.available)
        self.assertEqual(unavail.connection_type, "unavailable")
        self.assertEqual(unavail.error, "DBus stopped")

        self.assertEqual(decode_ssid([72, 111, 109, 101]), "Home")

        wifi = parse_nm_state(
            nm_props={"WirelessEnabled": True, "Connectivity": 4},
            active_conn_props={"Type": "802-11-wireless", "Id": "HomeNet"},
            ip4_props={"AddressData": [{"address": "192.168.1.42", "prefix": 24}]},
            ip6_props={
                "AddressData": [
                    {"address": "fe80::1", "prefix": 64},
                    {"address": "2001:db8::42", "prefix": 64},
                ]
            },
            ap_props={"Ssid": b"HomeNet", "Strength": 78},
        )
        self.assertTrue(wifi.available)
        self.assertTrue(wifi.wireless_enabled)
        self.assertTrue(wifi.connected)
        self.assertTrue(wifi.has_internet)
        self.assertEqual(wifi.connectivity, "full")
        self.assertTrue(wifi.is_good)
        self.assertEqual(wifi.connection_type, "wifi")
        self.assertEqual(wifi.ssid, "HomeNet")
        self.assertEqual(wifi.signal_strength, 78)
        self.assertEqual(wifi.ipv4, "192.168.1.42/24")
        self.assertEqual(wifi.ipv6, "2001:db8::42/64")

        wifi_limited = parse_nm_state(
            nm_props={"WirelessEnabled": True, "Connectivity": 3},
            active_conn_props={"Type": "802-11-wireless", "Id": "Captive"},
        )
        self.assertTrue(wifi_limited.connected)
        self.assertFalse(wifi_limited.has_internet)
        self.assertEqual(wifi_limited.connectivity, "limited")
        self.assertFalse(wifi_limited.is_good)

    def test_bluez_parsing_and_unavailable(self):
        self.assertFalse(parse_bluez_objects(None, error="No bus").available)
        self.assertFalse(parse_bluez_objects({}).available)

        bt = parse_bluez_objects(
            {
                "/org/bluez/hci0": {
                    "org.bluez.Adapter1": {
                        "Alias": "framework-bt",
                        "Powered": True,
                        "Discoverable": False,
                    }
                },
                "/org/bluez/hci0/dev_AA": {
                    "org.bluez.Device1": {"Alias": "Headphones", "Connected": True}
                },
                "/org/bluez/hci0/dev_BB": {
                    "org.bluez.Device1": {"Alias": "Mouse", "Connected": False}
                },
            }
        )
        self.assertTrue(bt.available)
        self.assertEqual(bt.adapter_name, "framework-bt")
        self.assertTrue(bt.powered)
        self.assertFalse(bt.discoverable)
        self.assertEqual(bt.connected_devices, ("Headphones",))
        self.assertTrue(bt.is_good)

        bt_idle = parse_bluez_objects(
            {
                "/org/bluez/hci0": {
                    "org.bluez.Adapter1": {"Alias": "bt0", "Powered": True}
                }
            }
        )
        self.assertTrue(bt_idle.available)
        self.assertFalse(bt_idle.is_good)

    def test_wireguard_and_ip_fallback_parsing(self):
        dump = "\n".join(
            [
                "priv\tpub\t51820\t0",
                "peerpub123456\t(none)\t10.0.0.133:51820\t10.100.0.0/24\t1700000000\t1024\t2048\t25",
            ]
        )
        wg = parse_wg_dump(dump, interface="wg0")
        self.assertTrue(wg.available)
        self.assertTrue(wg.is_up)
        self.assertEqual(wg.listen_port, 51820)
        self.assertEqual(len(wg.peers), 1)
        self.assertEqual(wg.peers[0].endpoint, "10.0.0.133:51820")

        ip_json = json.dumps(
            [
                {
                    "ifname": "wg0",
                    "flags": ["POINTOPOINT", "NOARP", "UP", "LOWER_UP"],
                    "addr_info": [{"local": "10.100.0.2", "prefixlen": 24}],
                }
            ]
        )
        ip_wg = parse_ip_addr_json(ip_json, interface="wg0", detail="Peer stats require elevated permissions")
        self.assertTrue(ip_wg.available)
        self.assertTrue(ip_wg.is_up)
        self.assertEqual(ip_wg.address, "10.100.0.2/24")
        self.assertIn("permission", ip_wg.detail.lower())

        # Unprivileged wg fallback to ip
        def fake_run(cmd, **_kwargs):
            if cmd[0].endswith("wg"):
                return subprocess.CompletedProcess(
                    cmd, 1, stdout="", stderr="Unable to access interface: Operation not permitted"
                )
            return subprocess.CompletedProcess(cmd, 0, stdout=ip_json, stderr="")

        with patch("src.services.services.shutil.which", side_effect=lambda x: f"/bin/{x}"), patch(
            "src.services.services.subprocess.run", side_effect=fake_run
        ):
            res = ServicesProvider._inspect_wireguard_sync("wg0")
        self.assertTrue(res.available)
        self.assertTrue(res.is_up)
        self.assertEqual(res.address, "10.100.0.2/24")

    def test_ping_latency_and_remote_host_initial_unknown(self):
        self.assertAlmostEqual(
            parse_ping_latency_ms("64 bytes from 10.100.0.1: icmp_seq=1 ttl=64 time=14.3 ms"),
            14.3,
        )
        self.assertIsNone(parse_ping_latency_ms("100% packet loss"))

        with patch("src.services.services.socket.gethostname", return_value="leo"):
            provider = ServicesProvider(
                remote_hosts=(
                    RemoteHostConfig(name="chloe", address="10.100.0.1"),
                    RemoteHostConfig(name="framework", address="10.100.0.2"),
                    RemoteHostConfig(name="leo", address="10.100.0.3"),
                ),
                exclude_self_host=True,
            )
            snap = provider.snapshot()
            self.assertEqual([h.name for h in snap.hosts], ["chloe", "framework"])
            self.assertIsNone(snap.hosts[0].reachable)

            provider_all = ServicesProvider(
                remote_hosts=(
                    RemoteHostConfig(name="chloe", address="10.100.0.1"),
                    RemoteHostConfig(name="leo", address="10.100.0.3"),
                ),
                exclude_self_host=False,
            )
            self.assertEqual([h.name for h in provider_all.snapshot().hosts], ["chloe", "leo"])

    def test_service_three_state_button_classes(self):
        # Wi-Fi connected -> good (green); disconnected but enabled -> neutral (grey); turned off -> bad (red)
        snap_good = ServicesSnapshot(
            network=NetworkStatus(available=True, wireless_enabled=True, connected=True, has_internet=True),
            bluetooth=BluetoothStatus(available=True, powered=True, connected_devices=("Headphones",)),
            wireguard=WireGuardStatus(available=True, is_up=True),
            hosts=(RemoteHostStatus(name="chloe", address="10.100.0.1", reachable=True),),
        )
        self.assertEqual(_network_status_class(snap_good), "good")
        self.assertEqual(_bluetooth_status_class(snap_good), "good")
        self.assertEqual(_wireguard_status_class(snap_good), "good")
        self.assertEqual(_host_status_class(snap_good.hosts[0].reachable), "good")

        snap_neutral = ServicesSnapshot(
            network=NetworkStatus(available=True, wireless_enabled=True, connected=False),
            bluetooth=BluetoothStatus(available=True, powered=True, connected_devices=()),
            wireguard=WireGuardStatus(available=True, is_up=False),
            hosts=(RemoteHostStatus(name="chloe", address="10.100.0.1", reachable=None),),
        )
        self.assertEqual(_network_status_class(snap_neutral), "neutral")
        self.assertEqual(_bluetooth_status_class(snap_neutral), "neutral")
        self.assertEqual(_wireguard_status_class(snap_neutral), "bad")
        self.assertEqual(_host_status_class(snap_neutral.hosts[0].reachable), "neutral")

        snap_bad = ServicesSnapshot(
            network=NetworkStatus(available=True, wireless_enabled=False, connected=False),
            bluetooth=BluetoothStatus(available=True, powered=False),
            wireguard=WireGuardStatus(available=False, is_up=False),
            hosts=(RemoteHostStatus(name="leo", address="10.100.0.3", reachable=False),),
        )
        self.assertEqual(_network_status_class(snap_bad), "bad")
        self.assertEqual(_bluetooth_status_class(snap_bad), "bad")
        self.assertEqual(_wireguard_status_class(snap_bad), "bad")
        self.assertEqual(_host_status_class(snap_bad.hosts[0].reachable), "bad")

    def test_backlight_write_falls_back_to_logind_on_permission_error(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import MagicMock
        from src.services.feedback import write_backlight_percentage

        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp) / "amdgpu_bl1"
            dev.mkdir()
            (dev / "max_brightness").write_text("1000\n", encoding="utf-8")
            (dev / "brightness").write_text("250\n", encoding="utf-8")

            # Direct sysfs write succeeds when writable
            self.assertTrue(write_backlight_percentage(dev, 40))
            self.assertEqual((dev / "brightness").read_text(encoding="utf-8").strip(), "400")

            # On PermissionError (root-owned sysfs), falls back to logind SetBrightness
            mock_bus = MagicMock()
            orig_write_text = Path.write_text

            def _deny_brightness(self_path, data, *args, **kwargs):
                if self_path.name == "brightness":
                    raise PermissionError("read-only sysfs")
                return orig_write_text(self_path, data, *args, **kwargs)

            with (
                patch.object(Path, "write_text", _deny_brightness),
                patch("src.services.feedback.Gio.bus_get_sync", return_value=mock_bus),
            ):
                self.assertTrue(write_backlight_percentage(dev, 50))
            mock_bus.call_sync.assert_called_once()
            call_args = mock_bus.call_sync.call_args[0]
            self.assertEqual(call_args[0], "org.freedesktop.login1")
            self.assertEqual(call_args[2], "org.freedesktop.login1.Session")
            self.assertEqual(call_args[3], "SetBrightness")
            self.assertEqual(call_args[4].unpack(), ("backlight", "amdgpu_bl1", 500))


if __name__ == "__main__":
    unittest.main()
