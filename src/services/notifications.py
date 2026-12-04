"""Notification service integrating with existing daemon (mako) or Fabric Notifications."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from fabric.notifications import Notifications


def send_dbus_action_notification(
    *,
    app_name: str,
    summary: str,
    body: str,
    action_id: str,
    action_label: str,
    on_action: Callable[[], None],
    app_icon: str = "video-x-generic",
    timeout_ms: int = 8000,
) -> bool:
    """Send a freedesktop D-Bus notification with one clickable action button."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            "Notify",
            GLib.Variant(
                "(susssasa{sv}i)",
                (
                    app_name,
                    0,
                    app_icon,
                    summary,
                    body,
                    [action_id, action_label],
                    {"urgency": GLib.Variant("y", 1)},
                    timeout_ms,
                ),
            ),
            GLib.VariantType("(u)"),
            Gio.DBusCallFlags.NONE,
            1000,
            None,
        )
        notif_id = int(res.unpack()[0])
    except Exception:
        return False

    sub_holder: list[int | None] = [None]

    def _unsubscribe() -> None:
        sid = sub_holder[0]
        if sid is not None:
            sub_holder[0] = None
            try:
                bus.signal_unsubscribe(sid)
            except Exception:
                pass

    def _on_action_invoked(_conn, _sender, _path, _iface, _signal, params) -> None:
        try:
            invoked_id, invoked_key = params.unpack()
        except Exception:
            return
        if int(invoked_id) == notif_id and str(invoked_key) == action_id:
            _unsubscribe()
            try:
                on_action()
            except Exception:
                pass

    def _on_closed(_conn, _sender, _path, _iface, _signal, params) -> None:
        try:
            closed_id, _reason = params.unpack()
        except Exception:
            return
        if int(closed_id) == notif_id:
            _unsubscribe()

    sub_id = bus.signal_subscribe(
        "org.freedesktop.Notifications",
        "org.freedesktop.Notifications",
        "ActionInvoked",
        "/org/freedesktop/Notifications",
        None,
        Gio.DBusSignalFlags.NONE,
        _on_action_invoked,
    )
    closed_holder: list[int | None] = [None]

    def _cleanup_all() -> None:
        _unsubscribe()
        cid = closed_holder[0]
        if cid is not None:
            closed_holder[0] = None
            try:
                bus.signal_unsubscribe(cid)
            except Exception:
                pass

    def _on_action_wrapped(*args) -> None:
        try:
            invoked_id, invoked_key = args[5].unpack()
        except Exception:
            return
        if int(invoked_id) == notif_id and str(invoked_key) == action_id:
            _cleanup_all()
            try:
                on_action()
            except Exception:
                pass

    bus.signal_unsubscribe(sub_id)
    sub_holder[0] = bus.signal_subscribe(
        "org.freedesktop.Notifications",
        "org.freedesktop.Notifications",
        "ActionInvoked",
        "/org/freedesktop/Notifications",
        None,
        Gio.DBusSignalFlags.NONE,
        _on_action_wrapped,
    )
    closed_holder[0] = bus.signal_subscribe(
        "org.freedesktop.Notifications",
        "org.freedesktop.Notifications",
        "NotificationClosed",
        "/org/freedesktop/Notifications",
        None,
        Gio.DBusSignalFlags.NONE,
        lambda _c, _s, _p, _i, _sig, params: (
            _cleanup_all() if int(params.unpack()[0]) == notif_id else None
        ),
    )
    GLib.timeout_add_seconds(120, lambda: (_cleanup_all(), False)[1])
    return True


@dataclass
class NotificationRecord:
    """In-memory session notification entry (never persisted to disk or logged)."""

    local_id: int
    external_id: int | None
    app_name: str
    summary: str
    body: str
    urgency: str
    timestamp: float
    app_icon: str = ""
    icon_pixbuf: Any = None
    desktop_entry: str = ""
    sender_pid: int | None = None
    managed_by_shell: bool = False
    replaces_id: int | None = None
    action_label: str | None = None
    on_action: Callable[[], None] | None = None


