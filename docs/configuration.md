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
| `bumpWidth` / `bumpHeight` | `200` / `5` | Default idle bump dimensions along/from screen edge |
| `bumpHoverPadding` | `8` | Invisible hover hit-padding around idle bumps |
| `hoverDelayMs` / `leaveDelayMs` | `120` / `200` | Enter delay before preview & leave hysteresis delay |
| `notificationMode` | `"auto"` | `"auto"`, `"daemon"`, or `"monitor"` |
| `notificationHistoryLimit` | `50` | Max notifications stored in memory |
| `maxPopupNotifications` | `4` | Max simultaneous non-expanded popup cards |
| `suppressPopupsWhenExternalDaemon` | `true` | Suppress popups if another daemon owns `org.freedesktop.Notifications` |
| `excludeSelfHost` | `true` | Omit local machine short hostname from `remoteHosts` checks |
| `remoteHosts` | `[ ]` | List of `{ name = "..."; address = "..."; }` hosts for Services tab |

## Widget Placement & Sizing

Every widget (`center`, `columns`, `workspaces`, `services`, `calendar`) exposes uniform placement and sizing fields (`<widget>.*` in Nix, lowercase camelCase in JSON):

- `enabled` (`bool`)
- `edge` (`"top" | "bottom" | "left" | "right"`)
- `anchor` (`str`, e.g. `"top left"`, `"top right"`, `"top"`, `"bottom"`)
- `marginTop`, `marginRight`, `marginBottom`, `marginLeft` (`int` >= 0)
- `bumpWidth`, `bumpHeight` (`int` > 0)
- `hoverPadding`, `hoverDelayMs`, `leaveDelayMs`
- `maxPreviewWidth`, `maxPreviewHeight`
- `maxExpandedWidth`, `maxExpandedHeight`
- `opacity` (`null` or `0.0`–`1.0` per-widget shell override)

### Default Layout Symmetry

| Widget | Edge | Anchor | Offset | Bump Size |
| --- | --- | --- | --- | --- |
| `center` | `top` | `top` | centered | `200x5` |
| `columns` | `top` | `top left` | `marginLeft = 48` | `200x5` |
| `workspaces` | `left` | `top left` | `marginTop = 48` | `5x200` |
| `services` | `top` | `top right` | `marginRight = 48` | `200x5` |
| `calendar` | `right` | `top right` | `marginTop = 48` | `5x200` |

Both top corners (`columns` + `workspaces` on top-left; `services` + `calendar` on top-right) sit equidistant (`48px`) from their respective corners with uniform `200px` bumps.

## Center Island Sections

Configure initial collapse states for the Center Island expanded panel:

```nix
services.fabricIsland.center.sections = {
  playControls.defaultOpen = true;
  notifications.defaultOpen = true;
  audioOutputs.defaultOpen = false;
};
```

Each section header (`PLAY CONTROLS`, `NOTIFICATIONS`, `AUDIO OUTPUTS`) is clickable across its entire row to toggle open/collapsed.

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
  active = "6E9D79";     # online / NOW badge / selected event border
  brightness = "EA9D34"; # brightness OSD bar
  hover = "286983";      # hover & active accents
  info = "56949F";       # volume bar & normal notifications
  urgent = "B4637A";     # warnings & critical states
};
```
