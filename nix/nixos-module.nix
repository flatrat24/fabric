{ inputs }:
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.services.fabricIsland;
  defaults = import ./defaults.nix;
  fabricLib = import ./fabric.nix {
    inherit
      pkgs
      lib
      inputs
      ;
    pypkgs = pkgs.python312Packages;
  };
  resolvedConfig = fabricLib.mkConfigFromModuleCfg cfg;
  builtPackage =
    if cfg.package != null
    then cfg.package
    else fabricLib.mkFabric {
      config = resolvedConfig;
      inherit (cfg)
        palette
        colors
        ;
    };
  configJson = fabricLib.mkConfigJson resolvedConfig;
  renderedCss = fabricLib.mkRenderedCss {
    inherit (cfg)
      palette
      colors
      opacity
      ;
  };
in {
  options.services.fabricIsland = import ./options.nix {
    inherit
      lib
      defaults
      ;
  };

  config = lib.mkIf cfg.enable {
    services.fabricIsland.finalPackage = builtPackage;

    environment.systemPackages = [
      builtPackage
    ];

    # Automatically expose bash, zsh, fish, and nushell completion files in /run/current-system/sw/share.
    environment.pathsToLink = [
      "/share/bash-completion"
      "/share/zsh"
      "/share/fish"
      "/share/nushell"
    ];

    systemd.user.services.fabric = lib.mkIf cfg.systemdEnable {
      description = "Fabric Dynamic Island & edge widgets";
      after = [ "graphical-session.target" "pipewire-pulse.service" "pulseaudio.service" ];
      partOf = [ "graphical-session.target" ];
      wantedBy = [ "graphical-session.target" ];

      serviceConfig = {
        Environment = [
          "FABRIC_ISLAND_CONFIG=${configJson}"
          "FABRIC_ISLAND_CSS=${renderedCss}"
        ];
        ExecStart = "${lib.getExe builtPackage} run";
        Restart = "on-failure";
        RestartSec = 2;
      };
    };
  };
}
