+++
title = "Installation"
description = "Install Fabric Island with NixOS, Home Manager, or the standalone flake."
weight = 2
+++

## Requirements

- Linux with Wayland and `gtk-layer-shell` support (tested on Niri).
- PipeWire or PulseAudio (`pactl`) for audio controls and volume OSD.
- `wl-screenrec` for screen recording (optional).
- `xdg-utils` for opening recorded videos and directories (optional).

## 1. Add the Flake Input

Add Fabric Island to `flake.nix`:

```nix
{
  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
    fabric = {
      url = "git+https://codeberg.org/flatrat24/fabric";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };
}
```

## 2. NixOS Module

Import `inputs.fabric.nixosModules.default`:

```nix
{ inputs, ... }: {
  imports = [ inputs.fabric.nixosModules.default ];

  services.fabricIsland = {
    enable = true;
    systemdEnable = true;
    opacity = 0.94;
  };
}
```

This installs `fabricctl`, installs shell completions for bash, zsh, fish, and nushell, and registers `systemd.user.services.fabric`.

## 3. Home Manager Module

Import `inputs.fabric.homeManagerModules.default`:

```nix
{ inputs, ... }: {
  imports = [ inputs.fabric.homeManagerModules.default ];

  services.fabricIsland = {
    enable = true;
    systemdEnable = true;
  };
}
```

## 4. Standalone Package (`mkFabric`)

Build a standalone wrapped package with custom config and light/dark palettes:

```nix
fabricPkg = inputs.fabric.fabricLib.${pkgs.stdenv.hostPlatform.system}.mkFabric {
  colorScheme = "auto";
  light.palette = {
    bg00 = "FAF4ED";
    fg00 = "575279";
    base04 = "56949F";
    base05 = "907AA9";
  };
  dark.palette = {
    bg00 = "232136";
    fg00 = "E0DEF4";
    base04 = "9CCFD8";
    base05 = "C4A7E7";
  };
  config = {
    opacity = 0.94;
    remoteHosts = [
      { name = "server"; address = "10.0.0.2"; }
    ];
  };
};
```

## 5. Run Without Installing

Run directly from the repository or flake URL:

```bash
nix run git+https://codeberg.org/flatrat24/fabric -- run
```

## 6. Local Development Shell

Enter the Nix shell to run tests or edit source files:

```bash
git clone https://codeberg.org/flatrat24/fabric
cd fabric
nix develop
python3 -m src.main run
```
