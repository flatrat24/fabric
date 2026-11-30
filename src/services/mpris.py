"""Pure D-Bus MPRIS media service without external CLI polling or remote artwork fetches."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import unquote, urlparse

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

MPRIS_PREFIX = "org.mpris.MediaPlayer2."
MPRIS_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT_IFACE = "org.mpris.MediaPlayer2"
MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"


@dataclass(frozen=True)
class MprisSourceSummary:
    """Compact summary of an active (Playing/Paused) MPRIS player source."""

    bus_name: str
    player_name: str
    playback_status: str
    title: str
    artist: str
    selected: bool = False


@dataclass(frozen=True)
class MprisState:
    """Snapshot of the selected MPRIS player and all active sources."""

    has_player: bool = False
    bus_name: str = ""
    player_name: str = ""
    desktop_entry: str = ""
    pid: int | None = None
    playback_status: str = "Stopped"  # "Playing" | "Paused" | "Stopped"
    title: str = ""
    artist: str = ""
    artwork_path: str | None = None
    track_id: str = ""
    length_us: int = 0
    position_us: int = 0
    can_go_previous: bool = False
    can_go_next: bool = False
    can_play: bool = False
    can_pause: bool = False
    can_seek: bool = False
    sources: tuple[MprisSourceSummary, ...] = ()


def extract_local_artwork_path(art_url: str | None) -> str | None:
    """Return a local file path for `file://` or plain paths; ignore remote URLs."""
    if not art_url:
        return None
    raw = art_url.strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme == "file":
        path = unquote(parsed.path)
        return path if path and os.path.isfile(path) else None
    if parsed.scheme == "" and os.path.isfile(raw):
        return raw
    return None


def format_duration_us(microseconds: int) -> str:
    """Format microsecond media timestamps as M:SS or H:MM:SS."""
    total_sec = max(0, int(microseconds // 1_000_000))
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def choose_active_player(
    players: dict[str, dict[str, Any]],
    preferred_bus_name: str | None = None,
) -> str | None:
    """Keep preferred active player if still Playing/Paused, else prefer Playing then most recent Paused."""
    active_names = {
        name for name, data in players.items() if data.get("status", "Stopped") in ("Playing", "Paused")
    }
    if preferred_bus_name and preferred_bus_name in active_names:
        return preferred_bus_name

    playing: list[tuple[float, str]] = []
    paused: list[tuple[float, str]] = []
    for name in active_names:
        data = players[name]
        status = data.get("status", "Stopped")
        updated = float(data.get("updated_at", 0.0))
        if status == "Playing":
            playing.append((updated, name))
        elif status == "Paused":
            paused.append((updated, name))
    if playing:
        playing.sort(reverse=True)
        return playing[0][1]
    if paused:
        paused.sort(reverse=True)
        return paused[0][1]
    return None


def build_active_sources(
    players: dict[str, dict[str, Any]],
    selected_bus_name: str | None,
) -> tuple[MprisSourceSummary, ...]:
    """Return deterministic list of all active (Playing/Paused) sources."""
    rows: list[tuple[int, str, str, MprisSourceSummary]] = []
    for bus_name, data in players.items():
        status = str(data.get("status") or "Stopped")
        if status not in ("Playing", "Paused"):
            continue
        identity = str(data.get("identity") or bus_name)
        summary = MprisSourceSummary(
            bus_name=bus_name,
            player_name=identity,
            playback_status=status,
            title=str(data.get("title") or "").strip(),
            artist=str(data.get("artist") or "").strip(),
            selected=(bus_name == selected_bus_name),
        )
        rank = 0 if status == "Playing" else 1
        rows.append((rank, identity.lower(), bus_name, summary))
    rows.sort(key=lambda item: (item[0], item[1], item[2]))
    return tuple(item[3] for item in rows)


def detect_mpris_event(
    *,
    state: MprisState,
    known_active_buses: set[str],
    prev_signature: tuple[str, str, str, str, str] | None,
) -> tuple[bool, set[str], tuple[str, str, str, str, str] | None]:
    """Detect source addition, play/pause transitions, or track changes for popup display."""
    active_buses = {s.bus_name for s in state.sources}
    added_buses = active_buses - known_active_buses
    if not state.has_player or state.playback_status == "Stopped":
        return False, active_buses, None

    sig = (state.bus_name, state.playback_status, state.track_id, state.title, state.artist)
    has_displayable = bool(state.title or state.artist or state.player_name)
    should_emit = has_displayable and (bool(added_buses) or sig != prev_signature)
    return should_emit, active_buses, sig


class MprisService:
    """Tracks all MPRIS players over session D-Bus and selects one active player."""

    def __init__(
        self,
        on_state_changed: Callable[[MprisState], None] | None = None,
        on_meaningful_event: Callable[[MprisState], None] | None = None,
    ):
        self._on_state_changed = on_state_changed
        self._on_meaningful_event = on_meaningful_event
        self._bus: Gio.DBusConnection | None = None
        self._name_sub_id: int | None = None
        self._players: dict[str, dict[str, Any]] = {}
        self._active_bus_name: str | None = None
        self._manual_bus_name: str | None = None
        self._known_active_buses: set[str] = set()
        self._last_announced_signature: tuple[str, str, str, str, str] | None = None
        self._ready = False

        self._connect_bus()

    def _connect_bus(self) -> None:
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception:
            self._bus = None
            return

        self._name_sub_id = self._bus.signal_subscribe(
            "org.freedesktop.DBus",
            "org.freedesktop.DBus",
            "NameOwnerChanged",
            "/org/freedesktop/DBus",
            None,
            Gio.DBusSignalFlags.NONE,
            self._on_name_owner_changed,
        )

        try:
            res = self._bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                GLib.VariantType("(as)"),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            names = res.unpack()[0]
            for name in names:
                if name.startswith(MPRIS_PREFIX):
                    self._add_player(name)
        except Exception:
            pass

        self._ready = True
        self._recompute_active(emit_event=False)

    def _on_name_owner_changed(
        self, _conn, _sender, _path, _iface, _signal, params: GLib.Variant
    ) -> None:
        name, _old_owner, new_owner = params.unpack()
        if not name.startswith(MPRIS_PREFIX):
            return
        if new_owner:
            self._add_player(name)
        else:
            self._remove_player(name)

    def _add_player(self, bus_name: str) -> None:
        if self._bus is None or bus_name in self._players:
            return
        try:
            player_proxy = Gio.DBusProxy.new_sync(
                self._bus,
                Gio.DBusProxyFlags.NONE,
                None,
                bus_name,
                MPRIS_PATH,
                MPRIS_PLAYER_IFACE,
                None,
            )
            root_proxy = Gio.DBusProxy.new_sync(
                self._bus,
                Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
                None,
                bus_name,
                MPRIS_PATH,
                MPRIS_ROOT_IFACE,
                None,
            )
        except Exception:
            return

        identity = self._read_identity(root_proxy, bus_name)
        desktop_entry = self._read_desktop_entry(root_proxy, bus_name)
        pid = self._read_bus_pid(self._bus, bus_name)
        entry: dict[str, Any] = {
            "proxy": player_proxy,
            "root_proxy": root_proxy,
            "identity": identity,
            "desktop_entry": desktop_entry,
            "pid": pid,
            "updated_at": time.time(),
            "status": "Stopped",
            "title": "",
            "artist": "",
            "artwork_path": None,
            "track_id": "",
            "length_us": 0,
            "position_us": 0,
            "can_go_previous": False,
            "can_go_next": False,
            "can_play": False,
            "can_pause": False,
            "can_seek": False,
            "prop_sig": None,
            "dbus_sig": None,
        }
        entry["prop_sig"] = player_proxy.connect(
            "g-properties-changed",
            lambda _p, changed, _inv, bn=bus_name: self._on_props_changed(bn, changed),
        )
        entry["dbus_sig"] = player_proxy.connect(
            "g-signal",
            lambda _p, _s, sig_name, params, bn=bus_name: self._on_player_signal(
                bn, sig_name, params
            ),
        )
        self._players[bus_name] = entry
        self._sync_player_from_proxy(bus_name)
        self._recompute_active(emit_event=self._ready)

    def _remove_player(self, bus_name: str) -> None:
        entry = self._players.pop(bus_name, None)
        if not entry:
            return
        proxy = entry.get("proxy")
        if proxy is not None:
            for key in ("prop_sig", "dbus_sig"):
                if sig_id := entry.get(key):
                    try:
                        proxy.disconnect(sig_id)
                    except Exception:
                        pass
        self._recompute_active(emit_event=False)

    @staticmethod
    def _read_identity(root_proxy: Gio.DBusProxy, bus_name: str) -> str:
        try:
            res = root_proxy.get_connection().call_sync(
                bus_name,
                MPRIS_PATH,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", (MPRIS_ROOT_IFACE, "Identity")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                300,
                None,
            )
            val = res.get_child_value(0).get_variant().get_string()
            if val:
                return val
        except Exception:
            pass
        short = bus_name.removeprefix(MPRIS_PREFIX).split(".")[0]
        return short.capitalize()

    @staticmethod
    def _read_desktop_entry(root_proxy: Gio.DBusProxy, bus_name: str) -> str:
        try:
            res = root_proxy.get_connection().call_sync(
                bus_name,
                MPRIS_PATH,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", (MPRIS_ROOT_IFACE, "DesktopEntry")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                300,
                None,
            )
            val = res.get_child_value(0).get_variant().get_string()
            if val:
                return val.strip()
        except Exception:
            pass
        return ""

    @staticmethod
    def _read_bus_pid(bus: Gio.DBusConnection | None, bus_name: str) -> int | None:
        if bus is None:
            return None
        try:
            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "GetConnectionUnixProcessID",
                GLib.Variant("(s)", (bus_name,)),
                GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE,
                300,
                None,
            )
            pid = int(res.unpack()[0])
            return pid if pid > 0 else None
        except Exception:
            return None

    @staticmethod
    def _cached_prop(proxy: Gio.DBusProxy, name: str, default: Any = None) -> Any:
        val = proxy.get_cached_property(name)
        if val is None:
            return default
        try:
            return val.unpack()
        except Exception:
            return default

    def _sync_player_from_proxy(self, bus_name: str) -> None:
        entry = self._players.get(bus_name)
        if not entry:
            return
        proxy: Gio.DBusProxy = entry["proxy"]

        status = str(self._cached_prop(proxy, "PlaybackStatus", "Stopped") or "Stopped")
        meta = self._cached_prop(proxy, "Metadata", {}) or {}
        if not isinstance(meta, dict):
            meta = {}

        title = str(meta.get("xesam:title") or "").strip()
        artists = meta.get("xesam:artist")
        if isinstance(artists, (list, tuple)):
            artist = ", ".join(str(a).strip() for a in artists if str(a).strip())
        elif isinstance(artists, str):
            artist = artists.strip()
        else:
            artist = ""

        art_path = extract_local_artwork_path(meta.get("mpris:artUrl"))
        track_id = str(meta.get("mpris:trackid") or "")
        length_us = int(meta.get("mpris:length") or 0)
        position_us = int(self._cached_prop(proxy, "Position", 0) or 0)

        entry.update(
            {
                "status": status,
                "title": title,
                "artist": artist,
                "artwork_path": art_path,
                "track_id": track_id,
                "length_us": max(0, length_us),
                "position_us": max(0, position_us),
                "can_go_previous": bool(self._cached_prop(proxy, "CanGoPrevious", False)),
                "can_go_next": bool(self._cached_prop(proxy, "CanGoNext", False)),
                "can_play": bool(self._cached_prop(proxy, "CanPlay", False)),
                "can_pause": bool(self._cached_prop(proxy, "CanPause", False)),
                "can_seek": bool(self._cached_prop(proxy, "CanSeek", False)),
            }
        )

    def _on_props_changed(self, bus_name: str, changed: GLib.Variant) -> None:
        entry = self._players.get(bus_name)
        if not entry:
            return
        changed_dict = changed.unpack() if changed is not None else {}
        if not isinstance(changed_dict, dict):
            return
        meaningful_keys = {"PlaybackStatus", "Metadata"}
        if meaningful_keys.intersection(changed_dict.keys()):
            entry["updated_at"] = time.time()
        self._sync_player_from_proxy(bus_name)
        self._recompute_active(emit_event=bool(meaningful_keys.intersection(changed_dict.keys())))

    def _on_player_signal(self, bus_name: str, sig_name: str, params: GLib.Variant) -> None:
        if sig_name == "Seeked" and bus_name in self._players and params is not None:
            try:
                pos = int(params.unpack()[0])
                self._players[bus_name]["position_us"] = max(0, pos)
                if bus_name == self._active_bus_name and self._on_state_changed:
                    self._on_state_changed(self.get_state())
            except Exception:
                pass

    def select_player(self, bus_name: str) -> None:
        """Manually select an active player source without triggering a popup event."""
        entry = self._players.get(bus_name)
        if not entry or entry.get("status") not in ("Playing", "Paused"):
            return
        self._manual_bus_name = bus_name
        self._recompute_active(emit_event=False)

    def _recompute_active(self, *, emit_event: bool) -> None:
        selected = choose_active_player(self._players, preferred_bus_name=self._manual_bus_name)
        if self._manual_bus_name and selected != self._manual_bus_name:
            self._manual_bus_name = None
        self._active_bus_name = selected
        state = self.get_state()

        if self._on_state_changed is not None:
            self._on_state_changed(state)

        should_emit, new_buses, new_sig = detect_mpris_event(
            state=state,
            known_active_buses=self._known_active_buses,
            prev_signature=self._last_announced_signature,
        )
        self._known_active_buses = new_buses

        if not state.has_player or state.playback_status == "Stopped":
            self._last_announced_signature = None
            return

        if emit_event and self._ready and should_emit:
            self._last_announced_signature = new_sig
            if self._on_meaningful_event is not None:
                self._on_meaningful_event(state)
        elif not emit_event and self._last_announced_signature is None:
            self._last_announced_signature = new_sig

    def refresh_position(self) -> MprisState:
        """Query live position from the active player while visible."""
        if self._bus is not None and self._active_bus_name in self._players:
            entry = self._players[self._active_bus_name]
            try:
                res = self._bus.call_sync(
                    self._active_bus_name,
                    MPRIS_PATH,
                    "org.freedesktop.DBus.Properties",
                    "Get",
                    GLib.Variant("(ss)", (MPRIS_PLAYER_IFACE, "Position")),
                    GLib.VariantType("(v)"),
                    Gio.DBusCallFlags.NONE,
                    250,
                    None,
                )
                pos = int(res.get_child_value(0).get_variant().unpack())
                entry["position_us"] = max(0, pos)
            except Exception:
                pass
        return self.get_state()

    def get_state(self) -> MprisState:
        """Return immutable snapshot of the active player and all active sources."""
        sources = build_active_sources(self._players, self._active_bus_name)
        if not self._active_bus_name or self._active_bus_name not in self._players:
            return MprisState(sources=sources)
        entry = self._players[self._active_bus_name]
        if entry["status"] == "Stopped":
            return MprisState(sources=sources)
        return MprisState(
            has_player=True,
            bus_name=self._active_bus_name,
            player_name=entry["identity"],
            desktop_entry=entry.get("desktop_entry", ""),
            pid=entry.get("pid"),
            playback_status=entry["status"],
            title=entry["title"],
            artist=entry["artist"],
            artwork_path=entry["artwork_path"],
            track_id=entry["track_id"],
            length_us=entry["length_us"],
            position_us=entry["position_us"],
            can_go_previous=entry["can_go_previous"],
            can_go_next=entry["can_go_next"],
            can_play=entry["can_play"],
            can_pause=entry["can_pause"],
            can_seek=entry["can_seek"],
            sources=sources,
        )

    def _call_player(self, method: str, params: GLib.Variant | None = None) -> None:
        if self._bus is None or not self._active_bus_name:
            return
        try:
            self._bus.call(
                self._active_bus_name,
                MPRIS_PATH,
                MPRIS_PLAYER_IFACE,
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                500,
                None,
                None,
            )
        except Exception:
            pass

    def play_pause(self) -> None:
        state = self.get_state()
        if state.has_player and (state.can_play or state.can_pause):
            self._call_player("PlayPause")

    def previous(self) -> None:
        state = self.get_state()
        if state.has_player and state.can_go_previous:
            self._call_player("Previous")

    def next(self) -> None:
        state = self.get_state()
        if state.has_player and state.can_go_next:
            self._call_player("Next")

    def seek_to_fraction(self, fraction: float) -> None:
        state = self.get_state()
        if not state.has_player or not state.can_seek or state.length_us <= 0:
            return
        target_us = int(max(0.0, min(1.0, fraction)) * state.length_us)
        if state.track_id and state.track_id.startswith("/"):
            self._call_player("SetPosition", GLib.Variant("(ox)", (state.track_id, target_us)))
        else:
            delta_us = target_us - state.position_us
            self._call_player("Seek", GLib.Variant("(x)", (delta_us,)))

    def shutdown(self) -> None:
        """Unsubscribe D-Bus signal handlers."""
        if self._bus is not None and self._name_sub_id is not None:
            try:
                self._bus.signal_unsubscribe(self._name_sub_id)
            except Exception:
                pass
            self._name_sub_id = None
        for bus_name in list(self._players.keys()):
            self._remove_player(bus_name)
