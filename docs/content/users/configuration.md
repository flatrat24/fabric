+++
title = "Configuration"
description = "Options, layout placement, theme palette, and section defaults."
weight = 3
+++

Configure Fabric Island in three ways:

1. NixOS or Home Manager: `services.fabricIsland.*`
2. Flake builder: `fabricLib.${system}.mkFabric { config = ...; light = ...; dark = ...; colorScheme = ...; }`
3. Runtime files: `--config path/to/config.json --css path/to/style.css` (or `--light-css` / `--dark-css`, and `FABRIC_ISLAND_CONFIG`, `FABRIC_ISLAND_CSS`, `FABRIC_ISLAND_LIGHT_CSS`, `FABRIC_ISLAND_DARK_CSS`)

All defaults live in `nix/defaults.nix`, schemas in `nix/options.nix`, and parsers in `src/config.py`.

## Global Options

| Option | Default | Effect |
| --- | --- | --- |
| `enable` | `false` | Install `fabricctl` and enable module |
| `systemdEnable` | `true` | Enable `systemd.user.services.fabric` |
| `package` | `null` | Override package derivation |
| `opacity` | `0.94` | Shell background opacity (`0.0` to `1.0`) |
| `reducedMotion` | `null` | Disable animations (`null` follows GTK setting) |
| `transitionMs` | `250` | Animation duration in milliseconds |
| `borderWidth` | `3` | Border width in pixels |
| `flareRadius` | `14` | Concave corner flare radius in pixels |
| `floating` | `true` | Float preview, popup, and expanded shapes away from screen edge |
| `floatingGap` | `4` | Gap in pixels between floating shapes and screen edge |
| `bumpWidth` | `75` | Default idle bump length along edge |
| `bumpDepth` | `5` | Default idle bump depth into screen |
| `bumpHoverPadding` | `8` | Invisible hover padding around bumps |
| `hoverDelayMs` | `120` | Delay before hover opens preview |
| `leaveDelayMs` | `200` | Delay before unhover closes preview |
| `edgeMargin` | `12` | Minimum distance from screen corners |
| `ellipsizedTextScroll` | `"hover"` | Marquee scroll mode: `"always"`, `"hover"`, or `"never"` |
| `batteryWarningThreshold` | `20` | Warning battery percentage |
| `batteryCriticalThreshold` | `10` | Critical battery percentage |
| `notificationMode` | `"auto"` | `"auto"`, `"daemon"`, or `"monitor"` |
| `notificationHistoryLimit` | `50` | Maximum stored notifications |
| `maxPopupNotifications` | `4` | Maximum simultaneous popup cards |
| `suppressPopupsWhenExternalDaemon` | `true` | Hide notification popups if another daemon owns D-Bus |
| `excludeSelfHost` | `true` | Hide local host from `remoteHosts` |
| `remoteHosts` | `[ ]` | List of `{ name = "..."; address = "..."; }` |

## Popup and Idle Durations

```nix
services.fabricIsland.durations = {
  notification = 5.0; # seconds
  music = 3.0;        # seconds
  volume = 1.5;       # seconds
  brightness = 1.5;   # seconds
  compactIdle = 5000; # milliseconds
};
```

## Widget Placement and Sizing

Each widget (`center`, `notifications`, `audioVisual`, `columns`, `workspaces`, `services`, `calendar`) accepts these options:

- `enabled` (`bool`)
- `edge` (`"top"`, `"bottom"`, `"left"`, or `"right"`)
- `anchor` (`"top"`, `"top left"`, `"top right"`, `"bottom"`, etc.)
- `marginTop`, `marginRight`, `marginBottom`, `marginLeft` (`int >= 0`)
- `bumpWidth`, `bumpDepth` (`null` uses global default)
- `bumpPosition` (`null` uses static margins; see below)
- `floating`, `floatingGap` (`null` uses global default)
- `hoverPadding`, `hoverDelayMs`, `leaveDelayMs`, `edgeMargin` (`null` uses global default)
- `maxPreviewWidth`, `maxPreviewHeight`
- `maxExpandedWidth`, `maxExpandedHeight`
- `opacity` (`null` uses global `opacity`)

