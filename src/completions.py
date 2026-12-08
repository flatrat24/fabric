"""Shell completion script generators for `fabricctl` (bash, zsh, fish, and nushell)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable

SUPPORTED_SHELLS = ("bash", "zsh", "fish", "nushell")

WIDGET_DESCRIPTIONS: dict[str, str] = {
    "center": "Top-center island and popup host",
    "notifications": "Notification history widget",
    "audio-visual": "Media, audio outputs, and display widget",
    "columns": "Niri column overview strip",
    "workspaces": "Niri workspace strip and flyout",
    "services": "Network, Bluetooth, and host status widget",
    "calendar": "Monthly calendar grid and events widget",
    "all": "All enabled widgets",
}

ACTION_DESCRIPTIONS: dict[str, str] = {
    "status": "Print JSON widget state",
    "preview": "Reveal preview view",
    "expand": "Expand interactive panel",
    "hide": "Collapse back to idle bump",
    "toggle-preview": "Toggle between bump and preview",
    "toggle-expand": "Toggle between bump/preview and expanded",
}

MEDIA_SOURCE_DESCRIPTIONS: dict[str, str] = {
    "mpd": "Music Player Daemon client",
    "mpris": "D-Bus MPRIS media players",
}

MEDIA_ACTION_DESCRIPTIONS: dict[str, str] = {
    "play-pause": "Toggle play and pause",
    "toggle": "Alias for play-pause",
    "previous": "Skip to previous track",
    "prev": "Alias for previous",
    "next": "Skip to next track",
    "preview": "Show temporary music popup without playback change",
}

THEME_ACTION_DESCRIPTIONS: dict[str, str] = {
    "status": "Print active theme mode and scheme",
    "light": "Switch live to light theme",
    "dark": "Switch live to dark theme",
    "toggle": "Toggle live between light and dark",
    "auto": "Follow system light/dark preference",
}

SHELL_DESCRIPTIONS: dict[str, str] = {
    "bash": "Bash completion script",
    "zsh": "Zsh completion function",
    "fish": "Fish completion definitions",
    "nushell": "Nushell extern completion module",
}

COMMAND_DESCRIPTIONS: dict[str, str] = {
    "run": "Run the Fabric daemon",
    "tab": "Inspect or control widgets (tab WIDGET... ACTION)",
    "status": "Print JSON state for widgets",
    "preview": "Reveal preview state for widgets",
    "expand": "Expand widgets",
    "hide": "Collapse widgets back to bump",
    "toggle-preview": "Toggle widgets between bump and preview",
    "toggle-expand": "Toggle widgets between bump/preview and expanded",
    "close-popups": "Close active popups",
    "dismiss": "Dismiss active or latest notification",
    "restore": "Restore most recently dismissed notification",
    "media": "Control MPD or MPRIS playback",
    "theme": "Inspect or live-switch light/dark theme",
    "completions": "Print shell completion script",
}

VALID_TARGETS = tuple(WIDGET_DESCRIPTIONS.keys())
EXPANDABLE_TARGETS = ("notifications", "audio-visual", "services", "calendar", "all")
VALID_ACTIONS = tuple(ACTION_DESCRIPTIONS.keys())
MEDIA_SOURCES = tuple(MEDIA_SOURCE_DESCRIPTIONS.keys())
MEDIA_ACTIONS = tuple(MEDIA_ACTION_DESCRIPTIONS.keys())
THEME_ACTIONS = tuple(THEME_ACTION_DESCRIPTIONS.keys())
COMMANDS = tuple(COMMAND_DESCRIPTIONS.keys())


def _joined(items: Iterable[str]) -> str:
    return " ".join(items)


def _zsh_items(items: Iterable[str], descriptions: dict[str, str]) -> str:
    lines = []
    for item in items:
        desc = descriptions.get(item, "").replace("'", "'\\''")
        lines.append(f"        '{item}:{desc}'")
    return "\n".join(lines)


def _nu_records(items: Iterable[str], descriptions: dict[str, str]) -> str:
    rows = []
    for item in items:
        desc = descriptions.get(item, "").replace('"', '\\"')
        rows.append(f'        {{ value: "{item}", description: "{desc}" }}')
    return "\n".join(rows)


def generate_bash_completion() -> str:
    """Return the bash completion script for `fabricctl`."""
    commands = _joined(COMMANDS)
    all_targets = _joined(VALID_TARGETS)
    expand_targets = _joined(EXPANDABLE_TARGETS)
    actions = _joined(VALID_ACTIONS)
    media_sources = _joined(MEDIA_SOURCES)
    media_actions = _joined(MEDIA_ACTIONS)
    theme_actions = _joined(THEME_ACTIONS)
    shells = _joined(SUPPORTED_SHELLS)

    return f"""# bash completion for fabricctl

