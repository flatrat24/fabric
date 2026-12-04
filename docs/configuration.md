# Configuration & Options Reference

Fabric Island supports configuration through:
1. **NixOS / Home Manager modules** (`nixosModules.default` / `homeManagerModules.default`) under `services.fabricIsland.*`
2. **Standalone Flake Builder** (`fabricLib.${system}.mkFabric { config = ...; palette = ...; colors = ...; }`)
3. **Runtime JSON & CSS** (`--config path/to/config.json --css path/to/style.css` or `FABRIC_ISLAND_CONFIG` / `FABRIC_ISLAND_CSS`)

All option defaults live in [`nix/defaults.nix`](../nix/defaults.nix) and schemas in [`nix/options.nix`](../nix/options.nix).

## Global Options (`services.fabricIsland`)

| Option | Default | Description |
| --- | --- | --- |
| `enable` | `false` | Install package and configure options |
| `systemdEnable` | `true` | Register `systemd.user.services.fabric` under `graphical-session.target` |
| `package` | `null` | Optional prebuilt package override |
| `opacity` | `0.94` | Global background opacity (`0.0`–`1.0`) for widget shells |
| `reducedMotion` | `null` | Force reduced motion (`null` follows `gtk-enable-animations`) |
| `transitionMs` | `250` | Animation duration in milliseconds |
| `borderWidth` | `3` | Unified shell and control border width in pixels |
| `flareRadius` | `14` | Concave corner flare radius where shells meet the screen edge |
| `bumpWidth` / `bumpDepth` | `200` / `5` | Default idle bump length along / depth away from screen edge |
| `bumpHoverPadding` | `8` | Invisible hover hit-padding around idle bumps |
| `hoverDelayMs` / `leaveDelayMs` | `120` / `200` | Enter delay before preview & unhover collapse hysteresis delay |
| `edgeMargin` | `12` | Minimum screen-edge clearance margin when centered-bump widgets expand toward display edges |
| `ellipsizedTextScroll` | `"always"` | Horizontal scroll behavior for ellipsized text (`"always"`, `"hover"`, or `"never"`) |
| `batteryWarningThreshold` | `20` | Battery percentage threshold for warning color |
| `batteryCriticalThreshold` | `10` | Battery percentage threshold for critical color |
| `durations.notification` | `5.0` | Temporary notification popup duration in seconds |
| `durations.music` | `3.0` | Temporary music popup duration in seconds |
| `durations.volume` | `1.5` | Temporary volume bar popup duration in seconds |
| `durations.brightness` | `1.5` | Temporary brightness bar popup duration in seconds |
| `durations.compactIdle` | `5000` | Preview timeout in milliseconds when triggered by keybind/CLI while unhovered |
| `notificationMode` | `"auto"` | `"auto"`, `"daemon"`, or `"monitor"` |
| `notificationHistoryLimit` | `50` | Max notifications stored in memory |
| `maxPopupNotifications` | `4` | Max simultaneous non-expanded popup cards |
| `suppressPopupsWhenExternalDaemon` | `true` | Suppress popups if another daemon owns `org.freedesktop.Notifications` |
| `excludeSelfHost` | `true` | Omit local machine short hostname from `remoteHosts` checks |
| `remoteHosts` | `[ ]` | List of `{ name = "..."; address = "..."; }` hosts for Services tab |

## Widget Placement & Sizing

Every widget (`center`, `notifications`, `audioVisual`, `columns`, `workspaces`, `services`, `calendar`) exposes uniform placement and sizing fields (`<widget>.*` in Nix, camelCase in JSON):

