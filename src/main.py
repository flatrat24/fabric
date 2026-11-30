"""CLI and Fabric Application entry point for the Dynamic Island and modular edge widgets."""

from __future__ import annotations

import argparse
import json
import locale
import os
import signal
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from fabric import Application

from . import __version__
from .config import load_config
from .services.niri import NiriIntegration, NiriState
from .state import EdgeTabMode, TabCoordinator
from .ui.calendar_tab import CalendarModule
from .ui.columns_tab import ColumnsModule
from .ui.island import DynamicIslandWindow
from .ui.services_tab import ServicesModule
from .ui.shell import GLibTimerScheduler, IslandModuleWindow
from .ui.workspaces_tab import WorkspacesModule

APP_NAME = "fabric-island"
BUS_NAME = f"org.Fabric.fabric.{APP_NAME}"
OBJ_PATH = "/org/Fabric/fabric"
IFACE = "org.Fabric.fabric"

VALID_TAB_TARGETS = ("center", "columns", "workspaces", "services", "calendar", "all")
EDGE_TAB_IDS = ("columns", "workspaces", "services", "calendar")
VALID_TAB_ACTIONS = ("status", "preview", "expand", "hide", "toggle-preview", "toggle-expand")
EXPAND_ACTIONS = ("expand", "toggle-expand")


def _normalize_targets(
    raw_targets: list[str], *, default: tuple[str, ...] = ("all",)
) -> tuple[list[str], str | None]:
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
        return (list(default), None)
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


