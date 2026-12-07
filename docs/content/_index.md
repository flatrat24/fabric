+++
template = "landing.html"
title = "Fabric Island"

[extra]
version = "v1.0.1"
section_order = ["hero", "easy_command", "showcase", "final_cta"]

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

[[extra.showcase_section.cards]]
name = "Center & Popups"
title = "Center Pill, OSDs, Music, and Notifications"
description = "Volume, brightness, music, and notification popups float cleanly near the top edge."
image = "/images/showcase/center-states.png"

[[extra.showcase_section.cards]]
name = "Audio & Visual"
title = "Media, Audio Streams, and Visual Display"
description = "Control brightness, volume, MPRIS/MPD players, per-app streams, and recording."
image = "/images/showcase/audio-visual.png"

[[extra.showcase_section.cards]]
name = "Notifications"
title = "Notifications History Widget"
description = "Inspect unread count badges, open source apps, or clear messages."
image = "/images/showcase/notifications.png"

[[extra.showcase_section.cards]]
name = "Columns & Workspaces"
title = "Niri Columns and Workspace Flyout"
description = "Hover window buttons or workspace badges to inspect windows and live previews."
image = "/images/showcase/columns-workspaces.png"

[[extra.showcase_section.cards]]
name = "Services & Calendar"
title = "System Services and ICS Calendar"
description = "Monitor Wi-Fi, Bluetooth, WireGuard, remote hosts, and Monday-start schedules."
image = "/images/showcase/services-calendar.png"

[extra.final_cta_section]
title = "Build a Widget"
description = "Follow the audio-visual walkthrough or open the pydoc API index."
button = { text = "Open Widget Walkthrough", url = "/developers/widget-walkthrough/" }
+++
