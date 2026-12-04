"""Notifications widget module: count + latest summary preview, and direct scrollable card list."""

from __future__ import annotations

import time
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box

from ..services.notifications import NotificationRecord, NotificationService
from .elements import (
    UIButton,
    UICard,
    UIPill,
    UIScrollArea,
    UIText,
    clear_container,
)
from .module_base import ModePresentation, ModuleContext
from .modules import build_notification_card, format_notification_meta
from .shell import EdgeWidgetModule


class NotificationsPreviewView(Box):
    """Preview/header showing unread count, latest notification summary, and clear button."""

    def __init__(
        self,
        *,
        on_clear: Callable[[], None],
        max_width: int = 340,
    ):
        super().__init__(
            name="notifications-preview-root",
            orientation="h",
            spacing=8,
            h_align="fill",
            v_align="center",
        )
        self._on_clear = on_clear
        self._sig: tuple | None = None
        self.set_size_request(min(240, max_width), -1)

        self.count_pill = UIPill("0", variant="active", style_classes=["notif-count-pill"])
        self.summary_lbl = UIText(
            "no notifications",
            role="title",
            ellipsize=True,
            max_chars=30,
            h_expand=True,
        )
        self.clear_btn = UIButton(
            label="\uf1f8",
            variant="compact",
            style_classes=["danger"],
            tooltip="Clear notification history",
            accessible_name="Clear notification history",
            on_clicked=lambda *_: self._on_clear(),
        )
        self.clear_btn.set_sensitive(False)

        self.add(self.count_pill)
        self.add(self.summary_lbl)
        self.add(self.clear_btn)
        self.show_all()

    def refresh(self, records: list[NotificationRecord]) -> bool:
        latest = records[0] if records else None
        sig = (
            len(records),
            latest.local_id if latest else None,
            latest.summary if latest else "",
            latest.app_name if latest else "",
            latest.urgency if latest else "",
        )
        if sig == self._sig:
            return False
        self._sig = sig

        count = len(records)
        self.count_pill.set_text(str(count))
        if latest is None:
            self.count_pill.set_variant("unknown")
            self.summary_lbl.set_label("no notifications")
            self.clear_btn.set_sensitive(False)
        else:
            self.count_pill.set_variant("urgent" if latest.urgency == "critical" else "active")
            text = latest.summary or latest.body or latest.app_name or "notification"
            self.summary_lbl.set_label(text)
            self.clear_btn.set_sensitive(True)
        return True


