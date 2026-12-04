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
          "FABRIC_ISLAND_CSS=${renderedCss}"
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
