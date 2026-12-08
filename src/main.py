"""CLI (`fabricctl`) and Fabric Application entry point for the Dynamic Island and modular edge widgets."""

from __future__ import annotations

import argparse
import json
import locale
import os
import signal
import sys

import gi

gi.require_version("Gio", "2.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from fabric import Application

from . import __version__
from .completions import SUPPORTED_SHELLS, generate_completion
from .config import load_config
from .services.niri import NiriIntegration, NiriState
from .services.screencopy import WindowPreviewService
from .state import EdgeTabMode, TabCoordinator
from .theme import (
    SystemColorSchemeMonitor,
    build_override_css,
    render_stylesheet,
    resolve_active_mode,
    resolve_semantic_colors,
    resolve_slider_thumb_hex,
    sync_moronix_theme,
)
from .ui.audio_visual_tab import AudioVisualModule
from .ui.calendar_tab import CalendarModule
from .ui.columns_tab import ColumnsModule
from .ui.elements import set_global_ellipsize_scroll_mode
from .ui.island import DynamicIslandWindow
from .ui.notifications_tab import NotificationsModule
from .ui.services_tab import ServicesModule
from .ui.shell import GLibTimerScheduler, IslandModuleWindow
from .ui.workspaces_tab import WorkspacesModule

APP_NAME = "fabric-island"
BUS_NAME = f"org.Fabric.fabric.{APP_NAME}"
OBJ_PATH = "/org/Fabric/fabric"
IFACE = "org.Fabric.fabric"

VALID_TAB_TARGETS = (
    "center",
    "notifications",
    "audio-visual",
    "columns",
    "workspaces",
    "services",
    "calendar",
    "all",
)
EDGE_TAB_IDS = (
    "notifications",
    "audio-visual",
    "columns",
    "workspaces",
    "services",
    "calendar",
)
VALID_TAB_ACTIONS = ("status", "preview", "expand", "hide", "toggle-preview", "toggle-expand")
EXPAND_ACTIONS = ("expand", "toggle-expand")
EXPANDABLE_TAB_IDS = ("notifications", "audio-visual", "services", "calendar")
VALID_THEME_ACTIONS = ("status", "light", "dark", "toggle", "auto")


def _normalize_targets(raw_targets: list[str]) -> tuple[list[str], str | None]:
    parts: list[str] = []
    seen: set[str] = set()
    for raw in raw_targets:
        for piece in raw.split(","):
            t = piece.strip().lower()
            if not t:
                continue
            if t not in VALID_TAB_TARGETS:
                return (
                    [],
                    f"Unknown widget target '{piece.strip()}' (choose from {', '.join(VALID_TAB_TARGETS)})",
                )
            if t not in seen:
                seen.add(t)
                parts.append(t)
    if not parts:
        return ([], f"A widget target is required (choose from {', '.join(VALID_TAB_TARGETS)})")
    if "all" in seen:
        return (["all"], None)
    return (parts, None)


def _invoke_running_action(action_name: str, args: list[str] | None = None) -> tuple[bool, str]:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            BUS_NAME,
            OBJ_PATH,
            IFACE,
            "InvokeAction",
            GLib.Variant("(sas)", (action_name, args or [])),
            GLib.VariantType("(bs)"),
            Gio.DBusCallFlags.NONE,
            1200,
            None,
        )
        err, msg = res.unpack()
        return (not bool(err), str(msg))
    except Exception:
        return (False, "")