class NotificationsExpandedView(Box):
    """Direct scrollable notification list (no collapsible dropdown wrapper)."""

    CARD_MAX_HEIGHT = 190

    def __init__(
        self,
        *,
        on_open_app: Callable[[NotificationRecord], None],
        on_dismiss: Callable[[int], None],
        can_open_app: Callable[[NotificationRecord], bool] | None = None,
        max_width: int = 420,
        card_width: int | None = None,
        max_height: int = 420,
    ):
        super().__init__(
            name="notifications-expanded-section",
            orientation="v",
            spacing=6,
            h_align="fill",
            v_align="start",
        )
        self._on_open_app = on_open_app
        self._on_dismiss = on_dismiss
        self._can_open_app = can_open_app
        self._max_width = max(240, int(max_width))
        self._card_width = max(240, int(card_width if card_width is not None else self._max_width - 8))
        self._max_height = max(120, int(max_height))
        self._cards: list[Gtk.Widget] = []
        self._card_items: list[tuple[NotificationRecord, UIText, Gtk.Widget]] = []
        self._rendered_signature: tuple[tuple[int, str, str, str], ...] | None = None

        self.list_box = Box(orientation="v", spacing=4)
        self.scroll = UIScrollArea(
            self.list_box,
            orientation="v",
            name="notif-scroll",
            min_width=self._max_width,
            min_height=0,
            max_width=self._max_width,
            max_height=self._max_height,
            propagate_width=True,
            propagate_height=True,
            style_classes=["card-list-scroll"],
        )
        self.add(self.scroll)

    def set_max_width(self, max_width: int) -> None:
        clamped = max(240, int(max_width))
        if clamped != self._max_width:
            self._max_width = clamped
            self.scroll.set_bounds(min_width=clamped, max_width=clamped)

    def update_dynamic_height(self, safe_available_h: int) -> None:
        alloc_w = self.list_box.get_allocated_width()
        width = alloc_w if alloc_w >= 220 else self._max_width
        _mn, nat_h = self.list_box.get_preferred_height_for_width(width)
        cap = max(80, min(self._max_height, safe_available_h))
        target_h = max(32, min(nat_h, cap))
        self.scroll.set_bounds(min_height=target_h, max_height=target_h)

    def focus_first(self) -> None:
        if self._cards:
            self._cards[0].grab_focus()

    def _can_open(self, rec: NotificationRecord) -> bool:
        if self._can_open_app is not None:
            return bool(self._can_open_app(rec))
        return bool(rec.desktop_entry)

    def _build_card(self, rec: NotificationRecord, index: int, now: float) -> tuple[UICard, UIText]:
        can_open = self._can_open(rec)
        click_cb = rec.on_action if rec.on_action is not None else ((lambda r=rec: self._on_open_app(r)) if can_open else None)
        card, meta_lbl = build_notification_card(
            rec,
            now=now,
            can_open=can_open,
            on_open_app=self._on_open_app,
            on_dismiss=self._on_dismiss,
            on_text_click=click_cb,
            focusable=True,
            card_width=self._card_width,
            max_height=self.CARD_MAX_HEIGHT,
        )
        card.connect("key-press-event", lambda _w, ev, i=index, r=rec: self._on_card_key(i, r, ev))
        return card, meta_lbl

    def _on_card_key(self, index: int, rec: NotificationRecord, event) -> bool:
        key = event.keyval
        if key == Gdk.KEY_Down and self._cards:
            self._cards[(index + 1) % len(self._cards)].grab_focus()
            return True
        if key == Gdk.KEY_Up and self._cards:
            self._cards[(index - 1) % len(self._cards)].grab_focus()
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            if rec.on_action is not None:
                rec.on_action()
                return True
            if self._can_open(rec):
                self._on_open_app(rec)
                return True
            return False
        if key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            self._on_dismiss(rec.local_id)
            return True
        return False

    def refresh(self, records: list[NotificationRecord]) -> bool:
        if not records:
            if self._rendered_signature == ():
                return False
            self._rendered_signature = ()
            clear_container(self.list_box)
            self._cards.clear()
            self._card_items.clear()
            self.list_box.add(UIText("no notifications", role="muted", xalign=0.5))
            self.list_box.show_all()
            self.scroll.show()
            return True

        sig = tuple((r.local_id, r.app_name, r.summary, r.body) for r in records)
        now = time.time()

        if sig == self._rendered_signature:
            for rec, meta_lbl, _card in self._card_items:
                meta_lbl.set_label(format_notification_meta(rec, now))
            return False

        focused_id: int | None = None
        toplevel = self.get_toplevel()
        focused_widget = toplevel.get_focus() if isinstance(toplevel, Gtk.Window) else None
        if focused_widget is not None:
            for rec, _meta_lbl, card in self._card_items:
                if focused_widget is card or focused_widget.is_ancestor(card):
                    focused_id = rec.local_id
                    break

        self._rendered_signature = sig
        restore_card: Gtk.Widget | None = None

        def _rebuild() -> None:
            nonlocal restore_card
            clear_container(self.list_box)
            self._cards.clear()
            self._card_items.clear()
            for idx, rec in enumerate(records):
                card, meta_lbl = self._build_card(rec, idx, now)
                self._cards.append(card)
                self._card_items.append((rec, meta_lbl, card))
                self.list_box.add(card)
                if focused_id is not None and rec.local_id == focused_id:
                    restore_card = card
            self.list_box.show_all()
            self.scroll.show()

        self.scroll.preserve_scroll_during(_rebuild)
        if restore_card is not None:
            restore_card.grab_focus()
        return True