_fabricctl_complete_csv() {{
    local cur="$1"
    local candidates="$2"
    if [[ "$cur" == *,* ]]; then
        local prefix="${{cur%,*}},"
        local part="${{cur##*,}}"
        local match
        while IFS= read -r match; do
            COMPREPLY+=("${{prefix}}${{match}}")
        done < <(compgen -W "$candidates" -- "$part")
    else
        mapfile -t COMPREPLY < <(compgen -W "$candidates" -- "$cur")
    fi
}}

_fabricctl() {{
    local cur prev cmd
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev=""
    if (( COMP_CWORD > 0 )); then
        prev="${{COMP_WORDS[COMP_CWORD-1]}}"
    fi

    local commands="{commands}"
    local global_opts="-h --help --version"

    cmd=""
    local i
    for (( i=1; i < COMP_CWORD; i++ )); do
        case "${{COMP_WORDS[i]}}" in
            -h|--help|--version)
                ;;
            -*)
                ;;
            *)
                cmd="${{COMP_WORDS[i]}}"
                break
                ;;
        esac
    done

    if [[ -z "$cmd" ]]; then
        if [[ "$cur" == -* ]]; then
            mapfile -t COMPREPLY < <(compgen -W "$global_opts" -- "$cur")
        else
            mapfile -t COMPREPLY < <(compgen -W "$commands" -- "$cur")
        fi
        return 0
    fi

    case "$cmd" in
        run)
            case "$prev" in
                --config|--css|--light-css|--dark-css)
                    mapfile -t COMPREPLY < <(compgen -f -- "$cur")
                    return 0
                    ;;
            esac
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "--config --css --light-css --dark-css --start-visible -h --help" -- "$cur")
            fi
            ;;
        status|preview|hide|toggle-preview)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                _fabricctl_complete_csv "$cur" "{all_targets}"
            fi
            ;;
        expand|toggle-expand)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                _fabricctl_complete_csv "$cur" "{expand_targets}"
            fi
            ;;
        tab)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                local tab_pos=0
                for (( i=1; i < COMP_CWORD; i++ )); do
                    if [[ "${{COMP_WORDS[i]}}" == "tab" ]]; then
                        tab_pos=$(( COMP_CWORD - i ))
                        break
                    fi
                done
                if (( tab_pos <= 1 )); then
                    _fabricctl_complete_csv "$cur" "{all_targets}"
                else
                    _fabricctl_complete_csv "$cur" "{all_targets} {actions}"
                fi
            fi
            ;;
        media)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                local pos_idx=0
                local seen_cmd=0
                for (( i=1; i < COMP_CWORD; i++ )); do
                    local w="${{COMP_WORDS[i]}}"
                    if (( seen_cmd )); then
                        if [[ "$w" != -* ]]; then
                            ((pos_idx++))
                        fi
                    elif [[ "$w" == "media" ]]; then
                        seen_cmd=1
                    fi
                done
                if (( pos_idx == 0 )); then
                    mapfile -t COMPREPLY < <(compgen -W "{media_sources}" -- "$cur")
                elif (( pos_idx == 1 )); then
                    mapfile -t COMPREPLY < <(compgen -W "{media_actions}" -- "$cur")
                fi
            fi
            ;;
        completions)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                local pos_idx=0
                local seen_cmd=0
                for (( i=1; i < COMP_CWORD; i++ )); do
                    local w="${{COMP_WORDS[i]}}"
                    if (( seen_cmd )); then
                        if [[ "$w" != -* ]]; then
                            ((pos_idx++))
                        fi
                    elif [[ "$w" == "completions" ]]; then
                        seen_cmd=1
                    fi
                done
                if (( pos_idx == 0 )); then
                    mapfile -t COMPREPLY < <(compgen -W "{shells}" -- "$cur")
                fi
            fi
            ;;
        theme)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            else
                local pos_idx=0
                local seen_cmd=0
                for (( i=1; i < COMP_CWORD; i++ )); do
                    local w="${{COMP_WORDS[i]}}"
                    if (( seen_cmd )); then
                        if [[ "$w" != -* ]]; then
                            ((pos_idx++))
                        fi
                    elif [[ "$w" == "theme" ]]; then
                        seen_cmd=1
                    fi
                done
                if (( pos_idx == 0 )); then
                    mapfile -t COMPREPLY < <(compgen -W "{theme_actions}" -- "$cur")
                fi
            fi
            ;;
        close-popups|dismiss|restore)
            if [[ "$cur" == -* ]]; then
                mapfile -t COMPREPLY < <(compgen -W "-h --help" -- "$cur")
            fi
            ;;
    esac
}}

