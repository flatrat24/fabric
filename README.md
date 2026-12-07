> [!IMPORTANT]
> **100% AI-GENERATED CODEBASE** — This entire codebase (Python source, UI widgets, Nix modules, tests, and documentation) is AI generated.

<div align="center">

<img src="docs/static/images/fabric-logo.svg" alt="Fabric Island logo" width="84" height="84" />

<h1>Fabric Island</h1>

<p>Modular Wayland desktop shell built on GTK3, Cairo, and <code>gtk-layer-shell</code> for Niri.</p>

<p>
  <kbd><strong>100% AI-GENERATED CODEBASE</strong></kbd> &bull;
  <kbd>GPL-3.0-or-later</kbd>
</p>

<p>
  <a href="#showcase">Showcase</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="docs/content/users/installation.md">Installation</a> •
  <a href="docs/content/users/configuration.md">Configuration</a> •
  <a href="docs/content/users/fabricctl.md"><code>fabricctl</code></a> •
  <a href="docs/content/developers/architecture.md">Developers</a> •
  <a href="LICENSE">License</a>
</p>

</div>

---

Fabric Island attaches minimal bumps to screen edges. Bumps open into floating **preview** pills and **expanded** panels on hover or `fabricctl` commands.

## Quick Start

Serve the full documentation website (guides, configuration reference, and `pydoc` API):

```bash
nix run git+https://codeberg.org/flatrat24/fabric#documentation
```

Run the shell directly with Nix:

```bash
nix run git+https://codeberg.org/flatrat24/fabric -- run
```

See the [Installation Guide](docs/content/users/installation.md) for NixOS, Home Manager, and `mkFabric` setup, the [Configuration Guide](docs/content/users/configuration.md) for layout and theme options, and the [`fabricctl` Reference](docs/content/users/fabricctl.md) for D-Bus commands and shell completions (`bash`, `zsh`, `fish`, `nushell`).

## Showcase

### Center Pill, OSDs, Music, and Notification Popups

![Center Island compact and popup modes](docs/static/images/showcase/center-states.png)

### Audio/Visual Widget and Notifications

| Audio/Visual | Notifications |
| --- | --- |
| ![Audio/Visual preview and expanded panel](docs/static/images/showcase/audio-visual.png) | ![Notifications preview and expanded panel](docs/static/images/showcase/notifications.png) |

### Columns, Workspaces, Services, and Calendar

![Columns hover preview and Workspaces flyout](docs/static/images/showcase/columns-workspaces.png)

![Services cards and Calendar grid](docs/static/images/showcase/services-calendar.png)

### Real System in Action (Niri + Wayland)

![Notifications and Calendar previews open simultaneously on live Niri desktop](docs/static/images/showcase/live/notifications-and-calendar.png)

| Columns Live Hover Preview | Center Notification Popup |
| --- | --- |
| ![Columns hover preview with live LibreWolf thumbnail](docs/static/images/showcase/live/columns-hover-preview.png) | ![Center Island notification popup on live desktop](docs/static/images/showcase/live/center-notification-popup.png) |

| Services Expanded Panel | Volume OSD & Open Panel |
| --- | --- |
| ![Services Bluetooth expanded panel on live desktop](docs/static/images/showcase/live/services-bluetooth-expanded.png) | ![Center Volume OSD alongside Services panel](docs/static/images/showcase/live/volume-osd-and-services.png) |

## Documentation

Read all guides on the Zola documentation site:

```bash
nix run git+https://codeberg.org/flatrat24/fabric#documentation
```

For source documentation, widget walkthroughs, and API references, see [Architecture](docs/content/developers/architecture.md), [Widget Walkthrough](docs/content/developers/widget-walkthrough.md), and [Contributing](docs/content/developers/contributing.md).

## License

Licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE).
