"""Top-right Services tab views: single-char clickable header buttons + scrollable read-only details."""

from __future__ import annotations

import time
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box
from fabric.widgets.scrolledwindow import ScrolledWindow

from ..services.services import ServicesProvider, ServicesSnapshot
from ..state import EdgeTabMode
from .helpers import CenteredButton, clear_box, make_label, set_accessible_name
from .module_base import ModePresentation, ModuleContext
from .modules import _enable_native_smooth_scroll
from .shell import EdgeWidgetModule


def _host_char(name: str) -> str:
    cleaned = (name or "").strip()
    return cleaned[0].upper() if cleaned else "?"


def _network_status_class(snap: ServicesSnapshot) -> str:
    net = snap.network
    if net.is_good:
        return "good"
    if not net.available or (not net.connected and net.wireless_enabled is False):
        return "bad"
    return "neutral"


def _bluetooth_status_class(snap: ServicesSnapshot) -> str:
    bt = snap.bluetooth
    if bt.is_good:
        return "good"
    if not bt.available or bt.powered is False:
        return "bad"
    return "neutral"


def _wireguard_status_class(snap: ServicesSnapshot) -> str:
    wg = snap.wireguard
    if wg.is_good:
        return "good"
    return "bad"


def _host_status_class(reachable: bool | None) -> str:
    if reachable is True:
        return "good"
    if reachable is False:
        return "bad"
    return "neutral"


def _service_items(snap: ServicesSnapshot) -> list[tuple[str, str, str, str]]:
    items: list[tuple[str, str, str, str]] = [
        ("net", "\uf1eb", "Wi-Fi / Network", _network_status_class(snap)),
        ("bt", "\uf293", "Bluetooth", _bluetooth_status_class(snap)),
        ("wg", "\uf132", f"WireGuard ({snap.wireguard.interface})", _wireguard_status_class(snap)),
    ]
    for h in snap.hosts:
        items.append(
            (f"host:{h.name}", _host_char(h.name), f"{h.name} ({h.address})", _host_status_class(h.reachable))
        )
    return items


class ServicesHeaderView(Box):
    """Top row of clickable single-char service buttons (shared between PREVIEW and EXPANDED)."""

    def __init__(self, *, on_select_service: Callable[[str], None]):
        super().__init__(
            name="services-buttons-row",
            orientation="h",
            spacing=6,
            h_align="center",
            v_align="center",
        )
        self._on_select_service = on_select_service
        self._sig: tuple | None = None
        self._keys_sig: tuple | None = None
        self._buttons: dict[str, CenteredButton] = {}
        self._first_btn: CenteredButton | None = None

    def focus_first(self) -> None:
        if self._first_btn is not None:
            self._first_btn.grab_focus()

    @staticmethod
    def _sync_btn_classes(btn: CenteredButton, status_cls: str, *, selected: bool) -> None:
        ctx = btn.get_style_context()
        for cls in ("good", "bad", "neutral", "selected"):
            ctx.remove_class(cls)
        ctx.add_class(status_cls)
        if selected:
            ctx.add_class("selected")

    def refresh(self, snap: ServicesSnapshot, *, selected_key: str | None = None) -> bool:
        items = _service_items(snap)
        sig = (tuple((k, ch, status_cls) for k, ch, _tip, status_cls in items), selected_key)
        if sig == self._sig:
            return False
        self._sig = sig

        keys_sig = tuple((k, ch) for k, ch, _tip, _status in items)
        if keys_sig != self._keys_sig:
            self._keys_sig = keys_sig
            self._buttons.clear()
            self._first_btn = None
            clear_box(self)

            for key, ch, tip, status_cls in items:
                classes = ["svc-btn", status_cls]
                if key == selected_key:
                    classes.append("selected")
                btn = CenteredButton(
                    label=ch,
                    style_classes=classes,
                    on_clicked=lambda *_, k=key: self._on_select_service(k),
                )
                btn.set_tooltip_text(tip)
                set_accessible_name(btn, f"Inspect {tip}")
                if self._first_btn is None:
                    self._first_btn = btn
                self._buttons[key] = btn
                self.add(btn)

            self.show_all()
        else:
            for key, _ch, tip, status_cls in items:
                if btn := self._buttons.get(key):
                    self._sync_btn_classes(btn, status_cls, selected=(key == selected_key))
                    btn.set_tooltip_text(tip)
        return True


