{
  description = "Modular edge-attached Dynamic Island and desktop widgets built on Fabric";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
    systems.url = "github:nix-systems/default-linux";
    flake-utils = {
      url = "github:numtide/flake-utils";
      inputs.systems.follows = "systems";
    };
    fabric = {
      url = "github:Fabric-Development/fabric";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = inputs @ {
    nixpkgs,
    flake-utils,
    ...
  }: flake-utils.lib.eachDefaultSystem (system: let
    pkgs = nixpkgs.legacyPackages.${system};
    fabricLib = import ./nix/fabric.nix {
      inherit
        pkgs
        inputs;
      inherit
        (pkgs) lib;
      pypkgs = pkgs.python312Packages;
    };
  in {
    inherit
      fabricLib;
    packages.default = fabricLib.mkFabric {};
    checks.default = fabricLib.mkFabric {};
    devShells.default = pkgs.mkShell {
      packages = [
        fabricLib.pythonEnv
        pkgs.at-spi2-core
        pkgs.cairo
        pkgs.cinnamon-desktop
        pkgs.gdk-pixbuf
        pkgs.glib.out
        pkgs.gobject-introspection
        pkgs.gtk-layer-shell
        pkgs.gtk3
        pkgs.harfbuzz
        pkgs.pango.out
      ];
      shellHook = ''
        export PYTHONPATH="$PWD:$PYTHONPATH"
        export GI_TYPELIB_PATH="${pkgs.lib.makeSearchPath "lib/girepository-1.0" [
          pkgs.at-spi2-core
          pkgs.cinnamon-desktop
          pkgs.gdk-pixbuf
          pkgs.glib.out
          pkgs.gobject-introspection
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.harfbuzz
          pkgs.pango.out
        ]}"
        export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [
          pkgs.cairo
          pkgs.cinnamon-desktop
          pkgs.gdk-pixbuf
          pkgs.glib.out
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.pango.out
        ]}"
      '';
    };
  }) // {
    homeManagerModules.default = import ./nix/hm-module.nix { inherit inputs; };
    nixosModules.default = import ./nix/nixos-module.nix { inherit inputs; };
  };
}