- `enabled` (`bool`)
- `edge` (`"top" | "bottom" | "left" | "right"`)
- `anchor` (`str`, e.g. `"top left"`, `"top right"`, `"top"`, `"bottom"`)
- `marginTop`, `marginRight`, `marginBottom`, `marginLeft` (`int` >= 0)
- `bumpWidth`, `bumpDepth` (`null` or `int` > 0 — `bumpWidth` is along the edge, `bumpDepth` extends into the screen regardless of horizontal vs. vertical orientation; `null` uses the global default)
- `hoverPadding`, `hoverDelayMs`, `leaveDelayMs`, `edgeMargin` (`null` uses the global default)
- `maxPreviewWidth`, `maxPreviewHeight`
- `maxExpandedWidth`, `maxExpandedHeight`
- `opacity` (`null` or `0.0`–`1.0` per-widget shell override)

### Default Layout Symmetry

| Widget | Edge | Anchor | Offset | Bump Size (`width` x `depth`) |
| --- | --- | --- | --- | --- |
| `notifications` | `top` | `top left` | `marginLeft = 360` | `200x5` |
| `center` | `top` | `top` | centered | `200x5` |
| `audioVisual` | `top` | `top right` | `marginRight = 360` | `200x5` |
| `columns` | `top` | `top left` | `marginLeft = 48` | `200x5` |
| `workspaces` | `left` | `top left` | `marginTop = 48` | `200x5` (`5x200` rendered) |
| `services` | `top` | `top right` | `marginRight = 48` | `200x5` |
| `calendar` | `right` | `top right` | `marginTop = 48` | `200x5` (`5x200` rendered) |

Both top corners (`columns` + `workspaces` on top-left; `services` + `calendar` on top-right) sit equidistant (`48px`) from their respective corners, while `notifications` and `audioVisual` flank `center` (`360px` offsets) with uniform `200x5` bumps.

## Audio/Visual Sections & Recording

Configure initial collapse states for the Audio/Visual widget's dropdown sections (`PLAY CONTROLS`, `AUDIO OUTPUTS`, `VISUAL DISPLAY`), while `Notifications` expands directly to a scrollable card list without a dropdown wrapper:

```nix
services.fabricIsland.audioVisual.sections = {
  playControls.defaultOpen = true;
  audioOutputs.defaultOpen = false;
  visualDisplay.defaultOpen = true;
};

services.fabricIsland.recording = {
  directory = null; # null defaults to XDG_DOWNLOAD_DIR
  filenameFormat = "Recording from %Y-%m-%d %H-%M-%S";
  extension = "ogv";
  countdownSeconds = 3;
  openCommand = "xdg-open";
  notifyOnFinish = true;
  openDirectoryCommand = "xdg-open";
};
```

Each dropdown header (`PLAY CONTROLS`, `AUDIO OUTPUTS`, `VISUAL DISPLAY`) is clickable across its entire row to toggle open/collapsed.

## Calendar Configuration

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

Supported color values in `categoryColors`:
- Standard `khal` color names (`dark green`, `dark blue`, `dark red`, `light cyan`, `yellow`, etc.)
- Theme palette/accent tokens (`base01`–`base05`, `fg00`–`fg02`, `bg00`–`bg02`, `grey00`–`grey02`)
- Explicit hex colors (`#RRGGBB` or `RRGGBB`)

## Theme Palette & Semantic Colors

Semantic `colors.*` entries default to `null`, automatically deriving from `palette` (`active = palette.base02`, `brightness = palette.base03`, `hover = palette.base04`, `info = palette.base02`, `urgent = palette.base01`):

```nix
services.fabricIsland.palette = {
  bg00 = "FAF4ED";
  bg01 = "FFFAF3";
  bg02 = "F2E9E1";
  fg00 = "575279";
  fg01 = "797593";
  fg02 = "6E6A86";
  grey00 = "D8D0C8";
  grey01 = "EAE2DA";
  grey02 = "C8C0B8";
  base01 = "B4637A";
  base02 = "6E9D79";
  base03 = "EA9D34";
  base04 = "56949F";
  base05 = "286983";
};

services.fabricIsland.colors = {
  active = null;     # null -> palette.base02
  brightness = null; # null -> palette.base03
  hover = null;      # null -> palette.base04
  info = null;       # null -> palette.base02
  urgent = null;     # null -> palette.base01
};
```
