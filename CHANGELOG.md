# Changelog

> **AI-Generated Codebase:** This entire codebase is AI generated.

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.1]

### Fixed
- Clicking the header of an expanded widget now collapses it to its preview immediately instead of
  waiting for the pointer to move. The collapse runs after GTK finishes dispatching the click, no longer
  re-parses module data on the UI thread, forces a layout/paint pass, and re-derives hover state from the
  real pointer position once the layout settles.

## [1.0.0]

First versioned release.

### Added
- Unified edge-attached shell (`IslandModuleWindow`) with `BUMP` → `PREVIEW` → `EXPANDED` states for the
  `center`, `columns`, `workspaces`, `services`, and `calendar` widgets.
- Calendar widget: current/next event preview, Monday-start scrolling grid, and `.ics` event list with
  `khal`-compatible category colors. Selected event details are shown inline in the expanded header row.
- Nix flake with `packages.default`, `devShells.default`, `fabricLib.mkFabric`, a NixOS module, and a
  Home Manager module.
- GPL-3.0-or-later license, README, and `docs/` (configuration, architecture, contributing, custom widgets).

### Changed
- Selecting a calendar event no longer changes its card height.

### Removed
- Placeholder calendar events.
