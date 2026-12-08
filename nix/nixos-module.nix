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
        light
        dark
        colorScheme
        ;
    };
  configJson = fabricLib.mkConfigJson resolvedConfig;
  themeCss = fabricLib.mkThemeCssSet {
    inherit (cfg)
      palette
      colors
      light
      dark
      colorScheme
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
          "FABRIC_ISLAND_CSS=${themeCss.default}"
          "FABRIC_ISLAND_LIGHT_CSS=${themeCss.light}"
          "FABRIC_ISLAND_DARK_CSS=${themeCss.dark}"
        ];
        ExecStart = "${lib.getExe builtPackage} run";
        Restart = "on-failure";
        RestartSec = 2;
      };
    };
  };
}
