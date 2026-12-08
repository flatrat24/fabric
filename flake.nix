# Notice: This entire codebase is AI generated.
{
  description = "Modular edge-attached Dynamic Island and desktop widgets built on Fabric (100% AI-generated codebase)";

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
    goyo = {
      url = "github:hahwul/goyo";
      flake = false;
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
    giTypelibPath = pkgs.lib.makeSearchPath "lib/girepository-1.0" [
      pkgs.at-spi2-core
      pkgs.gdk-pixbuf
      pkgs.glib.out
      pkgs.gobject-introspection
      pkgs.gtk-layer-shell
      pkgs.gtk3
      pkgs.harfbuzz
      pkgs.pango.out
    ];
    ldLibraryPath = pkgs.lib.makeLibraryPath [
      pkgs.cairo
      pkgs.gdk-pixbuf
      pkgs.glib.out
      pkgs.gtk-layer-shell
      pkgs.gtk3
      pkgs.pango.out
    ];
    docsSite = pkgs.stdenv.mkDerivation {
      pname = "fabric-docs-site";
      version = "1.0.1";
      src = pkgs.lib.fileset.toSource {
        root = ./.;
        fileset = pkgs.lib.fileset.difference
          (pkgs.lib.fileset.unions [ ./src ./docs ])
          (pkgs.lib.fileset.unions [
            (pkgs.lib.fileset.maybeMissing ./docs/public)
            (pkgs.lib.fileset.maybeMissing ./docs/themes)
            (pkgs.lib.fileset.maybeMissing ./docs/static/pydoc)
            (pkgs.lib.fileset.maybeMissing ./docs/content/developers/api)
          ]);
      };
      nativeBuildInputs = [
        pkgs.cacert
        pkgs.zola
      ];
      buildPhase = ''
        runHook preBuild
        export HOME="$TMPDIR"
        export XDG_CACHE_HOME="$TMPDIR/.cache"
        export SSL_CERT_FILE="${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"

        cp -r docs site
        chmod -R u+w site
        mkdir -p site/themes
        cp -r ${inputs.goyo} site/themes/goyo
        chmod -R u+w site/themes/goyo

        export GI_TYPELIB_PATH="${giTypelibPath}"
        export LD_LIBRARY_PATH="${ldLibraryPath}"
        ${fabricLib.pythonEnv}/bin/python3 site/scripts/gen_pydoc.py --root . --docs-dir site

        zola --root site check --skip-external-links
        zola --root site build --output-dir "$TMPDIR/zola-out"
        runHook postBuild
      '';
      installPhase = ''
        runHook preInstall
        mkdir -p "$out"
        cp -r site/. "$out/"
        runHook postInstall
      '';
    };
    documentationPkg = pkgs.writeShellApplication {
      name = "fabric-documentation";
      runtimeInputs = [
        pkgs.cacert
        pkgs.coreutils
        pkgs.zola
      ];
      text = ''
        export SSL_CERT_FILE="''${SSL_CERT_FILE:-${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt}"
        workdir="$(mktemp -d)"
        trap 'rm -rf "$workdir"' EXIT
        cp -r "${docsSite}/." "$workdir/"
        chmod -R u+w "$workdir"
        exec zola --root "$workdir" serve "$@"
      '';
    };
  in {
    inherit
      fabricLib;
    packages = {
      default = fabricLib.mkFabric {};
      documentation = documentationPkg;
    };
    apps.documentation = {
      type = "app";
      program = pkgs.lib.getExe documentationPkg;
      meta.description = "Serve the Fabric Island documentation website on localhost (100% AI-generated codebase)";
    };
    checks = {
      default = fabricLib.mkFabric {};
      documentation = docsSite;
    };
    devShells.default = pkgs.mkShell {
      packages = [
        fabricLib.pythonEnv
        pkgs.at-spi2-core
        pkgs.cairo
        pkgs.gdk-pixbuf
        pkgs.glib.out
        pkgs.gobject-introspection
        pkgs.gsettings-desktop-schemas
        pkgs.gtk-layer-shell
        pkgs.gtk3
        pkgs.harfbuzz
        pkgs.pango.out
        pkgs.pulseaudio
        pkgs.wl-screenrec
        pkgs.zola
      ];
      shellHook = ''
        export PYTHONPATH="$PWD:$PYTHONPATH"
        export GI_TYPELIB_PATH="${giTypelibPath}"
        export LD_LIBRARY_PATH="${ldLibraryPath}"
      '';
    };
  }) // {
    homeManagerModules.default = import ./nix/hm-module.nix { inherit inputs; };
    nixosModules.default = import ./nix/nixos-module.nix { inherit inputs; };
  };
}
