{
  lib,
  defaults ? import ./defaults.nix,
}: let
  mkTabOptions = name: tabDefaults: extraOptions: {
    enabled = lib.mkOption {
      type = lib.types.bool;
      default = tabDefaults.enabled;
      description = "Enable the ${name} widget.";
    };
    edge = lib.mkOption {
      type = lib.types.enum [ "top" "bottom" "left" "right" ];
      default = tabDefaults.edge;
      description = "Screen edge to attach the ${name} widget to.";
    };
    anchor = lib.mkOption {
      type = lib.types.str;
      default = tabDefaults.anchor;
      description = "Layer-shell anchor string for the ${name} widget (e.g. 'top left', 'bottom', 'right top').";
    };
    marginTop = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = tabDefaults.marginTop;
      description = "Top margin in pixels for the ${name} widget.";
    };
    marginRight = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = tabDefaults.marginRight;
      description = "Right margin in pixels for the ${name} widget.";
    };
    marginBottom = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = tabDefaults.marginBottom;
      description = "Bottom margin in pixels for the ${name} widget.";
    };
    marginLeft = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = tabDefaults.marginLeft;
      description = "Left margin in pixels for the ${name} widget.";
    };
    bumpWidth = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.bumpWidth;
      description = "Idle bump width in pixels for the ${name} widget.";
    };
    bumpHeight = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.bumpHeight;
      description = "Idle bump height in pixels for the ${name} widget.";
    };
    hoverPadding = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = defaults.bumpHoverPadding;
      description = "Invisible hover hit-area padding in pixels around the ${name} bump.";
    };
    hoverDelayMs = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = defaults.hoverDelayMs;
      description = "Hover delay in milliseconds before opening ${name} preview.";
    };
    leaveDelayMs = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = defaults.leaveDelayMs;
      description = "Leave delay in milliseconds before collapsing ${name} preview.";
    };
    maxPreviewWidth = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.maxPreviewWidth;
      description = "Maximum preview width in pixels for the ${name} widget.";
    };
    maxPreviewHeight = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.maxPreviewHeight;
      description = "Maximum preview height in pixels for the ${name} widget.";
    };
    maxExpandedWidth = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.maxExpandedWidth;
      description = "Maximum expanded width in pixels for the ${name} widget.";
    };
    maxExpandedHeight = lib.mkOption {
      type = lib.types.ints.positive;
      default = tabDefaults.maxExpandedHeight;
      description = "Maximum expanded height in pixels for the ${name} widget.";
    };
    opacity = lib.mkOption {
      type = lib.types.nullOr lib.types.number;
      default = null;
      description = "Optional background opacity override (0.0 to 1.0) for the ${name} widget shell; null uses global opacity.";
    };
  } // extraOptions;
