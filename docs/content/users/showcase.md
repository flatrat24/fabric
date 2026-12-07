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

![Center Island compact and popup modes](/images/showcase/center-states.png)

## Notifications Widget

Inspect unread badges, open the source application, or dismiss items in preview or expanded view.

![Notifications preview and expanded panel](/images/showcase/notifications.png)

## Audio/Visual Widget

Expand `audio-visual` to access system sliders and three collapsible sections:

- **System Sliders**: Display brightness and default sink volume with mute toggle.
- **Play Controls**: MPRIS media players and MPD playback, seek bar, and stream volume.
- **Audio Outputs**: Per-application audio output volume, mute, and window focus.
- **Visual Display**: Niri output specs and `wl-screenrec` screen recording controls.

![Audio/Visual preview and expanded panel](/images/showcase/audio-visual.png)

## Columns and Workspaces

- **Columns**: Hover window buttons to preview individual column tiles.
- **Workspaces**: Hover or click a workspace to open a flyout with live `zwlr_screencopy_manager_v1` window thumbnails.

![Columns hover preview and Workspaces flyout](/images/showcase/columns-workspaces.png)

## Services and Calendar

- **Services**: View and control Wi-Fi, Bluetooth, WireGuard, Tailscale, and remote host latency.
- **Calendar**: View Monday-start weeks with colored category dots from local `.ics` files.

![Services cards and Calendar grid](/images/showcase/services-calendar.png)