class NotificationsModule(EdgeWidgetModule):
    """Standalone Notifications widget module (left of center)."""

    module_id = "notifications"
    has_preview = True
    expandable = True

    def __init__(
        self,
        *,
        notif_service: NotificationService | None = None,
    ):
        self._ctx: ModuleContext | None = None
        self.notif_service = notif_service
        self._owns_service = notif_service is None
        self.preview_view: NotificationsPreviewView | None = None
        self.expanded_view: NotificationsExpandedView | None = None

    def bind_service(self, service: NotificationService) -> None:
        self.notif_service = service
        self._owns_service = False
        self.refresh_from_service()

    def refresh_from_service(self) -> None:
        if self.notif_service is None:
            return
        records = self.notif_service.history
        changed = False
        if self.preview_view is not None:
            changed = self.preview_view.refresh(records) or changed
        if self.expanded_view is not None:
            changed = self.expanded_view.refresh(records) or changed
        if changed and self._ctx is not None:
            self._ctx.schedule_size_sync()

    def build_preview(self, ctx: ModuleContext) -> NotificationsPreviewView:
        self._ctx = ctx
        if self.notif_service is None:
            self.notif_service = NotificationService(
                history_limit=ctx.config.notification_history_limit,
                mode=ctx.config.notification_mode,
                suppress_popups_when_external_daemon=ctx.config.suppress_popups_when_external_daemon,
                on_history_changed=self.refresh_from_service,
            )
            self._owns_service = True

        self.preview_view = NotificationsPreviewView(
            on_clear=lambda: self.notif_service.clear_history() if self.notif_service else None,
            max_width=ctx.tab_config.max_preview_width,
        )
        self.preview_view.refresh(self.notif_service.history)
        return self.preview_view

    def build_expanded(self, ctx: ModuleContext) -> NotificationsExpandedView:
        self._ctx = ctx
        cfg = ctx.config
        inner_w = max(240, ctx.tab_config.max_expanded_width - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))
        inner_h = max(140, ctx.tab_config.max_expanded_height - 90)
        self.expanded_view = NotificationsExpandedView(
            on_open_app=self._open_notification_app,
            on_dismiss=lambda lid: self.notif_service.dismiss(lid) if self.notif_service else None,
            can_open_app=self._can_open_notification_app,
            max_width=inner_w,
            card_width=cfg.notification_card_width(),
            max_height=inner_h,
        )
        if self.notif_service is not None:
            self.expanded_view.refresh(self.notif_service.history)
        return self.expanded_view

    def describe_snapshot(self, snapshot: Any, prev_mode: str | None) -> ModePresentation:
        pres = super().describe_snapshot(snapshot, prev_mode)
        mode_val = getattr(getattr(snapshot, "mode", None), "value", "bump")
        return ModePresentation(
            stack_child=pres.stack_child,
            expanded=pres.expanded,
            style_classes=pres.style_classes,
            bottom_radius=pres.bottom_radius,
            border_width=pres.border_width,
            padding=pres.padding,
            top_click_above_child=pres.top_click_above_child,
            keyboard_mode=pres.keyboard_mode,
            enable_1s_tick=(mode_val == "expanded"),
            clear_focus=pres.clear_focus,
        )

    def _can_open_notification_app(self, record: NotificationRecord) -> bool:
        if self._ctx is None:
            return False
        return self._ctx.niri.can_activate_application(
            app_name=record.app_name,
            desktop_entry=record.desktop_entry,
            pid=record.sender_pid,
        )

    def _open_notification_app(self, record: NotificationRecord) -> None:
        if self._ctx is None:
            return
        self._ctx.niri.activate_application(
            app_name=record.app_name,
            desktop_entry=record.desktop_entry,
            pid=record.sender_pid,
        )

    def get_scroll_widget(self) -> Gtk.ScrolledWindow | None:
        return self.expanded_view.scroll if self.expanded_view is not None else None

    def on_before_preview(self) -> None:
        self.refresh_from_service()

    def on_before_expand(self) -> None:
        self.refresh_from_service()

    def on_focus_first(self) -> None:
        if self.expanded_view is not None:
            self.expanded_view.focus_first()

    def on_apply_constraints(self, safe_max_w: int, safe_max_h: int) -> None:
        if self.expanded_view is not None and self._ctx is not None:
            cfg = self._ctx.config
            inner_w = max(240, safe_max_w - 2 * (cfg.expanded_shell_padding_x + cfg.border_width))
            self.expanded_view.set_max_width(inner_w)

    def on_dynamic_height(self, safe_available_h: int) -> None:
        if self.expanded_view is not None:
            self.expanded_view.update_dynamic_height(safe_available_h)

    def on_tick_1s(self) -> None:
        self.refresh_from_service()

    def shutdown(self) -> None:
        if self._owns_service and self.notif_service is not None:
            self.notif_service.shutdown()
