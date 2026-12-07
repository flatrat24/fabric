+++
title = "Services"
description = "Complete reference for system, compositor, media, and notification services under src/services/."
weight = 4
+++

All service providers live in [`src.services`](/developers/api/services/src-services/). Every service handles its own background watchers and exposes a `shutdown()` method to clean up sockets, threads, and D-Bus subscriptions.

## Compositor and Window Previews

### `src.services.niri` ([API](/developers/api/services/src-services-niri/) • [pydoc](/pydoc/src.services.niri.html))

- **`NiriIntegration`**: Connects to the Niri IPC socket (`niri msg -j event-stream`), emits `NiriState` snapshots to subscribers, resolves active `Gdk.Monitor` geometry, captures and restores focused windows, and focuses windows or workspaces.
- Key snapshots: `NiriState`, `WorkspaceInfo`, `WindowInfo`, `ColumnsSnapshot`, `OutputInfo`.

### `src.services.screencopy` ([API](/developers/api/services/src-services-screencopy/) • [pydoc](/pydoc/src.services.screencopy.html))

- **`WindowPreviewService`**: Captures live Wayland window thumbnails using `zwlr_screencopy_manager_v1`, caches `GdkPixbuf.Pixbuf` frames off-screen, and notifies subscribed `UIWindowView` cards.

## Audio, Display, and Hardware Feedback

### `src.services.audio` ([API](/developers/api/services/src-services-audio/) • [pydoc](/pydoc/src.services.audio.html))

- **`PactlAudioBackend`**: Runs a thread-safe `pactl subscribe` watcher (with `RLock`-guarded `GLib.idle_add` dispatch and automatic reconnect), reads/sets default sink volume and mute, and lists sink inputs.
- **`AudioOutputsService`**: Tracks `AudioOutputStream` records, filters event streams, marks running PipeWire serials via `pw-dump`, and provides `toggle_mute(stream_id)` and `set_volume(stream_id, pct)`.
- **`find_matching_audio_stream(...)`**: Matches an MPD or MPRIS player to its PipeWire output stream.

### `src.services.feedback` ([API](/developers/api/services/src-services-feedback/) • [pydoc](/pydoc/src.services.feedback.html))

- **`FeedbackWatcher`**: Combines `PactlAudioBackend` speaker events with `Gio.FileMonitor` + `NETLINK_KOBJECT_UEVENT` backlight and power supply watchers. Emits `FeedbackState(percentage, muted)` callbacks.
- Helpers: `pick_backlight_device()`, `read_backlight_percentage()`, `write_backlight_percentage()`.

### `src.services.display` ([API](/developers/api/services/src-services-display/) • [pydoc](/pydoc/src.services.display.html))

- **`DisplayService`**: Lists active Niri display outputs and runs `wl-screenrec` screen recording with countdown timers, `DisplaySnapshot` updates, and finish callbacks (`open_finished_recording()`, `delete_finished_recording()`).

### `src.services.battery` ([API](/developers/api/services/src-services-battery/) • [pydoc](/pydoc/src.services.battery.html))

- **`BatteryService`**: Reads battery state from UPower (`org.freedesktop.UPower`) or `/sys/class/power_supply` (`read_battery_from_sysfs`) and emits `BatteryInfo` updates.

## Media Playback

### `src.services.mpris` ([API](/developers/api/services/src-services-mpris/) • [pydoc](/pydoc/src.services.mpris.html))

- **`MprisService`**: Pure D-Bus MPRIS watcher (`org.mpris.MediaPlayer2.*`). Supports multi-player selection, play/pause/next/previous/seek, and local album art loading into `MprisState`.

### `src.services.mpd` ([API](/developers/api/services/src-services-mpd/) • [pydoc](/pydoc/src.services.mpd.html))

- **`MpdService`**: Event-driven native MPD TCP/Unix client using `idle player`. Tracks `MpdState`, elapsed position, and local album art.

## Notifications, Calendar, and Connectivity

### `src.services.notifications` ([API](/developers/api/services/src-services-notifications/) • [pydoc](/pydoc/src.services.notifications.html))

- **`NotificationService`**: Implements or monitors `org.freedesktop.Notifications`, keeps bounded history (`NotificationRecord`), detects external daemons (`mako`), and supports `dismiss(local_id)` and `restore_last()`.

### `src.services.calendar` ([API](/developers/api/services/src-services-calendar/) • [pydoc](/pydoc/src.services.calendar.html))

- **`CalendarService`**: Parses `.ics` files with `icalendar` and `recurring-ical-events`, watches directories via `Gio.FileMonitor`, builds Monday-aligned 4-week grid models, and resolves `khal`-compatible `categoryColors`.

### `src.services.services` ([API](/developers/api/services/src-services-services/) • [pydoc](/pydoc/src.services.services.html))

- **`ServicesService`**: Monitors NetworkManager, BlueZ, `systemd-resolved`, Tailscale, WireGuard interfaces, and configured `remoteHosts` pings asynchronously.