def _run_daemon(config_path: str | None, css_path: str | None, start_visible: bool) -> int:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass

    cfg = load_config(config_path)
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

    columns_module: ColumnsModule | None = None
    columns_tab: IslandModuleWindow | None = None
    if cfg.columns.enabled:
        columns_module = ColumnsModule()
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
        workspaces_module = WorkspacesModule()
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
        "columns": columns_tab,
        "workspaces": workspaces_tab,
        "services": services_tab,
        "calendar": calendar_tab,
    }

    def _on_niri_state(nstate: NiriState) -> None:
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
                        "activeExpanded": coordinator.active_expanded_tab(),
                    },
                    indent=2,
                )
            return json.dumps(
                {
                    "activeExpanded": coordinator.active_expanded_tab(),
                    "activeOutput": niri.state.active_output(),
                    "tabs": {t: tabs_status.get(t, {"enabled": False}) for t in targets},
                },
                indent=2,
            )
        return json.dumps(
            {
                "activeExpanded": coordinator.active_expanded_tab(),
                "activeOutput": niri.state.active_output(),
                "tabs": tabs_status,
            },
            indent=2,
        )

    def _show_preview_for_target(t: str) -> None:
        if t == "center" and island is not None:
            island.show_from_action()
        elif (tab := edge_tabs.get(t)) is not None:
            tab.show_preview_from_action()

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

        if a in EXPAND_ACTIONS and (targets == ["all"] or len(targets) > 1):
            return json.dumps(
                {
                    "error": (
                        "Only one widget can be expanded at a time; "
                        "specify center, columns, workspaces, services, or calendar"
                    )
                }
            )

        if targets == ["all"]:
            def _do_all() -> bool:
                if a == "hide":
                    coordinator.collapse_all()
                elif a == "preview":
                    if island is not None:
                        island.show_from_action()
                    for tab in edge_tabs.values():
                        if tab is not None:
                            tab.show_preview_from_action()
                elif a == "toggle-preview":
                    if coordinator.active_expanded_tab() is not None or any(
                        m.mode.value != "bump" for m in coordinator._tabs.values()
                    ):
                        coordinator.collapse_all()
                    else:
                        if island is not None:
                            island.show_from_action()
                        for tab in edge_tabs.values():
                            if tab is not None:
                                tab.show_preview_from_action()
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
                return False

            GLib.idle_add(_do_multi)
            return "ok"

        t = targets[0]
        if t == "center":
            assert island is not None

            def _do_center() -> bool:
                if a == "toggle-preview":
                    island.toggle_from_keybind()
                elif a == "toggle-expand":
                    island.expand_from_keybind()
                elif a == "expand":
                    island.open_expanded_from_action()
                elif a == "preview":
                    island.show_from_action()
                elif a == "hide":
                    island.state.hide_to_bump()
                return False

            GLib.idle_add(_do_center)
            return "ok"

        tab = edge_tabs.get(t)
        assert tab is not None

        def _do_edge() -> bool:
            if a == "toggle-preview":
                if tab.state.mode == EdgeTabMode.BUMP:
                    tab.show_preview_from_action()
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
                tab.show_preview_from_action()
            elif a == "hide":
                tab.state.hide_to_bump()
            return False

        GLib.idle_add(_do_edge)
        return "ok"

    @Application.action("tab")
    def _tab_action(target: str = "all", action: str = "status"):
        return _apply_tab_action(target, action)

    @Application.action("status")
    def _status_action(target: str = "all"):
        return _apply_tab_action(target, "status")

    @Application.action("preview")
    def _preview_action(target: str = "all"):
        return _apply_tab_action(target, "preview")

    @Application.action("expand")
    def _expand_action(target: str = "center"):
        return _apply_tab_action(target, "expand")

    @Application.action("hide")
    def _hide_action(target: str = "all"):
        return _apply_tab_action(target, "hide")

    @Application.action("toggle-preview")
    def _toggle_preview_action(target: str = "all"):
        return _apply_tab_action(target, "toggle-preview")

    @Application.action("toggle-expand")
    def _toggle_expand_action(target: str = "center"):
        return _apply_tab_action(target, "toggle-expand")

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
    resolved_css = css_path or os.environ.get("FABRIC_ISLAND_CSS")
    if resolved_css and os.path.exists(resolved_css):
        app.set_stylesheet_from_file(resolved_css, compile=False)

    reduced_motion = any(getattr(w, "_reduced_motion", False) for w in windows)
    t_ms = 0 if reduced_motion else cfg.transition_ms
    bw = cfg.border_width
    eh_y = cfg.expanded_header_padding_y
    ep = cfg.expanded_padding
    bp_y = cfg.button_padding_y
    bp_x = cfg.button_padding_x
    def _bg_rgb_str() -> str:
        raw = cfg.palette.get("bg00", "FAF4ED").strip().lstrip("#")
        if len(raw) == 6:
            try:
                return f"{int(raw[0:2], 16)}, {int(raw[2:4], 16)}, {int(raw[4:6], 16)}"
            except ValueError:
                pass
        return "250, 244, 237"

    bg_rgb = _bg_rgb_str()
    per_shell_opacity_css = ""
    for wid, tc in (
        ("island", cfg.center),
        ("columns", cfg.columns),
        ("workspaces", cfg.workspaces),
        ("services", cfg.services),
        ("calendar", cfg.calendar_tab),
    ):
        if tc.opacity is not None:
            per_shell_opacity_css += f"#{wid}-shell {{ background-color: rgba({bg_rgb}, {tc.opacity}); }}\n"

    override_css = (
        f"#compact-pill {{ min-height: {cfg.compact_content_height}px; }}\n"
        f"#island-shell, .edge-tab-shell, .island-shell {{ background-color: rgba({bg_rgb}, {cfg.opacity}); border-width: 0; padding: 0; transition: background-color {t_ms}ms ease, border-color {t_ms}ms ease, color {t_ms}ms ease; }}\n"
        f"{per_shell_opacity_css}"
        f".widget-expanded-panel.edge-top {{ margin-top: {eh_y}px; padding-top: {ep}px; border-top-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-bottom {{ margin-bottom: {eh_y}px; padding-bottom: {ep}px; border-bottom-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-left {{ margin-left: {ep}px; padding-left: {ep}px; border-left-width: {bw}px; }}\n"
        f".widget-expanded-panel.edge-right {{ margin-right: {ep}px; padding-right: {ep}px; border-right-width: {bw}px; }}\n"
        f".ws-flyout-bar {{ margin-left: {ep}px; }}\n"
        f".action-btn, .svc-btn, .win-btn, .ws-btn, .cal-day-btn, #music-art-box, .audio-art-box {{ transition: background-color {t_ms}ms ease, border-color {t_ms}ms ease, color {t_ms}ms ease; }}\n"
        f".collapse-icon-btn, .audio-mute-btn, .section-header-row .panel-header {{ transition: color {t_ms}ms ease; }}\n"
        f".action-btn {{ padding: {bp_y}px {bp_x}px; }}\n"
        f".action-btn, #music-art-box, .audio-art-box, "
        f".audio-stream-card, .notif-card, .cal-event-card, "
        f".col-group.multi, .win-btn, .win-hover-preview, .ws-btn, "
        f".svc-btn, .svc-card, .cal-day-btn {{ border-width: {bw}px; }}\n"
        f".action-btn.compact-ctrl {{ padding: 1px 6px; min-height: 14px; }}\n"
        f".notif-card, .cal-event-card {{ padding: 5px {cfg.card_padding}px; }}\n"
        f".win-hover-preview, .svc-card {{ padding: {cfg.card_padding}px; }}\n"
        f".audio-stream-card {{ padding: 6px {cfg.card_padding}px; }}\n"
        f"#mpd-divider, #audio-divider, #section-divider {{ min-height: {bw}px; }}\n"
        f"#calendar-pane-divider {{ min-width: {bw}px; }}\n"
    )
    app.set_stylesheet_from_string(override_css, compile=False, append=True)

    def _shutdown_all() -> None:
        for win in windows:
            win.shutdown()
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
    parser = argparse.ArgumentParser(
        prog="my-fabric",
        description="Fabric Dynamic Island & edge widget daemon and CLI controller",
    )
    parser.add_argument("--config", default=None, help="Path to config.json (with run)")
    parser.add_argument("--css", default=None, help="Path to generated GTK3 CSS (with run)")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--start-visible",
        action="store_true",
        help="Reveal compact center island on startup (with run)",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    run_p = subparsers.add_parser("run", help="Run the Fabric daemon (default)")
    run_p.add_argument("--config", default=argparse.SUPPRESS, help="Path to config.json")
    run_p.add_argument("--css", default=argparse.SUPPRESS, help="Path to generated GTK3 CSS")
    run_p.add_argument(
        "--start-visible",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Reveal compact center island on startup",
    )

    tab_p = subparsers.add_parser(
        "tab",
        help="Inspect or control widgets (tab [WIDGET...] ACTION)",
    )
    tab_p.add_argument(
        "args",
        nargs="*",
        metavar="ARG",
        help=(
            "Optional widget target(s) followed by action "
            f"({', '.join(VALID_TAB_ACTIONS)})"
        ),
    )

    widget_help = f"Widgets: {', '.join(VALID_TAB_TARGETS)}"

    status_p = subparsers.add_parser("status", help="Print JSON state for widgets")
    status_p.add_argument("targets", nargs="*", metavar="WIDGET", help=f"{widget_help} (default: all)")

    preview_p = subparsers.add_parser("preview", help="Reveal preview state for widgets")
    preview_p.add_argument("targets", nargs="*", metavar="WIDGET", help=f"{widget_help} (default: all)")

    expand_p = subparsers.add_parser("expand", help="Expand a widget")
    expand_p.add_argument(
        "target",
        nargs="?",
        default=None,
        metavar="WIDGET",
        help="Widget: center, columns, workspaces, services, calendar (default: center)",
    )

    hide_p = subparsers.add_parser("hide", help="Collapse widgets back to bump")
    hide_p.add_argument("targets", nargs="*", metavar="WIDGET", help=f"{widget_help} (default: all)")

    tp_p = subparsers.add_parser("toggle-preview", help="Toggle widgets between bump and preview")
    tp_p.add_argument("targets", nargs="*", metavar="WIDGET", help=f"{widget_help} (default: all)")

    te_p = subparsers.add_parser(
        "toggle-expand",
        help="Toggle a widget between bump/preview and expanded",
    )
    te_p.add_argument(
        "target",
        nargs="?",
        default=None,
        metavar="WIDGET",
        help="Widget: center, columns, workspaces, services, calendar (default: center)",
    )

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

    return parser


