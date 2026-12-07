+++
template = "landing.html"
title = "Fabric Island"

[extra]
version = "v1.0.1"
section_order = ["hero", "easy_command", "showcase", "live_showcase", "final_cta"]

[extra.hero]
title = "Fabric Island"
badge = "v1.0.1 • Wayland + Niri"
ai_tag = "100% AI-Generated Codebase"
description = "Attached edge bumps. Floating panels. Nix-ready."
ai_notice = "This entire codebase (Python source, UI widgets, Nix modules, tests, and documentation) is AI generated."
gradient_opacity = 30
cta_buttons = [
    { text = "Showcase", url = "/users/showcase/", style = "primary" },
    { text = "Install", url = "/users/installation/", style = "secondary" },
    { text = "Configuration", url = "/users/configuration/", style = "secondary" },
    { text = "fabricctl", url = "/users/fabricctl/", style = "secondary" },
    { text = "Dev Guide", url = "/developers/architecture/", style = "secondary" },
    { text = "API (pydoc)", url = "/developers/api/", style = "secondary" },
]

[extra.easy_command_section]
title = "Quick Commands"
description = "Run the shell, control widgets, or serve these docs."

[[extra.easy_command_section.tabs]]
name = "Run Shell"
command = "nix run git+https://codeberg.org/flatrat24/fabric -- run"

[[extra.easy_command_section.tabs]]
name = "Control"
command = "fabricctl toggle-expand audio-visual"

[[extra.easy_command_section.tabs]]
name = "Status"
command = "fabricctl status"

[[extra.easy_command_section.tabs]]
name = "Serve Docs"
command = "nix run git+https://codeberg.org/flatrat24/fabric#documentation"

[[extra.easy_command_section.tabs]]
name = "Install Guide"
link = "/users/installation/"

[extra.showcase_section]
title = "Showcase"
subtitle = "True 1-1 GTK3 renders of all seven Fabric Island widgets."

[[extra.showcase_section.tabs]]
title = "Center Island & Popups"
description = "Compact clock/battery pill plus volume, brightness, music, and notification popups."
image = "/images/showcase/center-states.png"
dark_image = "/images/showcase/dark/center-states.png"
wide = true

[[extra.showcase_section.tabs]]
title = "Audio & Visual"
description = "MPRIS/MPD playback, per-app audio streams, display brightness, and screen recording."
image = "/images/showcase/audio-visual.png"
dark_image = "/images/showcase/dark/audio-visual.png"

[[extra.showcase_section.tabs]]
title = "Notifications"
description = "Unread count badge, source app launch buttons, and quick notification triage."
image = "/images/showcase/notifications.png"
dark_image = "/images/showcase/dark/notifications.png"

[[extra.showcase_section.tabs]]
title = "Columns & Workspaces"
description = "Window strip hover previews paired with a workspace live-thumbnail flyout."
image = "/images/showcase/columns-workspaces.png"
dark_image = "/images/showcase/dark/columns-workspaces.png"

[[extra.showcase_section.tabs]]
title = "Services & Calendar"
description = "Wi-Fi, Bluetooth, WireGuard, host latency checks, and Monday-start .ics schedules."
image = "/images/showcase/services-calendar.png"
dark_image = "/images/showcase/dark/services-calendar.png"

[extra.live_showcase_section]
title = "Real System in Action"
subtitle = "Live Wayland + Niri desktop captures showing Fabric Island edge widgets, popups, and hover previews."

[[extra.live_showcase_section.tabs]]
title = "Notifications & Calendar Previews"
description = "Simultaneous Notifications preview (top-left) and Calendar upcoming-event preview (top-right) floating over Niri windows."
image = "/images/showcase/live/notifications-and-calendar.png"
wide = true

[[extra.live_showcase_section.tabs]]
title = "Columns Live Window Preview"
description = "Hovering a column tile displays a live zwlr_screencopy thumbnail of the LibreWolf window."
image = "/images/showcase/live/columns-hover-preview.png"

[[extra.live_showcase_section.tabs]]
title = "Center Island Notification Popup"
description = "Transient screenshot notification card anchored at the top-center edge."
image = "/images/showcase/live/center-notification-popup.png"

[[extra.live_showcase_section.tabs]]
title = "Services Expanded Panel"
description = "Expanded top-right Services panel displaying Wi-Fi, Bluetooth, WireGuard, and remote host pills."
image = "/images/showcase/live/services-bluetooth-expanded.png"

[[extra.live_showcase_section.tabs]]
title = "Volume OSD & Open Panel"
description = "Center Volume OSD progress bar appearing concurrently alongside an expanded Services panel."
image = "/images/showcase/live/volume-osd-and-services.png"

[extra.final_cta_section]
title = "Build a Widget"
description = "Follow the audio-visual walkthrough or open the pydoc API index."
button = { text = "Open Widget Walkthrough", url = "/developers/widget-walkthrough/" }
+++