in {
  enable = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = "Enable the Fabric dynamic island & modular edge widgets.";
  };

  systemdEnable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = "Register the systemd user service for Fabric.";
  };

  package = lib.mkOption {
    type = lib.types.nullOr lib.types.package;
    default = null;
    description = "Optional prebuilt my-fabric package override; defaults to fabricLib.mkFabric from configured options.";
  };

  finalPackage = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    description = "Resolved Fabric package built from the active options.";
  };

  toggleKeybind = lib.mkOption {
    type = lib.types.str;
    default = "Mod+XF86Open";
    description = "Documented compositor keybind toggling bump <-> compact time state.";
  };

  expandKeybind = lib.mkOption {
    type = lib.types.str;
    default = "Mod+Shift+XF86Open";
    description = "Documented compositor keybind toggling expanded menu <-> bump.";
  };

  durations = {
    notification = lib.mkOption {
      type = lib.types.number;
      default = 5.0;
      description = "Temporary notification popup duration in seconds.";
    };
    music = lib.mkOption {
      type = lib.types.number;
      default = 3.0;
      description = "Temporary music popup duration in seconds.";
    };
    volume = lib.mkOption {
      type = lib.types.number;
      default = 1.5;
      description = "Temporary volume change morph duration in seconds.";
    };
    brightness = lib.mkOption {
      type = lib.types.number;
      default = 1.5;
      description = "Temporary brightness change morph duration in seconds.";
    };
    compactIdle = lib.mkOption {
      type = lib.types.number;
      default = 5.0;
      description = "Idle timeout in seconds before compact time state shrinks back to the bump.";
    };
  };

  notificationHistoryLimit = lib.mkOption {
    type = lib.types.ints.positive;
    default = 50;
    description = "Maximum number of notifications retained in session history.";
  };

  maxPopupNotifications = lib.mkOption {
    type = lib.types.ints.positive;
    default = 4;
    description = "Maximum simultaneous notifications displayed in the non-expanded popup stack.";
  };

  notificationMode = lib.mkOption {
    type = lib.types.enum [ "auto" "daemon" "monitor" ];
    default = "auto";
    description = "Notification backend mode: 'auto', 'daemon', or 'monitor'.";
  };

  suppressPopupsWhenExternalDaemon = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = "Suppress temporary notification popups when another daemon owns org.freedesktop.Notifications.";
  };

  reducedMotion = lib.mkOption {
    type = lib.types.nullOr lib.types.bool;
    default = null;
    description = "Override reduced-motion preference (null follows GTK gtk-enable-animations).";
  };

  batteryWarningThreshold = lib.mkOption {
    type = lib.types.ints.positive;
    default = 20;
    description = "Battery percentage threshold for warning state color.";
  };

  batteryCriticalThreshold = lib.mkOption {
    type = lib.types.ints.positive;
    default = 20;
    description = "Battery percentage threshold for critical (red) state color.";
  };

  compactHeight = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.compactHeight;
    description = "Target height of the compact pill in pixels.";
  };

  compactPaddingY = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.compactPaddingY;
    description = "Vertical padding in pixels around the compact pill.";
  };

  compactPaddingX = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.compactPaddingX;
    description = "Visual horizontal padding in pixels inside the compact pill borders.";
  };

  expandedHeaderPaddingY = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.expandedHeaderPaddingY;
    description = "Vertical padding in pixels above the datetime header and divider in expanded menus.";
  };

  expandedPadding = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.expandedPadding;
    description = "Visual padding in pixels inside expanded shell borders.";
  };

  buttonPaddingY = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.buttonPaddingY;
    description = "Vertical padding in pixels inside action buttons.";
  };

  buttonPaddingX = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.buttonPaddingX;
    description = "Horizontal padding in pixels inside action buttons.";
  };

  cardPadding = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.cardPadding;
    description = "Padding in pixels inside cards.";
  };

  cardContainerPadding = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.cardContainerPadding;
    description = "Padding in pixels inside scrollable card list containers.";
  };

  maxExpandedWidth = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.maxExpandedWidth;
    description = "Default maximum width of the center island expanded module in pixels.";
  };

  marginTop = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.marginTop;
    description = "Default top margin in pixels for the center island.";
  };

  transitionMs = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.transitionMs;
    description = "Transition duration in milliseconds when reduced motion is disabled.";
  };

  borderWidth = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.borderWidth;
    description = "Unified border width in pixels for island shells and bordered controls.";
  };

  flareRadius = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.flareRadius;
    description = "Concave edge corner flare radius in pixels for active widget states.";
  };

  bumpWidth = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.bumpWidth;
    description = "Default width of the idle center bump in pixels.";
  };

  bumpHeight = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.bumpHeight;
    description = "Default height of the idle center bump in pixels.";
  };

  bumpHoverPadding = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.bumpHoverPadding;
    description = "Invisible hover hit-area padding in pixels around idle bumps.";
  };

  hoverDelayMs = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.hoverDelayMs;
    description = "Hover delay in milliseconds before revealing bump previews.";
  };

  leaveDelayMs = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.leaveDelayMs;
    description = "Leave hysteresis delay in milliseconds before collapsing previews.";
  };

  opacity = lib.mkOption {
    type = lib.types.number;
    default = defaults.opacity;
    description = "Background opacity (0.0 to 1.0) for widget shells.";
  };

  excludeSelfHost = lib.mkOption {
    type = lib.types.bool;
    default = defaults.excludeSelfHost;
    description = "Automatically filter the local machine hostname out of Services remoteHosts.";
  };

  center = mkTabOptions "center" defaults.center {
    sections = {
      playControls.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.center.sections.playControls.defaultOpen;
        description = "Whether the play controls section starts expanded.";
      };
      notifications.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.center.sections.notifications.defaultOpen;
        description = "Whether the notifications section starts expanded.";
      };
      audioOutputs.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.center.sections.audioOutputs.defaultOpen;
        description = "Whether the audio outputs section starts expanded.";
      };
    };
  };
  columns = mkTabOptions "columns" defaults.columns {};
  workspaces = mkTabOptions "workspaces" defaults.workspaces {};
  services = mkTabOptions "services" defaults.services {};
  calendar = mkTabOptions "calendar" defaults.calendar {
    directory = lib.mkOption {
      type = lib.types.str;
      default = defaults.calendar.directory;
      description = "Root directory containing calendar subdirectories of .ics files.";
    };
    ignoreHiddenDirs = lib.mkOption {
      type = lib.types.bool;
      default = defaults.calendar.ignoreHiddenDirs;
      description = "Ignore dot-prefixed subdirectories (such as .archive) unless listed in includeDirs.";
    };
    includeDirs = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = defaults.calendar.includeDirs;
      description = "Optional allowlist of calendar subdirectory names to scan.";
    };
    excludeDirs = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = defaults.calendar.excludeDirs;
      description = "Optional list of calendar subdirectory names to skip.";
    };
    categoryColors = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = defaults.calendar.categoryColors;
      description = "Map calendar directory or ICS category names to khal color names (e.g. 'dark green'), theme tokens (e.g. 'base02'), or hex colors.";
    };
    defaultColor = lib.mkOption {
      type = lib.types.str;
      default = defaults.calendar.defaultColor;
      description = "Default fallback color for uncategorized calendars.";
    };
    upcomingDays = lib.mkOption {
      type = lib.types.ints.positive;
      default = defaults.calendar.upcomingDays;
      description = "Number of days ahead to scan for the upcoming events list.";
    };
    upcomingLimit = lib.mkOption {
      type = lib.types.ints.positive;
      default = defaults.calendar.upcomingLimit;
      description = "Maximum number of upcoming events rendered in the list.";
    };
    refreshIntervalSeconds = lib.mkOption {
      type = lib.types.ints.positive;
      default = defaults.calendar.refreshIntervalSeconds;
      description = "Background refresh interval in seconds for calendar files.";
    };
  };

  palette = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    default = defaults.palette;
    description = "Base16/theme hex color palette used to template the GTK stylesheet and calendar token colors.";
  };

  colors = {
    hover = lib.mkOption {
      type = lib.types.str;
      default = defaults.colors.hover;
      description = "Hex accent color used for hover borders, expanded state, music popup, and sliders.";
    };
    active = lib.mkOption {
      type = lib.types.str;
      default = defaults.colors.active;
      description = "Hex accent color used for focused/online/charging active states.";
    };
    urgent = lib.mkOption {
      type = lib.types.str;
      default = defaults.colors.urgent;
      description = "Hex accent color used for urgent, critical, warning, or disabled states.";
    };
    info = lib.mkOption {
      type = lib.types.str;
      default = defaults.colors.info;
      description = "Hex accent color used for notifications, volume bar, and active indicators.";
    };
    brightness = lib.mkOption {
      type = lib.types.str;
      default = defaults.colors.brightness;
      description = "Hex accent color used for brightness OSD bar.";
    };
  };

  remoteHosts = lib.mkOption {
    type = lib.types.listOf (lib.types.submodule {
      options = {
        name = lib.mkOption {
          type = lib.types.str;
          description = "Remote machine hostname.";
        };
        address = lib.mkOption {
          type = lib.types.str;
          description = "Remote machine tunnel IP address.";
        };
      };
    });
    default = [ ];
    description = "Remote WireGuard hosts shown in the Services tab.";
  };
}