def _dispatch_widget_cli(
    parser: argparse.ArgumentParser,
    invoke_name: str,
    raw_targets: list[str],
    action: str,
    *,
    default: tuple[str, ...] = ("all",),
) -> int:
    normalized, err = _normalize_targets(raw_targets, default=default)
    if err is not None:
        parser.error(err)
    if action not in VALID_TAB_ACTIONS:
        parser.error(
            f"invalid tab action '{action}' (choose from {', '.join(VALID_TAB_ACTIONS)})"
        )
    if action in EXPAND_ACTIONS and (normalized == ["all"] or len(normalized) > 1):
        parser.error(
            "Only one widget can be expanded at a time; "
            "specify center, columns, workspaces, services, or calendar"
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
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "run"

    if command == "run":
        return _run_daemon(args.config, args.css, args.start_visible)

    if command == "tab":
        raw_args = list(args.args)
        if not raw_args:
            targets, action = [], "status"
        elif len(raw_args) == 1:
            one = raw_args[0].lower()
            if one in VALID_TAB_ACTIONS:
                action = one
                targets = ["center"] if action in EXPAND_ACTIONS else ["all"]
            else:
                targets, action = [raw_args[0]], "status"
        else:
            last = raw_args[-1].lower()
            if last in VALID_TAB_ACTIONS:
                targets, action = raw_args[:-1], last
            else:
                _, err = _normalize_targets(raw_args)
                if err is None:
                    targets, action = raw_args, "status"
                else:
                    parser.error(
                        f"invalid tab action '{raw_args[-1]}' (choose from {', '.join(VALID_TAB_ACTIONS)})"
                    )
        default_target = ("center",) if action in EXPAND_ACTIONS else ("all",)
        return _dispatch_widget_cli(parser, "tab", targets, action, default=default_target)

    if command in ("status", "preview", "hide", "toggle-preview"):
        return _dispatch_widget_cli(parser, command, list(args.targets), command, default=("all",))

    if command in EXPAND_ACTIONS:
        raw_targets = [args.target] if args.target is not None else []
        return _dispatch_widget_cli(parser, command, raw_targets, command, default=("center",))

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

    # dismiss / restore
    ok, msg = _invoke_running_action(command)
    if ok:
        if msg and msg != "ok":
            print(msg)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