class ServicesDetailsView(Box):
    """Scrollable read-only detail container modelled on NotificationsSectionView."""

    def __init__(self, *, max_width: int = 346, max_height: int = 320):
        super().__init__(name="services-details-section", orientation="v", spacing=6)
        self._max_width = max(220, int(max_width))
        self._max_height = max(120, int(max_height))
        self._selected_key: str | None = None
        self._last_snap: ServicesSnapshot | None = None
        self._sig: tuple | None = None

        self.details_box = Box(orientation="v", spacing=6)
        self.scroll = ScrolledWindow(
            name="services-scroll",
            min_content_size=(min(280, self._max_width), 0),
            max_content_size=(self._max_width, self._max_height),
            propagate_width=True,
            propagate_height=True,
            kinetic_scroll=True,
            overlay_scroll=False,
            h_scrollbar_policy="never",
            v_scrollbar_policy="automatic",
            child=self.details_box,
        )
        _enable_native_smooth_scroll(self.scroll, self.details_box)
        self.set_size_request(min(320, self._max_width), -1)
        self.add(self.scroll)

    @property
    def selected_key(self) -> str | None:
        return self._selected_key

    def set_max_width(self, max_width: int) -> None:
        clamped = max(220, int(max_width))
        if clamped != self._max_width:
            self._max_width = clamped
            self.set_size_request(min(320, clamped), -1)
            self.scroll.set_min_content_width(min(280, clamped))
            self.scroll.set_max_content_width(clamped)

    def update_dynamic_height(self, safe_available_h: int) -> None:
        """Resize scroll viewport dynamically to fit wrapped content up to monitor bounds."""
        alloc_w = self.details_box.get_allocated_width()
        width = alloc_w if alloc_w >= 200 else min(320, self._max_width)
        _min_l, list_nat_h = self.details_box.get_preferred_height_for_width(width)
        cap = max(80, min(self._max_height, safe_available_h))
        target_h = max(1, min(list_nat_h, cap))
        self.scroll.set_min_content_height(0)
        self.scroll.set_max_content_height(target_h)
        self.scroll.set_min_content_height(target_h)

    def select_key(self, key: str | None) -> None:
        self._selected_key = key
        if self._last_snap is not None:
            self.refresh(self._last_snap, force=True)

    @staticmethod
    def _make_card(title: str, state_text: str, status_cls: str) -> tuple[Box, Box]:
        card = Box(orientation="v", spacing=4, style_classes=["svc-card", status_cls])
        top = Box(orientation="h", spacing=6, v_align="center")
        top.add(make_label(title, css_class="panel-title", h_expand=True))
        pill = make_label(state_text, css_class="state-pill")
        pill_cls = "online" if status_cls == "good" else ("offline" if status_cls == "bad" else "unknown")
        pill.get_style_context().add_class(pill_cls)
        top.add(pill)
        card.add(top)
        body = Box(orientation="v", spacing=2)
        card.add(body)
        return card, body

    def _build_card_for_key(self, key: str, snap: ServicesSnapshot) -> Box | None:
        if key == "net":
            net = snap.network
            if not net.available:
                badge = "UNAVAILABLE"
            elif net.is_good:
                badge = f"{net.connection_type.upper()} • ONLINE"
            elif net.connected:
                badge = f"{net.connection_type.upper()} • NO INTERNET"
            elif net.wireless_enabled is False:
                badge = "WIFI OFF"
            else:
                badge = "DISCONNECTED"

            card, body = self._make_card("Network / Wi-Fi", badge, _network_status_class(snap))
            if not net.available:
                body.add(make_label(net.error or "Unavailable", css_class="panel-muted", wrap=True, max_chars=38))
            else:
                radio = (
                    "Enabled"
                    if net.wireless_enabled is True
                    else ("Disabled" if net.wireless_enabled is False else "Unknown")
                )
                body.add(make_label(f"Wi-Fi radio: {radio}", css_class="panel-subtitle"))
                if net.connected:
                    if net.ssid:
                        sig_txt = f" ({net.signal_strength}%)" if net.signal_strength is not None else ""
                        body.add(make_label(f"SSID: {net.ssid}{sig_txt}", css_class="panel-subtitle", wrap=True, max_chars=38))
                    elif net.connection_name:
                        body.add(make_label(f"Connection: {net.connection_name}", css_class="panel-subtitle", wrap=True, max_chars=38))
                    body.add(make_label(f"Internet: {net.connectivity}", css_class="panel-muted"))
                    if net.ipv4:
                        body.add(make_label(f"IPv4: {net.ipv4}", css_class="panel-muted"))
                    if net.ipv6:
                        body.add(make_label(f"IPv6: {net.ipv6}", css_class="panel-muted", wrap=True, max_chars=38))
            return card

        if key == "bt":
            bt = snap.bluetooth
            if not bt.available:
                badge = "UNAVAILABLE"
            elif bt.is_good:
                badge = "CONNECTED"
            elif bt.powered:
                badge = "NO DEVICES"
            else:
                badge = "POWERED OFF"

            card, body = self._make_card("Bluetooth", badge, _bluetooth_status_class(snap))
            if not bt.available:
                body.add(make_label(bt.error or "Unavailable", css_class="panel-muted", wrap=True, max_chars=38))
            else:
                disc = "Yes" if bt.discoverable else "No"
                body.add(make_label(f"Adapter: {bt.adapter_name or 'Default'} • Discoverable: {disc}", css_class="panel-subtitle", wrap=True, max_chars=38))
                if bt.connected_devices:
                    body.add(make_label(f"Connected: {', '.join(bt.connected_devices)}", css_class="panel-muted", wrap=True, max_chars=38))
                else:
                    body.add(make_label("Connected: None", css_class="panel-muted"))
            return card

        if key == "wg":
            wg = snap.wireguard
            badge = "UNAVAILABLE" if not wg.available else ("TUNNEL UP" if wg.is_up else "DOWN")
            card, body = self._make_card(f"WireGuard ({wg.interface})", badge, _wireguard_status_class(snap))
            if not wg.available:
                body.add(make_label(wg.error or "Unavailable", css_class="panel-muted", wrap=True, max_chars=38))
            else:
                if wg.address:
                    body.add(make_label(f"Address: {wg.address}", css_class="panel-subtitle"))
                if wg.listen_port:
                    body.add(make_label(f"Listen port: {wg.listen_port}", css_class="panel-muted"))
                if wg.peers:
                    for peer in wg.peers:
                        ep = peer.endpoint or "dynamic endpoint"
                        hs = "handshake ok" if peer.latest_handshake_epoch else "no handshake"
                        body.add(make_label(f"Peer {peer.public_key[:10]}… • {ep} ({hs})", css_class="panel-muted", wrap=True, max_chars=38))
                elif wg.detail:
                    body.add(make_label(wg.detail, css_class="panel-muted", wrap=True, max_chars=38))
            return card

        if key.startswith("host:"):
            target = key.split(":", 1)[1]
            host = next((h for h in snap.hosts if h.name == target), None)
            if host is None:
                return None
            if host.probing:
                badge = "PROBING…"
            elif host.reachable is True:
                badge = "REACHABLE"
            elif host.reachable is False:
                badge = "UNREACHABLE"
            else:
                badge = "UNKNOWN"
            card, body = self._make_card(f"Host: {host.name}", badge, _host_status_class(host.reachable))
            body.add(make_label(f"Tunnel IP: {host.address}", css_class="panel-subtitle"))
            if host.reachable is True and host.latency_ms is not None:
                body.add(make_label(f"Latency: {host.latency_ms:.1f} ms", css_class="panel-muted"))
            elif host.error:
                body.add(make_label(host.error, css_class="panel-muted", wrap=True, max_chars=38))
            elif host.last_checked_at is not None:
                age = max(0, int(time.time() - host.last_checked_at))
                body.add(make_label(f"Checked {age}s ago", css_class="panel-muted"))
            else:
                body.add(make_label("Not yet probed", css_class="panel-muted"))
            return card

        return None

    def refresh(self, snap: ServicesSnapshot, *, force: bool = False) -> bool:
        self._last_snap = snap
        active_key = self._selected_key or "net"
        sig = (snap, active_key)
        if not force and sig == self._sig:
            return False
        self._sig = sig
        clear_box(self.details_box)

        card = self._build_card_for_key(active_key, snap)
        if card is not None:
            self.details_box.add(card)
        else:
            self.details_box.add(make_label("Select a service above", css_class="panel-muted"))

        self.details_box.show_all()
        self.scroll.show()
        return True


