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
      type = lib.types.nullOr lib.types.ints.positive;
      default = tabDefaults.bumpWidth or null;
      description = "Optional idle bump length override in pixels along the screen edge for the ${name} widget; null uses global bumpWidth.";
    };
    bumpDepth = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.positive;
      default = tabDefaults.bumpDepth or null;
      description = "Optional idle bump depth override in pixels extending from the screen edge for the ${name} widget; null uses global bumpDepth.";
    };
    bumpPosition = lib.mkOption {
      type = lib.types.nullOr (lib.types.submodule {
        options = {
          anchor = lib.mkOption {
            type = lib.types.str;
            default = tabDefaults.anchor;
            description = "Anchor point on the screen edge (for example 'top left', 'top', 'bottom right', or 'left').";
          };
          direction = lib.mkOption {
            type = lib.types.enum [ "left" "right" "up" "down" ];
            description = "Direction away from the anchor point ('left' or 'right' for top/bottom edges; 'up' or 'down' for left/right edges).";
          };
          percent = lib.mkOption {
            type = lib.types.numbers.between 0 100;
            description = "Percentage of monitor width (left/right) or height (up/down) from anchor to the center of the widget bump.";
          };
        };
      });
      default = tabDefaults.bumpPosition or null;
      description = "Optional calculated bump position placing the bump center a percentage of screen width/height from an anchor point.";
    };
    hoverPadding = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Optional invisible hover hit-area padding override in pixels around the ${name} bump; null uses global bumpHoverPadding.";
    };
    hoverDelayMs = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Optional hover delay override in milliseconds before opening ${name} preview; null uses global hoverDelayMs.";
    };
    leaveDelayMs = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Optional leave delay override in milliseconds before collapsing ${name} preview; null uses global leaveDelayMs.";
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
    edgeMargin = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Optional screen-edge clearance margin in pixels when ${name} expands toward a display edge; null uses global edgeMargin.";
    };
    floating = lib.mkOption {
      type = lib.types.nullOr lib.types.bool;
      default = null;
      description = "Float preview/expanded ${name} shells near the screen edge while keeping the bump attached; null uses global floating.";
    };
    floatingGap = lib.mkOption {
      type = lib.types.nullOr lib.types.ints.unsigned;
      default = null;
      description = "Optional gap in pixels between the screen edge and floating ${name} states; null uses global floatingGap.";
    };
  } // extraOptions;
  mkColorOverridesOptions = modeSuffix: {
    hover = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional hex accent color override${modeSuffix} for hover borders, expanded state, music popup, and sliders; null uses palette.base04.";
    };
    active = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional hex accent color override${modeSuffix} for focused/online/charging active states; null uses palette.base02.";
    };
    urgent = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional hex accent color override${modeSuffix} for urgent, critical, warning, or disabled states; null uses palette.base01.";
    };
    info = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional hex accent color override${modeSuffix} for notifications, volume bar, and active indicators; null uses palette.base02.";
    };
    brightness = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional hex accent color override${modeSuffix} for brightness OSD bar; null uses palette.base03.";
    };
    bump = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional color override${modeSuffix} for idle bumps (hex string, palette token like 'base04', or CSS color); null uses palette.bg00.";
    };
  };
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
    description = "Optional prebuilt fabricctl package override; defaults to fabricLib.mkFabric from configured options.";
  };

  finalPackage = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    description = "Resolved Fabric package built from the active options.";
  };

  durations = {
    notification = lib.mkOption {
      type = lib.types.number;
      default = defaults.durations.notification;
      description = "Temporary notification popup duration in seconds.";
    };
    music = lib.mkOption {
      type = lib.types.number;
      default = defaults.durations.music;
      description = "Temporary music popup duration in seconds.";
    };
    volume = lib.mkOption {
      type = lib.types.number;
      default = defaults.durations.volume;
      description = "Temporary volume change morph duration in seconds.";
    };
    brightness = lib.mkOption {
      type = lib.types.number;
      default = defaults.durations.brightness;
      description = "Temporary brightness change morph duration in seconds.";
    };
    compactIdle = lib.mkOption {
      type = lib.types.ints.positive;
      default = defaults.durations.compactIdle;
      description = "Idle timeout in milliseconds before keybind/CLI preview shrinks back to the bump.";
    };
  };

  notificationHistoryLimit = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.notificationHistoryLimit;
    description = "Maximum number of notifications retained in session history.";
  };

  maxPopupNotifications = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.maxPopupNotifications;
    description = "Maximum simultaneous notifications displayed in the non-expanded popup stack.";
  };

  notificationMode = lib.mkOption {
    type = lib.types.enum [ "auto" "daemon" "monitor" ];
    default = defaults.notificationMode;
    description = "Notification backend mode: 'auto', 'daemon', or 'monitor'.";
  };

  suppressPopupsWhenExternalDaemon = lib.mkOption {
    type = lib.types.bool;
    default = defaults.suppressPopupsWhenExternalDaemon;
    description = "Suppress temporary notification popups when another daemon owns org.freedesktop.Notifications.";
  };

  reducedMotion = lib.mkOption {
    type = lib.types.nullOr lib.types.bool;
    default = defaults.reducedMotion;
    description = "Override reduced-motion preference (null follows GTK gtk-enable-animations).";
  };

  ellipsizedTextScroll = lib.mkOption {
    type = lib.types.enum [ "always" "hover" "never" ];
    default = defaults.ellipsizedTextScroll;
    description = "Horizontal scrolling behavior for ellipsized text: 'always', 'hover', or 'never'.";
  };

  batteryWarningThreshold = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.batteryWarningThreshold;
    description = "Battery percentage threshold for warning state color.";
  };

  batteryCriticalThreshold = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.batteryCriticalThreshold;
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
    description = "Default length of idle bumps along the screen edge in pixels.";
  };

  bumpDepth = lib.mkOption {
    type = lib.types.ints.positive;
    default = defaults.bumpDepth;
    description = "Default depth of idle bumps extending from the screen edge in pixels.";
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

  edgeMargin = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.edgeMargin;
    description = "Minimum screen-edge clearance margin in pixels enforced when centered-bump widgets expand toward a display edge.";
  };

  floating = lib.mkOption {
    type = lib.types.bool;
    default = defaults.floating;
    description = "Float preview, popup, and expanded shells near the screen edge while keeping idle bumps attached.";
  };

  floatingGap = lib.mkOption {
    type = lib.types.ints.unsigned;
    default = defaults.floatingGap;
    description = "Gap in pixels between the screen edge and floating preview, popup, or expanded shells.";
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

  center = mkTabOptions "center" defaults.center {};
  notifications = mkTabOptions "notifications" defaults.notifications {};
  audioVisual = mkTabOptions "audio-visual" defaults.audioVisual {
    sections = {
      playControls.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.audioVisual.sections.playControls.defaultOpen;
        description = "Whether the play controls section starts expanded.";
      };
      audioOutputs.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.audioVisual.sections.audioOutputs.defaultOpen;
        description = "Whether the audio outputs section starts expanded.";
      };
      visualDisplay.defaultOpen = lib.mkOption {
        type = lib.types.bool;
        default = defaults.audioVisual.sections.visualDisplay.defaultOpen;
        description = "Whether the visual display section starts expanded.";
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

  recording = {
    directory = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = defaults.recording.directory;
      description = "Destination directory for screen recordings; null defaults to XDG_DOWNLOAD_DIR.";
    };
    filenameFormat = lib.mkOption {
      type = lib.types.str;
      default = defaults.recording.filenameFormat;
      description = "Base filename template (supports strftime tokens) for screen recordings.";
    };
    extension = lib.mkOption {
      type = lib.types.str;
      default = defaults.recording.extension;
      description = "Output file extension / container type for screen recordings.";
    };
    countdownSeconds = lib.mkOption {
      type = lib.types.ints.unsigned;
      default = defaults.recording.countdownSeconds;
      description = "Countdown duration in seconds before starting screen recording.";
    };
    openCommand = lib.mkOption {
      type = lib.types.str;
      default = defaults.recording.openCommand;
      description = "Program or command used by the 'Open Recording' button.";
    };
    notifyOnFinish = lib.mkOption {
      type = lib.types.bool;
      default = defaults.recording.notifyOnFinish;
      description = "Send a desktop notification when a screen recording finishes.";
    };
    openDirectoryCommand = lib.mkOption {
      type = lib.types.str;
      default = defaults.recording.openDirectoryCommand;
      description = "Program or command used by the finished-recording notification to open the parent directory.";
    };
  };

  colorScheme = lib.mkOption {
    type = lib.types.enum [ "auto" "light" "dark" ];
    default = defaults.colorScheme;
    description = "Color scheme mode: 'auto' follows desktop light/dark preference (falling back to light), or force 'light' or 'dark'.";
  };

  palette = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    default = defaults.palette;
    description = "Default/fallback Base16/theme hex color palette used to template the GTK stylesheet and calendar token colors.";
  };

  colors = mkColorOverridesOptions "";

  light = {
    palette = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      description = "Hex color palette overrides for light mode; merged over the base palette.";
    };
    colors = mkColorOverridesOptions " in light mode";
  };

  dark = {
    palette = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      description = "Hex color palette overrides for dark mode; merged over the built-in dark palette (or base palette if palette was customized without dark.palette).";
    };
    colors = mkColorOverridesOptions " in dark mode";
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
