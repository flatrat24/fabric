# Fabric Island (`my-fabric` v1.0.1)

A modular Wayland desktop shell built on [Fabric](https://github.com/Fabric-Development/fabric), GTK3, Cairo, and `gtk-layer-shell` for [Niri](https://github.com/YaLTeR/niri).

Widgets sit along any screen edge as minimal **idle bumps**, smoothly morph into **preview** views on hover or keybind, and expand into interactive panels without stealing compositor focus until needed.

## Features

- **Unified 4-Edge Shell Host**: Shared [`IslandModuleWindow`](src/ui/shell.py), [`WidgetModule`](src/ui/module_base.py), Cairo [`IslandShellBox`](src/ui/helpers.py), and [`SmoothAxisClip`](src/ui/helpers.py) drive consistent animations, hover/leave hysteresis, animation interaction locks, and keyboard dismissal across all widgets.
- **Built-in Modular Widgets**:
  - **Center Island** (`center`, top center): Time/date/battery pill, media OSD & volume/brightness level bar, notification popup stack, collapsible **Play Controls** (MPRIS + MPD), **Notifications**, and **Audio Outputs**.
  - **Columns** (`columns`, top left): Per-column Niri window overview with live hover cards; stays open while hovered when focusing windows.
  - **Workspaces** (`workspaces`, left top): Niri workspace strip with flyout column/window inspection; stays open while hovered.
  - **Services** (`services`, top right): Compact hardware & connectivity pills (`network`, `bluetooth`, `tailscale`/`wireguard`, plus configured remote hosts with automatic local hostname exclusion).
  - **Calendar** (`calendar`, right top): Current/next event preview bar (`NOW` badge for active events) and smooth-scrolling Monday-start calendar grid + upcoming `.ics` events list with `khal`-compatible category colors.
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
my-fabric [--config PATH] [--css PATH] [--start-visible] [--version] [COMMAND]
```

| Command | Effect |
| --- | --- |
| `my-fabric run` (or no args) | Start the Wayland shell daemon and D-Bus control service |
| `my-fabric status [WIDGET...]` | Print JSON snapshot for `center`, `columns`, `workspaces`, `services`, `calendar`, or `all` |
| `my-fabric preview [WIDGET...]` | Reveal preview mode for target widget(s) |
| `my-fabric expand [WIDGET]` | Expand a single widget (enforced mutual exclusion) |
| `my-fabric toggle-preview [WIDGET...]` | Toggle target widget(s) between bump and preview |
| `my-fabric toggle-expand [WIDGET]` | Toggle a widget between bump/preview and expanded |
| `my-fabric hide [WIDGET...]` | Collapse target widget(s) back to bump |
| `my-fabric dismiss` / `restore` | Dismiss active notifications or restore the latest dismissed entry |
| `my-fabric media <mpd\|mpris> <action>` | Trigger playback actions (`play-pause`, `previous`, `next`, `preview`) |

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Configuration & Options Reference](docs/configuration.md)
- [Building Custom Widgets](docs/custom-widgets.md)
- [Contributing & Release Guide](docs/contributing.md)

## License

Licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for full terms.
