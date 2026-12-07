+++
title = "Showcase"
description = "Visual tour of all seven widgets and center popup modes."
weight = 1
+++

Fabric Island places seven compact bumps along screen edges. Each widget moves between three states:

1. **Bump**: Thin indicator attached to the screen edge (`75x5 px` by default).
2. **Preview**: Floating summary pill (`4 px` from the edge by default) shown on hover or keybind.
3. **Expanded**: Floating interactive panel. Only one expanded panel opens at a time.

## Widget Overview

| Widget | Edge | Preview | Expanded Panel |
| --- | --- | --- | --- |
| `center` | `top` | Date, time, battery | Preview-only; hosts popups |
| `notifications` | `top` | Unread count, latest summary, clear | Scrollable notification list |
| `audio-visual` | `top` | Active audio stream count and names | Play Controls, Audio Outputs, Visual Display |
| `columns` | `top` | Niri column strip with hover previews | Preview-only |
| `workspaces` | `left` | Occupied workspace numbers | Live window flyout |
| `services` | `top` | Network, Bluetooth, VPN, host pills | Service cards and actions |
| `calendar` | `right` | Active or next event pill | Month grid and upcoming `.ics` list |

## Center Island Popups

The `center` widget hosts compact status and temporary popups near the top edge:

- **Compact**: Clock and battery pill (`Super+Space` or hover).
- **Volume OSD**: Progress bar shown on PipeWire or PulseAudio volume changes.
- **Brightness OSD**: Amber bar shown on sysfs backlight changes.
- **Music OSD**: Temporary player card triggered by `fabricctl media`.
- **Notifications**: Stacked cards with `open` and dismiss buttons.

Hover over a popup to pause auto-dismiss. Click a popup to open `notifications` or `audio-visual`.

<div class="showcase-theme-frame">
  <img class="showcase-img-light" src="/images/showcase/center-states.png" alt="Center Island compact and popup modes" />
  <img class="showcase-img-dark" src="/images/showcase/dark/center-states.png" alt="Center Island compact and popup modes" />
</div>

## Notifications Widget

Inspect unread badges, open the source application, or dismiss items in preview or expanded view.

<div class="showcase-theme-frame">
  <img class="showcase-img-light" src="/images/showcase/notifications.png" alt="Notifications preview and expanded panel" />
  <img class="showcase-img-dark" src="/images/showcase/dark/notifications.png" alt="Notifications preview and expanded panel" />
</div>

## Audio/Visual Widget

Expand `audio-visual` to access system sliders and three collapsible sections:

- **System Sliders**: Display brightness and default sink volume with mute toggle.
- **Play Controls**: MPRIS media players and MPD playback, seek bar, and stream volume.
- **Audio Outputs**: Per-application audio output volume, mute, and window focus.
- **Visual Display**: Niri output specs and `wl-screenrec` screen recording controls.

<div class="showcase-theme-frame">
  <img class="showcase-img-light" src="/images/showcase/audio-visual.png" alt="Audio/Visual preview and expanded panel" />
  <img class="showcase-img-dark" src="/images/showcase/dark/audio-visual.png" alt="Audio/Visual preview and expanded panel" />
</div>

## Columns and Workspaces

- **Columns**: Hover window buttons to preview individual column tiles.
- **Workspaces**: Hover or click a workspace to open a flyout with live `zwlr_screencopy_manager_v1` window thumbnails.

<div class="showcase-theme-frame">
  <img class="showcase-img-light" src="/images/showcase/columns-workspaces.png" alt="Columns hover preview and Workspaces flyout" />
  <img class="showcase-img-dark" src="/images/showcase/dark/columns-workspaces.png" alt="Columns hover preview and Workspaces flyout" />
</div>

## Services and Calendar

- **Services**: View and control Wi-Fi, Bluetooth, WireGuard, Tailscale, and remote host latency.
- **Calendar**: View Monday-start weeks with colored category dots from local `.ics` files.

<div class="showcase-theme-frame">
  <img class="showcase-img-light" src="/images/showcase/services-calendar.png" alt="Services cards and Calendar grid" />
  <img class="showcase-img-dark" src="/images/showcase/dark/services-calendar.png" alt="Services cards and Calendar grid" />
</div>

## Live System in Action

These full-desktop captures show Fabric Island running on a live Niri session with tiled browser, Neovim, and terminal windows.

### Columns Hover Preview

Hovering a tile in `columns` reveals a live `zwlr_screencopy_manager_v1` thumbnail for the target window.

<div class="showcase-theme-frame">
  <img src="/images/showcase/live/columns-hover-preview.png" alt="Live Niri desktop showing Columns hover preview with LibreWolf thumbnail" />
</div>

### Center Notification Popup

Incoming desktop notifications appear as floating cards at the top-center island without covering the workspace.

<div class="showcase-theme-frame">
  <img src="/images/showcase/live/center-notification-popup.png" alt="Live Niri desktop showing Center Island notification popup" />
</div>

### Notifications & Calendar Previews

Multiple edge widgets stay independent and can preview simultaneously—here showing `notifications` on the left and `calendar` on the right.

<div class="showcase-theme-frame">
  <img src="/images/showcase/live/notifications-and-calendar.png" alt="Live Niri desktop showing Notifications and Calendar previews open simultaneously" />
</div>

### Services Expanded Panel

Expanding `services` reveals status pills and detail cards for Wi-Fi, Bluetooth, WireGuard, and remote hosts.

<div class="showcase-theme-frame">
  <img src="/images/showcase/live/services-bluetooth-expanded.png" alt="Live Niri desktop showing Services expanded Bluetooth panel" />
</div>

### Volume OSD Alongside Open Panel

Hardware volume changes trigger the Center Island progress bar concurrently while an edge widget panel stays open.

<div class="showcase-theme-frame">
  <img src="/images/showcase/live/volume-osd-and-services.png" alt="Live Niri desktop showing Center Volume OSD alongside Services panel" />
</div>