complete -F _fabricctl fabricctl
"""


def generate_zsh_completion() -> str:
    """Return the zsh completion script for `fabricctl`."""
    cmd_entries = _zsh_items(COMMANDS, COMMAND_DESCRIPTIONS)
    widget_entries = _zsh_items(VALID_TARGETS, WIDGET_DESCRIPTIONS)
    expand_entries = _zsh_items(EXPANDABLE_TARGETS, WIDGET_DESCRIPTIONS)
    action_entries = _zsh_items(VALID_ACTIONS, ACTION_DESCRIPTIONS)
    media_src_entries = _zsh_items(MEDIA_SOURCES, MEDIA_SOURCE_DESCRIPTIONS)
    media_act_entries = _zsh_items(MEDIA_ACTIONS, MEDIA_ACTION_DESCRIPTIONS)
    theme_act_entries = _zsh_items(THEME_ACTIONS, THEME_ACTION_DESCRIPTIONS)
    shell_entries = _zsh_items(SUPPORTED_SHELLS, SHELL_DESCRIPTIONS)

    return f"""#compdef fabricctl

_fabricctl_widgets() {{
    local -a widgets
    widgets=(
{widget_entries}
    )
    if compset -P '*,'; then
        _describe -t widgets 'widget target' widgets
    else
        _describe -t widgets 'widget target' widgets
    fi
}}

_fabricctl_expandable_widgets() {{
    local -a widgets
    widgets=(
{expand_entries}
    )
    if compset -P '*,'; then
        _describe -t widgets 'expandable widget' widgets
    else
        _describe -t widgets 'expandable widget' widgets
    fi
}}

_fabricctl_tab_args() {{
    local -a widgets actions
    widgets=(
{widget_entries}
    )
    actions=(
{action_entries}
    )
    if (( CURRENT == 2 )); then
        if compset -P '*,'; then
            _describe -t widgets 'widget target' widgets
        else
            _describe -t widgets 'widget target' widgets
        fi
    else
        if compset -P '*,'; then
            _describe -t widgets 'widget target' widgets
        else
            _describe -t actions 'tab action' actions
            _describe -t widgets 'widget target' widgets
        fi
    fi
}}

_fabricctl_media_source() {{
    local -a sources
    sources=(
{media_src_entries}
    )
    _describe -t media-sources 'media source' sources
}}

_fabricctl_media_action() {{
    local -a actions
    actions=(
{media_act_entries}
    )
    _describe -t media-actions 'media action' actions
}}

_fabricctl_theme_action() {{
    local -a actions
    actions=(
{theme_act_entries}
    )
    _describe -t theme-actions 'theme action' actions
}}

_fabricctl_shells() {{
    local -a shells
    shells=(
{shell_entries}
    )
    _describe -t shells 'shell' shells
}}

_fabricctl_commands() {{
    local -a commands
    commands=(
{cmd_entries}
    )
    _describe -t commands 'fabricctl command' commands
}}

_fabricctl() {{
    local context state state_descr line
    typeset -A opt_args

    _arguments -C \\
        '(-h --help)'{{-h,--help}}'[Show help message]' \\
        '--version[Show version information]' \\
        '1:command:_fabricctl_commands' \\
        '*::arg:->subcmd'

    case "$state" in
        subcmd)
            case "${{line[1]}}" in
                run)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '--config[Path to config.json]:config file:_files -g "*.json(-.)"' \\
                        '--css[Path to generated GTK3 CSS]:css file:_files -g "*.css(-.)"' \\
                        '--light-css[Path to generated light GTK3 CSS]:css file:_files -g "*.css(-.)"' \\
                        '--dark-css[Path to generated dark GTK3 CSS]:css file:_files -g "*.css(-.)"' \\
                        '--start-visible[Reveal compact center island on startup]'
                    ;;
                status|preview|hide|toggle-preview)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '*:widget:_fabricctl_widgets'
                    ;;
                expand|toggle-expand)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '*:expandable widget:_fabricctl_expandable_widgets'
                    ;;
                tab)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '*:argument:_fabricctl_tab_args'
                    ;;
                media)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '1:source:_fabricctl_media_source' \\
                        '2:action:_fabricctl_media_action'
                    ;;
                theme)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '1:action:_fabricctl_theme_action'
                    ;;
                completions)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]' \\
                        '1:shell:_fabricctl_shells'
                    ;;
                close-popups|dismiss|restore)
                    _arguments \\
                        '(-h --help)'{{-h,--help}}'[Show help message]'
                    ;;
            esac
            ;;
    esac
}}