def normalize_urgency(value: Any) -> str:
    """Normalize D-Bus/mako urgency values to low, normal, or critical."""
    if isinstance(value, str):
        lower = value.lower()
        if lower in ("low", "normal", "critical"):
            return lower
        return "normal"
    if value == 0:
        return "low"
    if value == 2:
        return "critical"
    return "normal"


def format_relative_timestamp(ts: float, now: float | None = None) -> str:
    """Format notification age cleanly without external dependencies."""
    if ts <= 0:
        return ""
    ref = time.time() if now is None else now
    delta = max(0, int(ref - ts))
    if delta < 10:
        return "just now"
    if delta < 60:
        return f"{delta}s ago"
    minutes = delta // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    return time.strftime("%x %H:%M", time.localtime(ts))


class NotificationService:
    """Captures notifications without competing for org.freedesktop.Notifications."""

    def __init__(
        self,
        *,
        history_limit: int = 50,
        mode: str = "auto",
        suppress_popups_when_external_daemon: bool = True,
        on_new: Callable[[NotificationRecord], None] | None = None,
        on_history_changed: Callable[[], None] | None = None,
    ):
        self.history_limit = max(1, history_limit)
        self.mode = mode
        self.suppress_popups_when_external_daemon = suppress_popups_when_external_daemon
        self._on_new = on_new
        self._on_history_changed = on_history_changed

        self.history: list[NotificationRecord] = []
        self._dismissed_stack: list[NotificationRecord] = []
        self._next_local_id = 1
        self._monitor_conn: Gio.DBusConnection | None = None
        self._filter_id: int | None = None
        self._daemon: Notifications | None = None
        self._daemon_handler_id: int | None = None
        self._daemon_removed_id: int | None = None
        self._active_daemon_notifs: dict[int, Any] = {}
        self.owns_daemon = False

        self._initialize()

    def should_popup(self) -> bool:
        """Return True if the island should display temporary notification popups."""
        if self.owns_daemon:
            return True
        return not self.suppress_popups_when_external_daemon

    def _next_id(self) -> int:
        val = self._next_local_id
        self._next_local_id += 1
        return val

    @staticmethod
    def _bus_has_owner() -> bool:
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", ("org.freedesktop.Notifications",)),
                GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return bool(res.unpack()[0])
        except Exception:
            return False

    def _initialize(self) -> None:
        has_owner = self._bus_has_owner()
        use_daemon = self.mode == "daemon" or (self.mode == "auto" and not has_owner)

        if use_daemon and not has_owner:
            try:
                self._daemon = Notifications()
                self._daemon_handler_id = self._daemon.connect(
                    "notification-added", self._on_fabric_notification
                )
                self._daemon_removed_id = self._daemon.connect(
                    "notification-removed", self._on_fabric_notification_removed
                )
                self.owns_daemon = True
                return
            except Exception:
                self._daemon = None

        if self.mode != "daemon":
            self._seed_from_mako()
            self._start_passive_monitor()

    def _seed_from_mako(self) -> None:
        if not shutil.which("makoctl"):
            return
        seen_ids: set[int] = set()
        raw_entries: list[dict[str, Any]] = []
        for subcmd in ("list", "history"):
            try:
                res = subprocess.run(
                    ["makoctl", subcmd, "-j"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                if res.returncode != 0 or not res.stdout.strip():
                    continue
                parsed = json.loads(res.stdout)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict):
                            raw_entries.append(item)
            except Exception:
                pass

        for item in raw_entries:
            ext_id = item.get("id")
            if isinstance(ext_id, int):
                if ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)
            record = NotificationRecord(
                local_id=self._next_id(),
                external_id=ext_id if isinstance(ext_id, int) else None,
                app_name=str(item.get("app_name") or "").strip(),
                summary=str(item.get("summary") or "").strip(),
                body=str(item.get("body") or "").strip(),
                urgency=normalize_urgency(item.get("urgency")),
                timestamp=0.0,
                app_icon=str(item.get("app_icon") or "").strip(),
                desktop_entry=str(item.get("desktop_entry") or "").strip(),
                managed_by_shell=False,
            )
            self.history.append(record)
            if len(self.history) >= self.history_limit:
                break

    def _start_passive_monitor(self) -> None:
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            conn = Gio.DBusConnection.new_for_address_sync(
                addr,
                Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None,
                None,
            )
            conn.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus.Monitoring",
                "BecomeMonitor",
                GLib.Variant(
                    "(asu)",
                    (["interface='org.freedesktop.Notifications',member='Notify'"], 0),
                ),
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            self._filter_id = conn.add_filter(self._on_dbus_message)
            self._monitor_conn = conn
        except Exception:
            self._monitor_conn = None

    def _lookup_sender_pid(self, sender: str | None) -> int | None:
        if not sender:
            return None
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "GetConnectionUnixProcessID",
                GLib.Variant("(s)", (sender,)),
                GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE,
                250,
                None,
            )
            return int(res.unpack()[0])
        except Exception:
            return None

    def _on_dbus_message(self, _conn, message, incoming: bool):
        if (
            incoming
            and message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
            and message.get_member() == "Notify"
        ):
            body = message.get_body()
            if body is not None and body.n_children() >= 7:
                app_name = str(body.get_child_value(0).get_string() or "").strip()
                replaces_id = int(body.get_child_value(1).get_uint32() or 0)
                app_icon = str(body.get_child_value(2).get_string() or "").strip()
                summary = str(body.get_child_value(3).get_string() or "").strip()
                notif_body = str(body.get_child_value(4).get_string() or "").strip()
                hints = body.get_child_value(6)
                urgency_val: Any = 1
                desktop_entry = ""
                image_path = ""
                if hints is not None:
                    if u := hints.lookup_value("urgency", None):
                        urgency_val = u.unpack()
                    if de := hints.lookup_value("desktop-entry", GLib.VariantType("s")):
                        desktop_entry = de.get_string()
                    if ip := hints.lookup_value("image-path", GLib.VariantType("s")):
                        image_path = ip.get_string()
                    elif ip2 := hints.lookup_value("image_path", GLib.VariantType("s")):
                        image_path = ip2.get_string()
                sender_pid = self._lookup_sender_pid(message.get_sender())
                record = NotificationRecord(
                    local_id=self._next_id(),
                    external_id=None,
                    app_name=app_name,
                    summary=summary,
                    body=notif_body,
                    urgency=normalize_urgency(urgency_val),
                    timestamp=time.time(),
                    app_icon=image_path or app_icon,
                    desktop_entry=desktop_entry,
                    sender_pid=sender_pid,
                    managed_by_shell=False,
                    replaces_id=replaces_id if replaces_id > 0 else None,
                )
                GLib.idle_add(self.push_record, record)
        return message

    def _on_fabric_notification_removed(self, _service, notif_id: int) -> None:
        self._active_daemon_notifs.pop(notif_id, None)

    def _on_fabric_notification(self, service, notif_id: int) -> None:
        notif = service.get_notification_from_id(notif_id) if hasattr(service, "get_notification_from_id") else None
        if notif is None and hasattr(service, "notifications"):
            notif = service.notifications.get(notif_id)
        if notif is None:
            return
        self._active_daemon_notifs[notif_id] = notif

        desktop_entry = ""
        sender_pid: int | None = None
        if hasattr(notif, "do_get_hint_entry"):
            try:
                de = notif.do_get_hint_entry("desktop-entry")
                if isinstance(de, str):
                    desktop_entry = de.strip()
            except Exception:
                pass
            try:
                sp = notif.do_get_hint_entry("sender-pid")
                if isinstance(sp, int) and sp > 0:
                    sender_pid = sp
            except Exception:
                pass

        icon_pixbuf = None
        app_icon = str(getattr(notif, "image_file", "") or getattr(notif, "app_icon", "") or "").strip()
        if not app_icon and getattr(notif, "image_pixmap", None) is not None:
            try:
                icon_pixbuf = notif.image_pixmap.as_pixbuf()
            except Exception:
                icon_pixbuf = None

        replaces = int(getattr(notif, "replaces_id", 0) or 0)
        record = NotificationRecord(
            local_id=self._next_id(),
            external_id=notif_id,
            app_name=str(notif.app_name or "").strip(),
            summary=str(notif.summary or "").strip(),
            body=str(notif.body or "").strip(),
            urgency=normalize_urgency(notif.urgency),
            timestamp=float(notif.time or time.time()),
            app_icon=app_icon,
            icon_pixbuf=icon_pixbuf,
            desktop_entry=desktop_entry,
            sender_pid=sender_pid,
            managed_by_shell=True,
            replaces_id=replaces if replaces > 0 else None,
        )
        self.push_record(record)

    def push_local_notification(
        self,
        *,
        app_name: str,
        summary: str,
        body: str = "",
        urgency: str = "normal",
        app_icon: str = "",
        action_label: str | None = None,
        on_action: Callable[[], None] | None = None,
    ) -> NotificationRecord:
        """Create and push an internal shell notification with an optional action callback."""
        record = NotificationRecord(
            local_id=self._next_id(),
            external_id=None,
            app_name=app_name,
            summary=summary,
            body=body,
            urgency=normalize_urgency(urgency),
            timestamp=time.time(),
            app_icon=app_icon,
            managed_by_shell=True,
            action_label=action_label,
            on_action=on_action,
        )
        self.push_record(record)
        return record

    def push_record(self, record: NotificationRecord) -> bool:
        """Insert a notification at the head of bounded session history and notify listeners."""
        if record.replaces_id is not None:
            self.history = [
                n for n in self.history if n.external_id != record.replaces_id
            ]
        self.history.insert(0, record)
        del self.history[self.history_limit :]
        if self._on_new is not None:
            self._on_new(record)
        if self._on_history_changed is not None:
            self._on_history_changed()
        return False

    def dismiss(self, local_id: int) -> None:
        """Remove a notification locally, save for restore, and request close when supported."""
        target = next((n for n in self.history if n.local_id == local_id), None)
        self.history = [n for n in self.history if n.local_id != local_id]

        if target is not None:
            stack = getattr(self, "_dismissed_stack", None)
            if stack is None:
                stack = []
                self._dismissed_stack = stack
            stack[:] = [n for n in stack if n.local_id != target.local_id]
            stack.append(target)
            if len(stack) > self.history_limit:
                del stack[: len(stack) - self.history_limit]

        if target is not None and target.external_id is not None:
            if target.managed_by_shell and target.external_id in self._active_daemon_notifs:
                try:
                    self._active_daemon_notifs.pop(target.external_id).close("dismissed-by-user")
                except Exception:
                    pass
            elif not target.managed_by_shell and shutil.which("makoctl"):
                try:
                    subprocess.Popen(
                        ["makoctl", "dismiss", "-n", str(target.external_id)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    pass

        if self._on_history_changed is not None:
            self._on_history_changed()

    def restore_last(self) -> NotificationRecord | None:
        """Restore the most recently dismissed notification back into session history."""
        stack = getattr(self, "_dismissed_stack", None)
        if not stack:
            return None
        record = stack.pop()
        self.history = [n for n in self.history if n.local_id != record.local_id]
        self.history.insert(0, record)
        del self.history[self.history_limit :]
        if self._on_new is not None:
            self._on_new(record)
        if self._on_history_changed is not None:
            self._on_history_changed()
        return record

    def clear_history(self) -> None:
        """Clear local session history and close shell-managed popups without touching unrelated ones."""
        for ext_id, notif in list(self._active_daemon_notifs.items()):
            try:
                notif.close("dismissed-by-user")
            except Exception:
                pass
            self._active_daemon_notifs.pop(ext_id, None)
        self.history.clear()
        if self._on_history_changed is not None:
            self._on_history_changed()

    def shutdown(self) -> None:
        """Release D-Bus filters and daemon handlers."""
        if self._monitor_conn is not None:
            if self._filter_id is not None:
                try:
                    self._monitor_conn.remove_filter(self._filter_id)
                except Exception:
                    pass
                self._filter_id = None
            try:
                self._monitor_conn.close(None)
            except Exception:
                pass
            self._monitor_conn = None

        if self._daemon is not None:
            for attr in ("_daemon_handler_id", "_daemon_removed_id"):
                hid = getattr(self, attr, None)
                if hid is not None:
                    try:
                        self._daemon.disconnect(hid)
                    except Exception:
                        pass
                    setattr(self, attr, None)