def _run_daemon(
    config_path: str | None,
    css_path: str | None,
    start_visible: bool,
    *,
    light_css_path: str | None = None,
    dark_css_path: str | None = None,
) -> int:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass

    cfg = load_config(config_path)
    set_global_ellipsize_scroll_mode(cfg.ellipsized_text_scroll)
    scheduler = GLibTimerScheduler()
    coordinator = TabCoordinator()
    niri = NiriIntegration(start_stream=True)

    windows: list[object] = []

    island: DynamicIslandWindow | None = None
    if cfg.center.enabled:
        island = DynamicIslandWindow(
            cfg,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(island)

    notifications_module: NotificationsModule | None = None
    notifications_tab: IslandModuleWindow | None = None
    if cfg.notifications.enabled:
        notifications_module = NotificationsModule(
            notif_service=island.notif_service if island is not None else None,
        )
        notifications_tab = IslandModuleWindow(
            module=notifications_module,
            config=cfg,
            tab_config=cfg.notifications,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(notifications_tab)

    window_preview_service: WindowPreviewService | None = None
    if cfg.columns.enabled or cfg.workspaces.enabled or cfg.audio_visual.enabled:
        window_preview_service = WindowPreviewService(niri=niri)
        if cfg.columns.enabled or cfg.workspaces.enabled:
            window_preview_service.start()

    audio_visual_module: AudioVisualModule | None = None
    audio_visual_tab: IslandModuleWindow | None = None
    if cfg.audio_visual.enabled:
        audio_visual_module = AudioVisualModule(
            mpris_service=island.mpris_service if island is not None else None,
            mpd_service=island.mpd_service if island is not None else None,
            audio_outputs_service=island.audio_outputs_service if island is not None else None,
            feedback=island.feedback if island is not None else None,
            notif_service=(
                island.notif_service
                if island is not None
                else (notifications_module.notif_service if notifications_module is not None else None)
            ),
            preview_service=window_preview_service,
        )
        audio_visual_tab = IslandModuleWindow(
            module=audio_visual_module,
            config=cfg,
            tab_config=cfg.audio_visual,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(audio_visual_tab)

    if island is not None:
        island.center_module.set_navigation_callbacks(
            on_open_notifications=(
                notifications_tab.open_expanded_from_action
                if notifications_tab is not None
                else None
            ),
            on_open_audio_visual=(
                audio_visual_tab.open_expanded_from_action
                if audio_visual_tab is not None
                else None
            ),
            on_notifications_changed=(
                notifications_module.refresh_from_service
                if notifications_module is not None
                else None
            ),
            on_media_changed=(
                audio_visual_module.sync_sections
                if audio_visual_module is not None
                else None
            ),
            on_audio_outputs_changed=(
                audio_visual_module.sync_sections
                if audio_visual_module is not None
                else None
            ),
            on_brightness_changed=(
                audio_visual_module.on_brightness_changed
                if audio_visual_module is not None
                else None
            ),
            on_volume_changed=(
                audio_visual_module.on_volume_changed
                if audio_visual_module is not None
                else None
            ),
        )

    columns_module: ColumnsModule | None = None
    columns_tab: IslandModuleWindow | None = None
    if cfg.columns.enabled:
        columns_module = ColumnsModule(preview_service=window_preview_service)
        columns_tab = IslandModuleWindow(
            module=columns_module,
            config=cfg,
            tab_config=cfg.columns,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(columns_tab)

    workspaces_module: WorkspacesModule | None = None
    workspaces_tab: IslandModuleWindow | None = None
    if cfg.workspaces.enabled:
        workspaces_module = WorkspacesModule(preview_service=window_preview_service)
        workspaces_tab = IslandModuleWindow(
            module=workspaces_module,
            config=cfg,
            tab_config=cfg.workspaces,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(workspaces_tab)

    services_module: ServicesModule | None = None
    services_tab: IslandModuleWindow | None = None
    if cfg.services.enabled:
        services_module = ServicesModule()
        services_tab = IslandModuleWindow(
            module=services_module,
            config=cfg,
            tab_config=cfg.services,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        services_module.bind_state_getter(lambda: services_tab.state.mode)
        windows.append(services_tab)

    calendar_module: CalendarModule | None = None
    calendar_tab: IslandModuleWindow | None = None
    if cfg.calendar_tab.enabled:
        calendar_module = CalendarModule()
        calendar_tab = IslandModuleWindow(
            module=calendar_module,
            config=cfg,
            tab_config=cfg.calendar_tab,
            niri=niri,
            scheduler=scheduler,
            coordinator=coordinator,
        )
        windows.append(calendar_tab)

    edge_tabs: dict[str, IslandModuleWindow | None] = {
        "notifications": notifications_tab,
        "audio-visual": audio_visual_tab,
        "columns": columns_tab,
        "workspaces": workspaces_tab,
        "services": services_tab,
        "calendar": calendar_tab,
    }

    def _on_niri_state(nstate: NiriState) -> None:
        if window_preview_service is not None:
            window_preview_service.on_niri_state(nstate)
        if columns_tab is not None and columns_module is not None:
            c1 = columns_module.refresh(nstate)
            columns_tab.sync_monitor()
            if c1:
                columns_tab.schedule_size_sync()
        if workspaces_tab is not None and workspaces_module is not None:
            w1 = workspaces_module.refresh(nstate)
            workspaces_tab.sync_monitor()
            if w1:
                workspaces_tab.schedule_size_sync()
        if audio_visual_module is not None and audio_visual_module.display_service is not None:
            audio_visual_module.display_service.refresh_outputs()

    niri.subscribe(_on_niri_state)
    _on_niri_state(niri.state)

    def _build_status_payload(targets: list[str] | None = None) -> str:
        tabs_status = coordinator.status_snapshot()
        for tid in ("center",) + EDGE_TAB_IDS:
            if tid not in tabs_status:
                tabs_status[tid] = {"enabled": False, "mode": "disabled"}
            else:
                tabs_status[tid]["enabled"] = True

        if targets and targets != ["all"]:
            if len(targets) == 1:
                t = targets[0]
                return json.dumps(
                    {
                        "tab": t,
                        "state": tabs_status.get(t, {"enabled": False}),
                        "activeExpanded": coordinator.active_expanded_tabs(),
                    },
                    indent=2,
                )
            return json.dumps(
                {
                    "activeExpanded": coordinator.active_expanded_tabs(),
                    "activeOutput": niri.state.active_output(),
                    "tabs": {t: tabs_status.get(t, {"enabled": False}) for t in targets},
                },
                indent=2,
            )
        return json.dumps(
            {
                "activeExpanded": coordinator.active_expanded_tabs(),
                "activeOutput": niri.state.active_output(),
                "tabs": tabs_status,
            },
            indent=2,
        )

    def _show_preview_for_target(t: str) -> None:
        if t == "center" and island is not None:
            island.show_from_action()
        elif (tab := edge_tabs.get(t)) is not None:
            tab.show_preview_from_action(from_user_action=True)

    def _hide_target(t: str) -> None:
        if t == "center" and island is not None:
            island.state.hide_to_bump()
        elif (tab := edge_tabs.get(t)) is not None:
            tab.state.hide_to_bump()

    def _apply_tab_action(target: str, action: str) -> str:
        targets, err = _normalize_targets([target] if target else [])
        if err is not None:
            return json.dumps({"error": err})
        a = action.strip().lower()
        if a not in VALID_TAB_ACTIONS:
            return json.dumps({"error": f"Unknown tab action: {action}"})

        if targets != ["all"]:
            for t in targets:
                if t == "center" and island is None:
                    return json.dumps({"error": "Tab 'center' is disabled"})
                if t != "center" and edge_tabs.get(t) is None:
                    return json.dumps({"error": f"Tab '{t}' is disabled"})

        if a == "status":
            return _build_status_payload(targets)

        if a in EXPAND_ACTIONS and targets != ["all"]:
            non_exp = [t for t in targets if t not in EXPANDABLE_TAB_IDS]
            if non_exp:
                return json.dumps(
                    {
                        "error": (
                            f"Widget(s) {', '.join(non_exp)} do not have an expanded view "
                            f"(choose from {', '.join(EXPANDABLE_TAB_IDS)}, all)"
                        )
                    }
                )

        def _expand_single(tab_id: str) -> None:
            tab_obj = edge_tabs.get(tab_id)
            if tab_obj is None:
                return
            if tab_id == "services" and services_module is not None:
                services_module.prepare_expand()
            tab_obj.open_expanded_from_action()

        def _toggle_expand_single(tab_id: str) -> None:
            tab_obj = edge_tabs.get(tab_id)
            if tab_obj is None:
                return
            if tab_id == "services" and services_module is not None and tab_obj.state.mode != EdgeTabMode.EXPANDED:
                services_module.prepare_expand()
            tab_obj.toggle_from_action()

        if targets == ["all"]:
            def _do_all() -> bool:
                if a == "hide":
                    coordinator.collapse_all()
                elif a == "preview":
                    if island is not None:
                        island.show_from_action()
                    for tab in edge_tabs.values():
                        if tab is not None:
                            tab.show_preview_from_action(from_user_action=True)
                elif a == "toggle-preview":
                    if coordinator.active_expanded_tabs() or any(
                        m.mode.value != "bump" for m in coordinator._tabs.values()
                    ):
                        coordinator.collapse_all()
                    else:
                        if island is not None:
                            island.show_from_action()
                        for tab in edge_tabs.values():
                            if tab is not None:
                                tab.show_preview_from_action(from_user_action=True)
                elif a == "expand":
                    for tid in EXPANDABLE_TAB_IDS:
                        _expand_single(tid)
                elif a == "toggle-expand":
                    any_expanded = any(
                        (tab := edge_tabs.get(tid)) is not None and tab.state.mode == EdgeTabMode.EXPANDED
                        for tid in EXPANDABLE_TAB_IDS
                    )
                    if any_expanded:
                        for tid in EXPANDABLE_TAB_IDS:
                            if (tab := edge_tabs.get(tid)) is not None and tab.state.mode == EdgeTabMode.EXPANDED:
                                tab.state.hide_to_bump()
                    else:
                        for tid in EXPANDABLE_TAB_IDS:
                            _expand_single(tid)
                return False

            GLib.idle_add(_do_all)
            return "ok"

        if len(targets) > 1:
            def _do_multi() -> bool:
                if a == "hide":
                    for t in targets:
                        _hide_target(t)
                elif a == "preview":
                    for t in targets:
                        _show_preview_for_target(t)
                elif a == "toggle-preview":
                    any_open = any(
                        (m := coordinator._tabs.get(t)) is not None and m.mode.value != "bump"
                        for t in targets
                    )
                    if any_open:
                        for t in targets:
                            _hide_target(t)
                    else:
                        for t in targets:
                            _show_preview_for_target(t)
                elif a == "expand":
                    for t in targets:
                        _expand_single(t)
                elif a == "toggle-expand":
                    for t in targets:
                        _toggle_expand_single(t)
                return False

            GLib.idle_add(_do_multi)
            return "ok"

        t = targets[0]
        if t == "center":
            assert island is not None

            def _do_center() -> bool:
                if a == "toggle-preview":
                    island.toggle_from_keybind()
                elif a == "preview":
                    island.show_from_action()
                elif a == "hide":
                    island.state.hide_to_bump()
                elif a in EXPAND_ACTIONS:
                    island.show_from_action()
                return False

            GLib.idle_add(_do_center)
            return "ok"

        tab = edge_tabs.get(t)
        assert tab is not None

        def _do_edge() -> bool:
            if a == "toggle-preview":
                if tab.state.mode == EdgeTabMode.BUMP:
                    tab.show_preview_from_action(from_user_action=True)
                else:
                    tab.state.hide_to_bump()
            elif a == "toggle-expand":
                if t == "services" and services_module is not None and tab.state.mode != EdgeTabMode.EXPANDED:
                    services_module.prepare_expand()
                tab.toggle_from_action()
            elif a == "expand":
                if t == "services" and services_module is not None:
                    services_module.prepare_expand()
                tab.open_expanded_from_action()
            elif a == "preview":
                tab.show_preview_from_action(from_user_action=True)
            elif a == "hide":
                tab.state.hide_to_bump()
            return False

        GLib.idle_add(_do_edge)
        return "ok"

    @Application.action("tab")
    def _tab_action(target: str = "", action: str = "status"):
        return _apply_tab_action(target, action)

    @Application.action("status")
    def _status_action(target: str = ""):
        return _apply_tab_action(target, "status")

    @Application.action("preview")
    def _preview_action(target: str = ""):
        return _apply_tab_action(target, "preview")

    @Application.action("expand")
    def _expand_action(target: str = ""):
        return _apply_tab_action(target, "expand")

    @Application.action("hide")
    def _hide_action(target: str = ""):
        return _apply_tab_action(target, "hide")

    @Application.action("toggle-preview")
    def _toggle_preview_action(target: str = ""):
        return _apply_tab_action(target, "toggle-preview")

    @Application.action("toggle-expand")
    def _toggle_expand_action(target: str = ""):
        return _apply_tab_action(target, "toggle-expand")

    @Application.action("close-popups")
    def _close_popups_action():
        if island is not None:
            GLib.idle_add(lambda: (island.close_popups(), False)[1])
        return "ok"

    @Application.action("dismiss")
    def _dismiss_action():
        if island is not None:
            GLib.idle_add(lambda: (island.dismiss_from_action(), False)[1])
        return "ok"

    @Application.action("restore")
    def _restore_action():
        if island is not None:
            GLib.idle_add(lambda: (island.restore_from_action(), False)[1])
        return "ok"

    @Application.action("media")
    def _media_action(source: str = "mpd", action: str = "play-pause"):
        src = source.strip().lower()
        act = action.strip().lower()
        if src not in ("mpd", "mpris"):
            return json.dumps({"error": f"Unknown media source '{source}'"})
        if act not in ("play-pause", "toggle", "previous", "prev", "next", "preview"):
            return json.dumps({"error": f"Unknown media action '{action}'"})
        if island is not None:
            GLib.idle_add(lambda: (island.trigger_media_action(src, act), False)[1])
        return "ok"

    app = Application(APP_NAME, *windows)
    reduced_motion = any(getattr(w, "_reduced_motion", False) for w in windows)
    screen = Gdk.Screen.get_default()
    base_css_provider = Gtk.CssProvider()
    override_css_provider = Gtk.CssProvider()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            base_css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER,
        )
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            override_css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER,
        )

    def _resolve_css_file_for_mode(mode: str) -> str | None:
        explicit_mode_css = light_css_path if mode == "light" else dark_css_path
        if explicit_mode_css and os.path.exists(explicit_mode_css):
            return explicit_mode_css
        if css_path and os.path.exists(css_path) and (
            cfg.color_scheme == mode or (cfg.color_scheme == "auto" and mode == "light")
        ):
            return css_path
        if config_path:
            return None
        env_mode_css = os.environ.get(
            "FABRIC_ISLAND_LIGHT_CSS" if mode == "light" else "FABRIC_ISLAND_DARK_CSS"
        )
        if env_mode_css and os.path.exists(env_mode_css):
            return env_mode_css
        env_css = os.environ.get("FABRIC_ISLAND_CSS")
        if env_css and os.path.exists(env_css) and (
            cfg.color_scheme == mode or (cfg.color_scheme == "auto" and mode == "light")
        ):
            return env_css
        return None

    theme_state: dict[str, str] = {
        "configured": cfg.color_scheme,
        "scheme": cfg.color_scheme,
        "mode": resolve_active_mode(cfg.color_scheme),
    }

    def _apply_theme_mode(mode: str, *, force: bool = False) -> None:
        norm = "dark" if mode == "dark" else "light"
        if not force and norm == theme_state["mode"]:
            return
        theme_state["mode"] = norm
        mode_theme = cfg.theme_for_mode(norm)
        sem = resolve_semantic_colors(mode_theme.palette, mode_theme.colors)

        css_file = _resolve_css_file_for_mode(norm)
        if css_file is not None:
            base_css_provider.load_from_path(css_file)
        else:
            base_css_provider.load_from_data(render_stylesheet(cfg, norm).encode("utf-8"))

        override_css = build_override_css(cfg, norm, reduced_motion=reduced_motion)
        override_css_provider.load_from_data(override_css.encode("utf-8"))

        if calendar_module is not None:
            calendar_module.set_palette(mode_theme.palette)
        if audio_visual_module is not None:
            audio_visual_module.set_theme_colors(
                brightness_hex=sem["brightness"],
                urgent_hex=sem["urgent"],
                mode=norm,
            )
        for win in windows:
            shell = getattr(win, "shell", None)
            if shell is not None:
                shell.queue_draw()
            if hasattr(win, "queue_draw"):
                win.queue_draw()

    def _toggle_theme_mode() -> None:
        next_mode = "light" if theme_state["mode"] == "dark" else "dark"
        if sync_moronix_theme(next_mode, current_mode=theme_state["mode"]):
            return
        theme_state["scheme"] = next_mode
        _apply_theme_mode(next_mode)

    if audio_visual_module is not None:
        audio_visual_module.set_theme_toggle_callback(_toggle_theme_mode)

    _apply_theme_mode(theme_state["mode"], force=True)

    def _on_system_theme_changed(mode: str) -> None:
        if theme_state["scheme"] == "auto":
            _apply_theme_mode(mode)

    theme_monitor = SystemColorSchemeMonitor(_on_system_theme_changed)
    theme_monitor.start()

    @Application.action("theme")
    def _theme_action(action: str = "status"):
        act = (action or "status").strip().lower()
        if act not in VALID_THEME_ACTIONS:
            return json.dumps(
                {
                    "error": (
                        f"Unknown theme action '{action}' "
                        f"(choose from {', '.join(VALID_THEME_ACTIONS)})"
                    )
                }
            )
        if act == "status":
            return json.dumps(theme_state, indent=2)

        def _apply_from_action() -> bool:
            if act == "toggle":
                _toggle_theme_mode()
            elif act in ("light", "dark"):
                theme_state["scheme"] = act
                _apply_theme_mode(act)
            elif act == "auto":
                theme_state["scheme"] = "auto"
                _apply_theme_mode(resolve_active_mode("auto"))
            return False

        GLib.idle_add(_apply_from_action)
        return "ok"

    def _shutdown_all() -> None:
        if theme_monitor is not None:
            theme_monitor.shutdown()
        for win in windows:
            win.shutdown()
        if window_preview_service is not None:
            window_preview_service.shutdown()
        niri.shutdown()

    def _handle_sig(*_args):
        _shutdown_all()
        app.quit()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    if start_visible and island is not None:
        GLib.idle_add(lambda: (island.toggle_from_keybind(), False)[1])

    try:
        app.run()
    finally:
        _shutdown_all()
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build and return the argument parser for `fabricctl`."""
    parser = argparse.ArgumentParser(
        prog="fabricctl",
        description="Fabric Dynamic Island & edge widget daemon and CLI controller [entirely AI-generated codebase]",
        epilog="Notice: This entire codebase is AI generated.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__} (entirely AI-generated codebase)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    run_p = subparsers.add_parser("run", help="Run the Fabric daemon")
    run_p.add_argument("--config", default=None, help="Path to config.json")
    run_p.add_argument("--css", default=None, help="Path to generated GTK3 CSS")
    run_p.add_argument("--light-css", default=None, help="Path to generated GTK3 CSS for light mode")
    run_p.add_argument("--dark-css", default=None, help="Path to generated GTK3 CSS for dark mode")
    run_p.add_argument(
        "--start-visible",
        action="store_true",
        help="Reveal compact center island on startup",
    )

    tab_p = subparsers.add_parser(
        "tab",
        help="Inspect or control widgets (tab WIDGET... ACTION)",
    )
    tab_p.add_argument(
        "args",
        nargs="+",
        metavar="ARG",
        help=(
            "Widget target(s) followed by action "
            f"({', '.join(VALID_TAB_ACTIONS)})"
        ),
    )

    widget_help = f"Widgets: {', '.join(VALID_TAB_TARGETS)}"

    status_p = subparsers.add_parser("status", help="Print JSON state for widgets")
    status_p.add_argument("targets", nargs="+", metavar="WIDGET", help=widget_help)

    preview_p = subparsers.add_parser("preview", help="Reveal preview state for widgets")
    preview_p.add_argument("targets", nargs="+", metavar="WIDGET", help=widget_help)

    expand_help = f"Expandable widgets: {', '.join(EXPANDABLE_TAB_IDS)}, all"

    expand_p = subparsers.add_parser("expand", help="Expand widgets")
    expand_p.add_argument(
        "targets",
        nargs="+",
        metavar="WIDGET",
        help=expand_help,
    )

    hide_p = subparsers.add_parser("hide", help="Collapse widgets back to bump")
    hide_p.add_argument("targets", nargs="+", metavar="WIDGET", help=widget_help)

    tp_p = subparsers.add_parser("toggle-preview", help="Toggle widgets between bump and preview")
    tp_p.add_argument("targets", nargs="+", metavar="WIDGET", help=widget_help)

    te_p = subparsers.add_parser(
        "toggle-expand",
        help="Toggle widgets between bump/preview and expanded",
    )
    te_p.add_argument(
        "targets",
        nargs="+",
        metavar="WIDGET",
        help=expand_help,
    )

    subparsers.add_parser("close-popups", help="Close active popups (notification, volume, brightness, music)")
    subparsers.add_parser("dismiss", help="Dismiss active or latest notification")
    subparsers.add_parser("restore", help="Restore most recently dismissed notification")

    media_p = subparsers.add_parser(
        "media",
        help="Control MPD or MPRIS playback and show the temporary music popup",
    )
    media_p.add_argument("source", choices=["mpd", "mpris"], help="Media source")
    media_p.add_argument(
        "action",
        choices=["play-pause", "toggle", "previous", "prev", "next", "preview"],
        help="Media control action",
    )

    theme_p = subparsers.add_parser(
        "theme",
        help="Inspect or live-switch the active light/dark color scheme",
    )
    theme_p.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=list(VALID_THEME_ACTIONS),
        help="Theme action (status, light, dark, toggle, auto)",
    )

    comp_p = subparsers.add_parser(
        "completions",
        help="Print shell completion script for bash, zsh, fish, or nushell",
    )
    comp_p.add_argument(
        "shell",
        choices=list(SUPPORTED_SHELLS),
        help="Target shell",
    )

    return parser


def _dispatch_widget_cli(
    parser: argparse.ArgumentParser,
    invoke_name: str,
    raw_targets: list[str],
    action: str,
) -> int:
    normalized, err = _normalize_targets(raw_targets)
    if err is not None:
        parser.error(err)
    if action not in VALID_TAB_ACTIONS:
        parser.error(
            f"invalid tab action '{action}' (choose from {', '.join(VALID_TAB_ACTIONS)})"
        )
    if action in EXPAND_ACTIONS and normalized != ["all"]:
        non_exp = [t for t in normalized if t not in EXPANDABLE_TAB_IDS]
        if non_exp:
            parser.error(
                f"Widget(s) {', '.join(non_exp)} cannot be expanded "
                f"(choose from {', '.join(EXPANDABLE_TAB_IDS)}, all)"
            )

    invoke_args = [",".join(normalized), action] if invoke_name == "tab" else [",".join(normalized)]
    ok, msg = _invoke_running_action(invoke_name, invoke_args)
    if not ok:
        if action == "hide":
            return 0
        print("fabric-island daemon is not running", file=sys.stderr)
        return 1
    if msg and msg != "ok":
        print(msg)
        if '"error"' in msg:
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the `fabricctl` CLI entry point and return an exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command

    if command == "run":
        return _run_daemon(
            args.config,
            args.css,
            args.start_visible,
            light_css_path=args.light_css,
            dark_css_path=args.dark_css,
        )

    if command == "completions":
        print(generate_completion(args.shell), end="")
        return 0

    if command == "tab":
        raw_args = list(args.args)
        if len(raw_args) < 2:
            parser.error(
                f"tab requires WIDGET... ACTION ({', '.join(VALID_TAB_ACTIONS)})"
            )
        last = raw_args[-1].lower()
        if last not in VALID_TAB_ACTIONS:
            parser.error(
                f"invalid tab action '{raw_args[-1]}' (choose from {', '.join(VALID_TAB_ACTIONS)})"
            )
        targets, action = raw_args[:-1], last
        return _dispatch_widget_cli(parser, "tab", targets, action)

    if command in ("status", "preview", "hide", "toggle-preview", *EXPAND_ACTIONS):
        return _dispatch_widget_cli(parser, command, list(args.targets), command)

    if command == "media":
        ok, msg = _invoke_running_action("media", [args.source, args.action])
        if not ok:
            print("fabric-island daemon is not running", file=sys.stderr)
            return 1
        if msg and msg != "ok":
            print(msg)
            if '"error"' in msg:
                return 1
        return 0

    if command == "theme":
        ok, msg = _invoke_running_action("theme", [args.action])
        if not ok:
            print("fabric-island daemon is not running", file=sys.stderr)
            return 1
        if msg and msg != "ok":
            print(msg)
            if '"error"' in msg:
                return 1
        return 0

    # close-popups / dismiss / restore
    ok, msg = _invoke_running_action(command)
    if ok:
        if msg and msg != "ok":
            print(msg)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