_fabricctl "$@"
"""


def generate_fish_completion() -> str:
    """Return the fish completion script for `fabricctl`."""
    lines = [
        "# fish completion for fabricctl",
        "complete -c fabricctl -e",
        "",
        "function __fabricctl_no_subcommand",
        "    set -l cmd (commandline -opc)",
        "    for word in $cmd[2..]",
        "        switch $word",
        "            case '-*'",
        "                continue",
        "            case '*'",
        "                return 1",
        "        end",
        "    end",
        "    return 0",
        "end",
        "",
        "function __fabricctl_subcommand_arg_count",
        "    set -l sub $argv[1]",
        "    set -l cmd (commandline -opc)",
        "    set -l seen 0",
        "    set -l count 0",
        "    for word in $cmd[2..]",
        "        if test $seen -eq 1",
        "            if not string match -q -- '-*' $word",
        "                set count (math $count + 1)",
        "            end",
        "        else if test $word = $sub",
        "            set seen 1",
        "        end",
        "    end",
        "    echo $count",
        "end",
        "",
        "# Global options",
        "complete -c fabricctl -n '__fabricctl_no_subcommand' -s h -l help -d 'Show help message'",
        "complete -c fabricctl -n '__fabricctl_no_subcommand' -l version -d 'Show version information'",
        "",
        "# Subcommands",
    ]

    for cmd in COMMANDS:
        desc = COMMAND_DESCRIPTIONS[cmd].replace("'", "\\'")
        lines.append(
            f"complete -c fabricctl -n '__fabricctl_no_subcommand' -f -a '{cmd}' -d '{desc}'"
        )

    lines.extend(
        [
            "",
            "# run",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -s h -l help -d 'Show help message'",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -l config -r -F -d 'Path to config.json'",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -l css -r -F -d 'Path to generated GTK3 CSS'",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -l light-css -r -F -d 'Path to generated GTK3 CSS for light mode'",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -l dark-css -r -F -d 'Path to generated GTK3 CSS for dark mode'",
            "complete -c fabricctl -n '__fish_seen_subcommand_from run' -l start-visible -d 'Reveal compact center island on startup'",
            "",
            "# Widget target commands",
        ]
    )

    for cmd in ("status", "preview", "hide", "toggle-preview"):
        lines.append(
            f"complete -c fabricctl -n '__fish_seen_subcommand_from {cmd}' -s h -l help -d 'Show help message'"
        )
        for tgt in VALID_TARGETS:
            desc = WIDGET_DESCRIPTIONS[tgt].replace("'", "\\'")
            lines.append(
                f"complete -c fabricctl -n '__fish_seen_subcommand_from {cmd}' -f -a '{tgt}' -d '{desc}'"
            )

    lines.append("")
    lines.append("# Expandable widget commands")
    for cmd in ("expand", "toggle-expand"):
        lines.append(
            f"complete -c fabricctl -n '__fish_seen_subcommand_from {cmd}' -s h -l help -d 'Show help message'"
        )
        for tgt in EXPANDABLE_TARGETS:
            desc = WIDGET_DESCRIPTIONS[tgt].replace("'", "\\'")
            lines.append(
                f"complete -c fabricctl -n '__fish_seen_subcommand_from {cmd}' -f -a '{tgt}' -d '{desc}'"
            )

    lines.append("")
    lines.append("# tab")
    lines.append(
        "complete -c fabricctl -n '__fish_seen_subcommand_from tab' -s h -l help -d 'Show help message'"
    )
    for tgt in VALID_TARGETS:
        desc = WIDGET_DESCRIPTIONS[tgt].replace("'", "\\'")
        lines.append(
            f"complete -c fabricctl -n '__fish_seen_subcommand_from tab' -f -a '{tgt}' -d '{desc}'"
        )
    for act in VALID_ACTIONS:
        desc = ACTION_DESCRIPTIONS[act].replace("'", "\\'")
        lines.append(
            "complete -c fabricctl -n '__fish_seen_subcommand_from tab; and test (__fabricctl_subcommand_arg_count tab) -ge 1' "
            f"-f -a '{act}' -d '{desc}'"
        )

    lines.append("")
    lines.append("# media")
    lines.append(
        "complete -c fabricctl -n '__fish_seen_subcommand_from media' -s h -l help -d 'Show help message'"
    )
    for src in MEDIA_SOURCES:
        desc = MEDIA_SOURCE_DESCRIPTIONS[src].replace("'", "\\'")
        lines.append(
            "complete -c fabricctl -n '__fish_seen_subcommand_from media; and test (__fabricctl_subcommand_arg_count media) -eq 0' "
            f"-f -a '{src}' -d '{desc}'"
        )
    for act in MEDIA_ACTIONS:
        desc = MEDIA_ACTION_DESCRIPTIONS[act].replace("'", "\\'")
        lines.append(
            "complete -c fabricctl -n '__fish_seen_subcommand_from media; and test (__fabricctl_subcommand_arg_count media) -eq 1' "
            f"-f -a '{act}' -d '{desc}'"
        )

    lines.append("")
    lines.append("# theme")
    lines.append(
        "complete -c fabricctl -n '__fish_seen_subcommand_from theme' -s h -l help -d 'Show help message'"
    )
    for act in THEME_ACTIONS:
        desc = THEME_ACTION_DESCRIPTIONS[act].replace("'", "\\'")
        lines.append(
            "complete -c fabricctl -n '__fish_seen_subcommand_from theme; and test (__fabricctl_subcommand_arg_count theme) -eq 0' "
            f"-f -a '{act}' -d '{desc}'"
        )

    lines.append("")
    lines.append("# completions")
    lines.append(
        "complete -c fabricctl -n '__fish_seen_subcommand_from completions' -s h -l help -d 'Show help message'"
    )
    for sh in SUPPORTED_SHELLS:
        desc = SHELL_DESCRIPTIONS[sh].replace("'", "\\'")
        lines.append(
            "complete -c fabricctl -n '__fish_seen_subcommand_from completions; and test (__fabricctl_subcommand_arg_count completions) -eq 0' "
            f"-f -a '{sh}' -d '{desc}'"
        )

    lines.append("")
    lines.append("# Flagless commands")
    for cmd in ("close-popups", "dismiss", "restore"):
        lines.append(
            f"complete -c fabricctl -n '__fish_seen_subcommand_from {cmd}' -s h -l help -d 'Show help message'"
        )

    lines.append("")
    return "\n".join(lines)


def generate_nushell_completion() -> str:
    """Return the nushell completion module for `fabricctl`."""
    widget_rows = _nu_records(VALID_TARGETS, WIDGET_DESCRIPTIONS)
    expand_rows = _nu_records(EXPANDABLE_TARGETS, WIDGET_DESCRIPTIONS)
    action_rows = _nu_records(VALID_ACTIONS, ACTION_DESCRIPTIONS)
    media_src_rows = _nu_records(MEDIA_SOURCES, MEDIA_SOURCE_DESCRIPTIONS)
    media_act_rows = _nu_records(MEDIA_ACTIONS, MEDIA_ACTION_DESCRIPTIONS)
    theme_act_rows = _nu_records(THEME_ACTIONS, THEME_ACTION_DESCRIPTIONS)
    shell_rows = _nu_records(SUPPORTED_SHELLS, SHELL_DESCRIPTIONS)

    return f"""# Nushell completions for fabricctl

