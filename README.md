# Fabric Island (`fabricctl` v1.0.1)

A modular Wayland desktop shell built on [Fabric](https://github.com/Fabric-Development/fabric), GTK3, Cairo, and `gtk-layer-shell` for [Niri](https://github.com/YaLTeR/niri).

Widgets sit along any screen edge as minimal **idle bumps**, smoothly morph into **preview** views on hover or keybind, and expand into interactive panels without stealing compositor focus until needed.

## Features

- **Unified 4-Edge Shell Host & UI Element Library**: Shared [`IslandModuleWindow`](src/ui/shell.py), [`WidgetModule`](src/ui/module_base.py), Cairo [`IslandShellBox`](src/ui/helpers.py), and [`src/ui/elements/`](src/ui/elements/__init__.py) primitives (`UIButton`, `UISlider`, `UIMediaImage`, `UIDropdownList`, `UICard`, `UIWindowView`, `UIPill`, `UIPopup`, etc.) drive consistent horizontal/vertical layouts, hover/leave hysteresis, multi-widget layering, and keyboard dismissal.
- **Built-in Modular Widgets**:
  - **Center Island** (`center`, top center): Preview-only time/date/battery pill plus unified popup host (`UIPopup`) for volume/brightness OSD, media OSD, and stacked notifications (clicking popups opens `notifications` or `audio-visual`; hovering pauses dismissal).
  - **Notifications** (`notifications`, top left of center): Preview shows unread count, latest summary, and clear action; expands directly into a scrollable notification card list.
  - **Audio/Visual** (`audio-visual`, top right of center): Compact now-playing preview; expands into collapsible **Play Controls** (MPRIS + MPD), **Audio Outputs**, and **Visual Display** (sysfs backlight brightness, Niri display outputs, `wl-screenrec` screen recording toggle with active blinking dot).
  - **Columns** (`columns`, top left): Per-column Niri window overview with live hover cards; stays open while hovered when focusing windows.
  - **Workspaces** (`workspaces`, left top): Niri workspace strip with flyout column/window inspection; stays open while hovered.
  - **Services** (`services`, top right): Compact hardware & connectivity pills (`network`, `bluetooth`, `tailscale`/`wireguard`, plus configured remote hosts with automatic local hostname exclusion).
  - **Calendar** (`calendar`, right top): Current/next event preview bar (`active` badge for ongoing events) and infinite O(1)-windowed Monday-start calendar grid + `.ics` events list with `khal`-compatible category colors.
- **First-Class Nix Flake Distribution**: Exposes `packages.default`, `checks.default`, `devShells.default`, `fabricLib`, `nixosModules.default`, and `homeManagerModules.default`.

## Quick Installation

Add the flake input (NixOS or Home Manager):

```nix
inputs.fabric = {
  url = "git+https://codeberg.org/flatrat24/fabric";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

### NixOS Module

```nix
{ inputs, ... }: {
  imports = [ inputs.fabric.nixosModules.default ];

  services.fabricIsland = {
    enable = true;
    systemdEnable = true;
    opacity = 0.94;
    calendar = {
      directory = "~/.calendar";
      categoryColors = {
        personal = "dark green";
        work = "dark blue";
      };
    };
  };
}
```

### Standalone Package Builder (`fabricLib.mkFabric`)

```nix
fabricPkg = inputs.fabric.fabricLib.${pkgs.stdenv.hostPlatform.system}.mkFabric {
  palette = { ... };
  colors = { ... };
  config = {
    excludeSelfHost = true;
    remoteHosts = [
      { name = "server"; address = "10.0.0.2"; }
    ];
  };
};
```

## CLI Control

```text
fabricctl [--version] COMMAND ...
```

All widget-targeting commands require explicit widget argument(s) (`center`, `notifications`, `audio-visual`, `columns`, `workspaces`, `services`, `calendar`, or `all`).

| Command | Effect |
| --- | --- |
| `fabricctl run [--config PATH] [--css PATH] [--start-visible]` | Start the Wayland shell daemon and D-Bus control service |
| `fabricctl status WIDGET...` | Print JSON snapshot for target widget(s) or `all` |
| `fabricctl preview WIDGET...` | Reveal preview mode for target widget(s) (`durations.compactIdle` ms when unhovered) |
| `fabricctl expand WIDGET...` | Expand widget(s) (`notifications`, `audio-visual`, `services`, `calendar`, or `all`) |
| `fabricctl toggle-preview WIDGET...` | Toggle target widget(s) between bump and preview |
| `fabricctl toggle-expand WIDGET...` | Toggle expandable widget(s) between bump/preview and expanded |
| `fabricctl hide WIDGET...` | Collapse target widget(s) back to bump |
| `fabricctl close-popups` | Dismiss active center popups (notification, volume, brightness, music) |
| `fabricctl dismiss` / `restore` | Dismiss active notifications or restore the latest dismissed entry |
| `fabricctl media <mpd\|mpris> <action>` | Trigger playback actions (`play-pause`, `previous`, `next`, `preview`) |

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Configuration & Options Reference](docs/configuration.md)
- [Building Custom Widgets](docs/custom-widgets.md)
- [Contributing & Release Guide](docs/contributing.md)

## License

Licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for full terms.