### Calculated Bump Position

Use `bumpPosition` to place the center of a widget bump at a percentage of monitor width or height away from an anchor point:

```nix
services.fabricIsland.notifications.bumpPosition = {
  anchor = "top left";  # starting edge anchor
  direction = "right";  # "left" | "right" | "up" | "down"
  percent = 25;         # distance (%) from anchor to bump center
};
```

- `left` and `right` use a percentage of monitor width.
- `up` and `down` use a percentage of monitor height.

### Default Layout

| Widget | Edge | Anchor | Offset |
| --- | --- | --- | --- |
| `columns` | `top` | `top left` | `marginLeft = 48` |
| `notifications` | `top` | `top left` | `marginLeft = 360` |
| `center` | `top` | `top` | centered |
| `audioVisual` | `top` | `top right` | `marginRight = 360` |
| `services` | `top` | `top right` | `marginRight = 48` |
| `workspaces` | `left` | `top left` | `marginTop = 48` |
| `calendar` | `right` | `top right` | `marginTop = 48` |

## Audio/Visual and Recording

```nix
services.fabricIsland.audioVisual.sections = {
  playControls.defaultOpen = true;
  audioOutputs.defaultOpen = false;
  visualDisplay.defaultOpen = true;
};

services.fabricIsland.recording = {
  directory = null; # null uses XDG_DOWNLOAD_DIR
  filenameFormat = "Recording from %Y-%m-%d %H-%M-%S";
  extension = "ogv";
  countdownSeconds = 3;
  openCommand = "xdg-open";
  notifyOnFinish = true;
  openDirectoryCommand = "xdg-open";
};
```

## Calendar

```nix
services.fabricIsland.calendar = {
  directory = "~/.calendar";
  ignoreHiddenDirs = true;
  includeDirs = [ ];
  excludeDirs = [ ];
  categoryColors = {
    personal = "dark green";
    work = "dark blue";
    school = "dark magenta";
    ".archive" = "fg01";
  };
  defaultColor = "base04";
  upcomingDays = 30;
  upcomingLimit = 25;
  refreshIntervalSeconds = 60;
};
```

`categoryColors` accepts `khal` color names, palette tokens (`base01`–`base05`, `fg00`–`fg02`, `bg00`–`bg02`, `grey00`–`grey02`), and hex strings (`#RRGGBB`).

## Theme Palette and Semantic Colors

Configure light and dark mode colors directly, and choose how the active theme is selected:

- `colorScheme`: `"auto"` (default; follows `org.gnome.desktop.interface` `color-scheme` / `xdg-desktop-portal` `org.freedesktop.appearance` `color-scheme` and live-switches without restarting via `fabricctl theme`), `"light"`, or `"dark"`.
- `light.palette` / `dark.palette`: hex palette overrides (`bg00`, `bg01`, `bg02`, `fg00`, `fg01`, `fg02`, `grey00`, `grey01`, `grey02`, `base00`–`base15`) for light and dark modes (defaulting to Rosé Pine Dawn and Rosé Pine Moon).
- `light.colors` / `dark.colors`: mode-specific semantic accent overrides (`hover`, `active`, `urgent`, `info`, `brightness`, `bump`).
- `palette` / `colors`: base fallback palette and semantic overrides used when mode-specific overrides are not set.

```nix
services.fabricIsland = {
  colorScheme = "auto";
  light = {
    palette = {
      bg00 = "FAF4ED";
      fg00 = "575279";
    };
    colors.hover = "907AA9";
  };
  dark = {
    palette = {
      bg00 = "232136";
      fg00 = "E0DEF4";
    };
    colors.hover = "C4A7E7";
  };
};
```