def "nu-complete fabricctl widgets" [] {{
    [
{widget_rows}
    ]
}}

def "nu-complete fabricctl expandable widgets" [] {{
    [
{expand_rows}
    ]
}}

def "nu-complete fabricctl tab args" [] {{
    [
{widget_rows}
{action_rows}
    ]
}}

def "nu-complete fabricctl media source" [] {{
    [
{media_src_rows}
    ]
}}

def "nu-complete fabricctl media action" [] {{
    [
{media_act_rows}
    ]
}}

def "nu-complete fabricctl theme action" [] {{
    [
{theme_act_rows}
    ]
}}

def "nu-complete fabricctl shells" [] {{
    [
{shell_rows}
    ]
}}

# Fabric Dynamic Island & edge widget daemon and CLI controller
export extern "fabricctl" [
    --help(-h)    # Show help message
    --version     # Show version information
]

# Run the Fabric daemon
export extern "fabricctl run" [
    --config: path     # Path to config.json
    --css: path        # Path to generated GTK3 CSS
    --light-css: path  # Path to generated GTK3 CSS for light mode
    --dark-css: path   # Path to generated GTK3 CSS for dark mode
    --start-visible    # Reveal compact center island on startup
    --help(-h)         # Show help message
]

# Inspect or control widgets (tab WIDGET... ACTION)
export extern "fabricctl tab" [
    ...args: string@"nu-complete fabricctl tab args"  # Widget targets followed by action
    --help(-h)                                       # Show help message
]

