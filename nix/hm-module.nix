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

    home.packages = [
      builtPackage
    ];

    systemd.user.services.fabric = lib.mkIf cfg.systemdEnable {
      Unit = {
        Description = "Fabric Dynamic Island & edge widgets";
        After = [ "graphical-session.target" "pipewire-pulse.service" "pulseaudio.service" ];
        PartOf = [ "graphical-session.target" ];
      };

      Service = {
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

      Install = {
        WantedBy = [ "graphical-session.target" ];
      };
    };
  };
}
