+++
title = "fabricctl CLI"
description = "Control widgets, inspect state, manage popups, and install shell completions."
weight = 4
+++

`fabricctl` runs the shell daemon and sends commands to the running instance over D-Bus (`org.Fabric.fabric.fabric-island`).

```text
fabricctl [--version] COMMAND ...
```

## Widget Targets

Every widget command requires explicit target names:

- All widgets: `center`, `notifications`, `audio-visual`, `columns`, `workspaces`, `services`, `calendar`, `all`
- Expandable widgets: `notifications`, `audio-visual`, `services`, `calendar`, `all`

Separate multiple targets with spaces or commas:

```bash
fabricctl status center columns
fabricctl hide center,columns
```

## Commands

| Command | Arguments | Action |
| --- | --- | --- |
| `run` | `[--config PATH] [--css PATH] [--start-visible]` | Start the daemon and D-Bus server |
| `status` | `WIDGET...` | Print JSON state for widgets |
| `preview` | `WIDGET...` | Open preview state |
| `expand` | `WIDGET...` | Open expanded panel (expandable widgets only) |
| `hide` | `WIDGET...` | Collapse widgets to bump |
| `toggle-preview` | `WIDGET...` | Toggle between bump and preview |
| `toggle-expand` | `WIDGET...` | Toggle between bump/preview and expanded |
| `tab` | `WIDGET... ACTION` | Run `status`, `preview`, `expand`, `hide`, `toggle-preview`, or `toggle-expand` |
| `close-popups` | — | Close active center popups |
| `dismiss` | — | Dismiss active or latest notification |
| `restore` | — | Restore last dismissed notification |
| `media` | `<mpd\|mpris> <action>` | Run `play-pause`, `toggle`, `previous`, `prev`, `next`, or `preview` |
| `theme` | `<status\|light\|dark\|toggle\|auto>` | Inspect or live-switch the active color scheme without restarting |
| `completions` | `<bash\|zsh\|fish\|nushell>` | Print shell completion script |

## Niri Keybind Examples

```kdl
binds {
    XF86Open            { spawn-sh "fabricctl close-popups"; }
    Shift+XF86Open      { spawn-sh "fabricctl restore"; }
    Mod+XF86Open        { spawn-sh "fabricctl toggle-preview all"; }
    Mod+1               { spawn-sh "fabricctl toggle-preview workspaces"; }
    Mod+Shift+1         { spawn-sh "fabricctl toggle-expand workspaces"; }
    Mod+3               { spawn-sh "fabricctl toggle-preview notifications"; }
    Mod+Shift+3         { spawn-sh "fabricctl toggle-expand notifications"; }
    Mod+5               { spawn-sh "fabricctl toggle-preview audio-visual"; }
    Mod+Shift+5         { spawn-sh "fabricctl toggle-expand audio-visual"; }
    XF86AudioPlay       { spawn-sh "fabricctl media mpd play-pause"; }
    Shift+XF86AudioPlay { spawn-sh "fabricctl media mpris play-pause"; }
}
```

## Shell Completions

Shell completions for bash, zsh, fish, and nushell are installed automatically with no setup required when using the Nix package, NixOS module, or Home Manager module:

- **Bash**: `share/bash-completion/completions/fabricctl`
- **Zsh**: `share/zsh/site-functions/_fabricctl`
- **Fish**: `share/fish/vendor_completions.d/fabricctl.fish`
- **Nushell**: `share/nushell/vendor/autoload/fabricctl.nu`

On NixOS, `services.fabricIsland.enable = true` automatically links all four completion trees into `/run/current-system/sw/share`.

### Manual / Standalone Fallback

If running outside Nix without packaged completion paths, emit the completion script directly via `fabricctl completions`:

```bash
# Bash
source <(fabricctl completions bash)

# Zsh
mkdir -p ~/.zsh/completions && fabricctl completions zsh > ~/.zsh/completions/_fabricctl

# Fish
fabricctl completions fish | source

# Nushell
fabricctl completions nushell | save -f ~/.config/nushell/fabricctl.nu
```