# Print JSON state for widgets
export extern "fabricctl status" [
    ...targets: string@"nu-complete fabricctl widgets"  # Widget target(s)
    --help(-h)                                          # Show help message
]

# Reveal preview state for widgets
export extern "fabricctl preview" [
    ...targets: string@"nu-complete fabricctl widgets"  # Widget target(s)
    --help(-h)                                          # Show help message
]

# Expand widgets
export extern "fabricctl expand" [
    ...targets: string@"nu-complete fabricctl expandable widgets"  # Expandable widget target(s)
    --help(-h)                                                     # Show help message
]

# Collapse widgets back to bump
export extern "fabricctl hide" [
    ...targets: string@"nu-complete fabricctl widgets"  # Widget target(s)
    --help(-h)                                          # Show help message
]

# Toggle widgets between bump and preview
export extern "fabricctl toggle-preview" [
    ...targets: string@"nu-complete fabricctl widgets"  # Widget target(s)
    --help(-h)                                          # Show help message
]

# Toggle widgets between bump/preview and expanded
export extern "fabricctl toggle-expand" [
    ...targets: string@"nu-complete fabricctl expandable widgets"  # Expandable widget target(s)
    --help(-h)                                                     # Show help message
]

# Close active popups (notification, volume, brightness, music)
export extern "fabricctl close-popups" [
    --help(-h)  # Show help message
]

# Dismiss active or latest notification
export extern "fabricctl dismiss" [
    --help(-h)  # Show help message
]

# Restore most recently dismissed notification
export extern "fabricctl restore" [
    --help(-h)  # Show help message
]

# Control MPD or MPRIS playback and show the temporary music popup
export extern "fabricctl media" [
    source: string@"nu-complete fabricctl media source"  # Media source
    action: string@"nu-complete fabricctl media action"  # Media control action
    --help(-h)                                           # Show help message
]

# Inspect or live-switch the active light/dark color scheme
export extern "fabricctl theme" [
    action?: string@"nu-complete fabricctl theme action"  # Theme action (status, light, dark, toggle, auto)
    --help(-h)                                            # Show help message
]

# Print shell completion script
export extern "fabricctl completions" [
    shell: string@"nu-complete fabricctl shells"  # Target shell
    --help(-h)                                    # Show help message
]
"""


def generate_completion(shell: str) -> str:
    """Return completion script text for `shell` (`bash`, `zsh`, `fish`, or `nushell`)."""
    normalized = (shell or "").strip().lower()
    if normalized == "bash":
        return generate_bash_completion()
    if normalized == "zsh":
        return generate_zsh_completion()
    if normalized == "fish":
        return generate_fish_completion()
    if normalized == "nushell":
        return generate_nushell_completion()
    raise ValueError(f"Unsupported shell '{shell}' (choose from {', '.join(SUPPORTED_SHELLS)})")


def write_all_completions(out_dir: Path) -> dict[str, Path]:
    """Write completion files for all supported shells into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    filenames = {
        "bash": "fabricctl.bash",
        "zsh": "_fabricctl",
        "fish": "fabricctl.fish",
        "nushell": "fabricctl.nu",
    }
    written: dict[str, Path] = {}
    for shell, fname in filenames.items():
        target = out_dir / fname
        target.write_text(generate_completion(shell), encoding="utf-8")
        written[shell] = target
    return written


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate fabricctl shell completions")
    parser.add_argument("--out-dir", required=True, help="Directory where completion files are written")
    args = parser.parse_args(argv)
    write_all_completions(Path(args.out_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
