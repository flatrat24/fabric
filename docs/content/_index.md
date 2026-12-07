+++
template = "landing.html"
title = "Fabric Island"

[extra]
version = "v1.0.1"
section_order = ["hero", "easy_command", "showcase", "features", "final_cta"]

[extra.hero]
title = "Fabric Island"
badge = "v1.0.1 • Wayland + Niri"
description = "Attached edge bumps. Floating panels. Nix-ready."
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
subtitle = "True GTK3 renders of the seven Fabric Island widgets."

[[extra.showcase_section.tabs]]
name = "Center & Popups"
title = "Center Pill, OSDs, Music, and Notifications"
description = "Volume, brightness, music, and notification popups float cleanly near the top edge."
image = "/images/showcase/center-states.png"

[[extra.showcase_section.tabs]]
name = "Audio & Visual"
title = "Media, Audio Streams, and Visual Display"
description = "Control brightness, volume, MPRIS/MPD players, per-app streams, and recording."
image = "/images/showcase/audio-visual.png"

[[extra.showcase_section.tabs]]
name = "Notifications"
title = "Notifications History Widget"
description = "Inspect unread count badges, open source apps, or clear messages."
image = "/images/showcase/notifications.png"

[[extra.showcase_section.tabs]]
name = "Columns & Workspaces"
title = "Niri Columns and Workspace Flyout"
description = "Hover window buttons or workspace badges to inspect windows and live previews."
image = "/images/showcase/columns-workspaces.png"

[[extra.showcase_section.tabs]]
name = "Services & Calendar"
title = "System Services and ICS Calendar"
description = "Monitor Wi-Fi, Bluetooth, WireGuard, remote hosts, and Monday-start schedules."
image = "/images/showcase/services-calendar.png"

[extra.features_section]
title = "System Map"
description = "Select a section from the top menu or cards below."

[[extra.features_section.features]]
title = "Seven Edge Widgets"
desc = "Center, notifications, audio-visual, columns, workspaces, services, calendar."
icon = "layer-group"

[[extra.features_section.features]]
title = "Installation & Nix"
desc = "NixOS module, Home Manager module, and mkFabric builder."
icon = "download"

[[extra.features_section.features]]
title = "Configuration"
desc = "Edge placement, bump size, palette tokens, and durations."
icon = "sliders"

[[extra.features_section.features]]
title = "fabricctl CLI"
desc = "D-Bus widget control with bash, zsh, fish, and nushell completions."
icon = "terminal"

[[extra.features_section.features]]
title = "Developer Guide"
desc = "Architecture, widget walkthrough, UI elements, services, and helpers."
icon = "code"

[[extra.features_section.features]]
title = "pydoc API Reference"
desc = "Live module docs generated directly from Python source."
icon = "book"

[extra.final_cta_section]
title = "Build a Widget"
description = "Follow the audio-visual walkthrough or open the pydoc API index."
button = { text = "Open Widget Walkthrough", url = "/developers/widget-walkthrough/" }
+++