class ServicesModule(EdgeWidgetModule):
    """Modular Services widget populating the shared IslandModuleWindow."""

    module_id = "services"
    expandable = True

    def __init__(self):
        self._ctx: ModuleContext | None = None
        self.provider: ServicesProvider | None = None
        self.header: ServicesHeaderView | None = None
        self.details: ServicesDetailsView | None = None
        self._state_getter = None

    def bind_state_getter(self, getter: Callable[[], EdgeTabMode]) -> None:
        self._state_getter = getter

    def _is_expanded(self) -> bool:
        if self._state_getter is None:
            return False
        return self._state_getter() == EdgeTabMode.EXPANDED

    def _on_select_service(self, key: str) -> None:
        if self._ctx is None or self.details is None or self.header is None or self.provider is None:
            return
        if self._is_expanded() and self.details.selected_key == key:
            self.details.select_key(None)
            self.header.refresh(self.provider.snapshot(), selected_key=None)
            self._ctx.show_preview()
            return

        self.details.select_key(key)
        self.header.refresh(self.provider.snapshot(), selected_key=key)
        if key.startswith("host:"):
            self.provider.probe_single_host_async(key.split(":", 1)[1])
        if not self._is_expanded():
            self._ctx.open_expanded()
        else:
            self._ctx.schedule_size_sync()

    def _on_services_changed(self, snap: ServicesSnapshot) -> None:
        changed = False
        if self.header is not None and self.details is not None:
            sel = self.details.selected_key if self._is_expanded() else None
            changed = self.header.refresh(snap, selected_key=sel) or changed
        if self.details is not None:
            changed = self.details.refresh(snap) or changed
        if changed and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def describe_snapshot(self, snapshot, prev_mode: str | None) -> ModePresentation:
        pres = super().describe_snapshot(snapshot, prev_mode)
        mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
        if prev_mode == "expanded" and mode_val != "expanded":
            if self.header is not None and self.provider is not None:
                self.header.refresh(self.provider.snapshot(), selected_key=None)
        return pres

    def build_preview(self, ctx: ModuleContext) -> ServicesHeaderView:
        self._ctx = ctx
        self.header = ServicesHeaderView(on_select_service=self._on_select_service)
        return self.header

    def build_expanded(self, ctx: ModuleContext) -> ServicesDetailsView:
        self._ctx = ctx
        tc = ctx.tab_config
        cfg = ctx.config
        self.details = ServicesDetailsView(
            max_width=tc.max_expanded_width - 2 * (cfg.expanded_shell_padding_x + cfg.border_width),
            max_height=max(140, tc.max_expanded_height - 100),
        )
        self.provider = ServicesProvider(
            remote_hosts=cfg.remote_hosts,
            exclude_self_host=cfg.exclude_self_host,
            on_change=self._on_services_changed,
        )
        self._on_services_changed(self.provider.snapshot())
        self.provider.start()
        return self.details

    def prepare_expand(self) -> None:
        if self.details is not None and self.header is not None and self.provider is not None:
            sel = self.details.selected_key or "net"
            self.details.select_key(sel)
            self.header.refresh(self.provider.snapshot(), selected_key=sel)

    def get_scroll_widget(self) -> Gtk.ScrolledWindow | None:
        return self.details.scroll if self.details is not None else None

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if self.details is not None:
            self.details.update_dynamic_height(safe_available_h)

    def on_apply_constraints(self, safe_max_w: int, _safe_max_h: int) -> None:
        if self.details is not None and self._ctx is not None:
            cfg = self._ctx.config
            inner = max(220, safe_max_w - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))
            self.details.set_max_width(inner)

    def on_before_preview(self) -> None:
        if self.provider is not None:
            self.provider.refresh_all(probe_hosts=True)

    def on_before_expand(self) -> None:
        if self.provider is not None:
            self.provider.refresh_all(probe_hosts=True)

    def on_focus_first(self) -> None:
        if self.header is not None:
            self.header.focus_first()

    def on_collapse_to_bump(self) -> None:
        if self.details is not None and self.header is not None and self.provider is not None:
            self.details.select_key(None)
            self.header.refresh(self.provider.snapshot(), selected_key=None)

    def shutdown(self) -> None:
        if self.provider is not None:
            self.provider.shutdown()
