{
  pkgs,
  pypkgs,
  lib,
  inputs,
}: let
  sharedDefaults = import ./defaults.nix;

  hexCharToInt = c: {
    "0" = 0; "1" = 1; "2" = 2; "3" = 3; "4" = 4; "5" = 5; "6" = 6; "7" = 7; "8" = 8; "9" = 9;
    "A" = 10; "B" = 11; "C" = 12; "D" = 13; "E" = 14; "F" = 15;
    "a" = 10; "b" = 11; "c" = 12; "d" = 13; "e" = 14; "f" = 15;
  }.${c};

  hexPairToInt = pair:
    (hexCharToInt (builtins.substring 0 1 pair)) * 16 + (hexCharToInt (builtins.substring 1 1 pair));

  normalizeHex = raw: builtins.replaceStrings [ "#" " " ] [ "" "" ] raw;

  hexToRgbStr = rawHex: let
    h = normalizeHex rawHex;
    r = hexPairToInt (builtins.substring 0 2 h);
    g = hexPairToInt (builtins.substring 2 2 h);
    b = hexPairToInt (builtins.substring 4 2 h);
  in "${toString r}, ${toString g}, ${toString b}";

  fabricPythonPkg = (pkgs.callPackage (inputs.fabric + "/default.nix") {}).overridePythonAttrs (_: {
    pname = "fabric";
  });

  pythonEnv = pkgs.python312.withPackages (ps: [
    fabricPythonPkg
    ps.click
    ps.icalendar
    ps.loguru
    ps.psutil
    ps.pycairo
    ps.pygobject3
    ps.python-dateutil
    ps.recurring-ical-events
  ]);

  mkTabJson = tab: {
    enabled = tab.enabled;
    edge = tab.edge;
    anchor = tab.anchor;
    marginTop = tab.marginTop;
    marginRight = tab.marginRight;
    marginBottom = tab.marginBottom;
    marginLeft = tab.marginLeft;
    bumpWidth = tab.bumpWidth;
    bumpHeight = tab.bumpHeight;
    hoverPadding = tab.hoverPadding;
    hoverDelayMs = tab.hoverDelayMs;
    leaveDelayMs = tab.leaveDelayMs;
    maxPreviewWidth = tab.maxPreviewWidth;
    maxPreviewHeight = tab.maxPreviewHeight;
    maxExpandedWidth = tab.maxExpandedWidth;
    maxExpandedHeight = tab.maxExpandedHeight;
    opacity = tab.opacity or null;
  };

  mkCenterJson = center: (mkTabJson center) // {
    sections = {
      playControls.defaultOpen = center.sections.playControls.defaultOpen;
      notifications.defaultOpen = center.sections.notifications.defaultOpen;
      audioOutputs.defaultOpen = center.sections.audioOutputs.defaultOpen;
    };
  };

  mkCalendarJson = cal: (mkTabJson cal) // {
    directory = cal.directory;
    ignoreHiddenDirs = cal.ignoreHiddenDirs;
    includeDirs = cal.includeDirs;
    excludeDirs = cal.excludeDirs;
    categoryColors = cal.categoryColors;
    defaultColor = cal.defaultColor;
    upcomingDays = cal.upcomingDays;
    upcomingLimit = cal.upcomingLimit;
    refreshIntervalSeconds = cal.refreshIntervalSeconds;
  };

  mkRenderedCss = {
    palette ? sharedDefaults.palette,
    colors ? sharedDefaults.colors,
    opacity ? sharedDefaults.opacity,
  }: let
    mergedPalette = sharedDefaults.palette // palette;
    mergedColors = sharedDefaults.colors // colors;
    hoverHex = normalizeHex mergedColors.hover;
    activeHex = normalizeHex mergedColors.active;
    urgentHex = normalizeHex mergedColors.urgent;
    infoHex = normalizeHex mergedColors.info;
    brightnessHex = normalizeHex mergedColors.brightness;
  in pkgs.replaceVars ../src/style.css.in {
    bg01 = normalizeHex mergedPalette.bg01;
    bg02 = normalizeHex mergedPalette.bg02;
    bg00_rgb = hexToRgbStr mergedPalette.bg00;
    bg02_rgb = hexToRgbStr mergedPalette.bg02;
    fg00 = normalizeHex mergedPalette.fg00;
    fg01 = normalizeHex mergedPalette.fg01;
    fg02 = normalizeHex mergedPalette.fg02;
    grey00 = normalizeHex mergedPalette.grey00;
    grey01 = normalizeHex mergedPalette.grey01;
    grey02 = normalizeHex mergedPalette.grey02;
    base01 = urgentHex;
    base02 = activeHex;
    base03 = brightnessHex;
    base04 = infoHex;
    base04_rgb = hexToRgbStr infoHex;
    base05 = hoverHex;
    base05_rgb = hexToRgbStr hoverHex;
    shell_opacity = toString opacity;
    compact_content_height = toString sharedDefaults.compactContentHeight;
    expanded_header_padding_y = toString sharedDefaults.expandedHeaderPaddingY;
    expanded_padding = toString sharedDefaults.expandedPadding;
    button_padding_y = toString sharedDefaults.buttonPaddingY;
    button_padding_x = toString sharedDefaults.buttonPaddingX;
    card_padding = toString sharedDefaults.cardPadding;
    transition_ms = toString sharedDefaults.transitionMs;
    border_width = toString sharedDefaults.borderWidth;
    card_radius = toString sharedDefaults.cardRadius;
    btn_radius = toString sharedDefaults.btnRadius;
  };

  defaultTabWithGlobals = tab: tab // {
    hoverPadding = tab.hoverPadding or sharedDefaults.bumpHoverPadding;
    hoverDelayMs = tab.hoverDelayMs or sharedDefaults.hoverDelayMs;
    leaveDelayMs = tab.leaveDelayMs or sharedDefaults.leaveDelayMs;
  };

  mkConfigFromModuleCfg = cfg: {
    toggleKeybind = cfg.toggleKeybind;
    expandKeybind = cfg.expandKeybind;
    durations = {
      notification = cfg.durations.notification;
      music = cfg.durations.music;
      volume = cfg.durations.volume;
      brightness = cfg.durations.brightness;
      compactIdle = cfg.durations.compactIdle;
    };
    notificationHistoryLimit = cfg.notificationHistoryLimit;
    maxPopupNotifications = cfg.maxPopupNotifications;
    notificationMode = cfg.notificationMode;
    suppressPopupsWhenExternalDaemon = cfg.suppressPopupsWhenExternalDaemon;
    reducedMotion = cfg.reducedMotion;
    batteryWarningThreshold = cfg.batteryWarningThreshold;
    batteryCriticalThreshold = cfg.batteryCriticalThreshold;
    compactHeight = cfg.compactHeight;
    compactPaddingY = cfg.compactPaddingY;
    compactPaddingX = cfg.compactPaddingX;
    expandedHeaderPaddingY = cfg.expandedHeaderPaddingY;
    expandedPadding = cfg.expandedPadding;
    buttonPaddingY = cfg.buttonPaddingY;
    buttonPaddingX = cfg.buttonPaddingX;
    cardPadding = cfg.cardPadding;
    cardContainerPadding = cfg.cardContainerPadding;
    maxExpandedWidth = cfg.maxExpandedWidth;
    marginTop = cfg.marginTop;
    transitionMs = cfg.transitionMs;
    borderWidth = cfg.borderWidth;
    flareRadius = cfg.flareRadius;
    bumpWidth = cfg.bumpWidth;
    bumpHeight = cfg.bumpHeight;
    bumpHoverPadding = cfg.bumpHoverPadding;
    hoverDelayMs = cfg.hoverDelayMs;
    leaveDelayMs = cfg.leaveDelayMs;
    opacity = cfg.opacity;
    excludeSelfHost = cfg.excludeSelfHost;
    center = mkCenterJson cfg.center;
    columns = mkTabJson cfg.columns;
    workspaces = mkTabJson cfg.workspaces;
    services = mkTabJson cfg.services;
    calendar = mkCalendarJson cfg.calendar;
    palette = cfg.palette;
    remoteHosts = cfg.remoteHosts;
  };

  defaultConfigAttr = {
    toggleKeybind = "Mod+XF86Open";
    expandKeybind = "Mod+Shift+XF86Open";
    durations = {
      notification = 5.0;
      music = 3.0;
      volume = 1.5;
      brightness = 1.5;
      compactIdle = 5.0;
    };
    notificationHistoryLimit = 50;
    maxPopupNotifications = 4;
    notificationMode = "auto";
    suppressPopupsWhenExternalDaemon = true;
    reducedMotion = null;
    batteryWarningThreshold = 20;
    batteryCriticalThreshold = 20;
    compactHeight = sharedDefaults.compactHeight;
    compactPaddingY = sharedDefaults.compactPaddingY;
    compactPaddingX = sharedDefaults.compactPaddingX;
    expandedHeaderPaddingY = sharedDefaults.expandedHeaderPaddingY;
    expandedPadding = sharedDefaults.expandedPadding;
    buttonPaddingY = sharedDefaults.buttonPaddingY;
    buttonPaddingX = sharedDefaults.buttonPaddingX;
    cardPadding = sharedDefaults.cardPadding;
    cardContainerPadding = sharedDefaults.cardContainerPadding;
    maxExpandedWidth = sharedDefaults.maxExpandedWidth;
    marginTop = sharedDefaults.marginTop;
    transitionMs = sharedDefaults.transitionMs;
    borderWidth = sharedDefaults.borderWidth;
    flareRadius = sharedDefaults.flareRadius;
    bumpWidth = sharedDefaults.bumpWidth;
    bumpHeight = sharedDefaults.bumpHeight;
    bumpHoverPadding = sharedDefaults.bumpHoverPadding;
    hoverDelayMs = sharedDefaults.hoverDelayMs;
    leaveDelayMs = sharedDefaults.leaveDelayMs;
    opacity = sharedDefaults.opacity;
    excludeSelfHost = sharedDefaults.excludeSelfHost;
    center = mkCenterJson (defaultTabWithGlobals sharedDefaults.center);
    columns = mkTabJson (defaultTabWithGlobals sharedDefaults.columns);
    workspaces = mkTabJson (defaultTabWithGlobals sharedDefaults.workspaces);
    services = mkTabJson (defaultTabWithGlobals sharedDefaults.services);
    calendar = mkCalendarJson (defaultTabWithGlobals sharedDefaults.calendar);
    palette = sharedDefaults.palette;
    remoteHosts = [ ];
  };

  mkConfigJson = configAttr:
    pkgs.writeText "fabric-island-config.json" (builtins.toJSON configAttr);
in {
  inherit
    sharedDefaults
    fabricPythonPkg
    pythonEnv
    mkRenderedCss
    mkConfigJson
    mkConfigFromModuleCfg
    mkTabJson
    mkCalendarJson
    defaultConfigAttr
    ;

  mkFabric = {
    config ? {},
    palette ? sharedDefaults.palette,
    colors ? sharedDefaults.colors,
    pname ? "my-fabric",
    version ? "1.0.1",
    doCheck ? true,
  }: let
    mergedConfig = lib.recursiveUpdate defaultConfigAttr (config // {
      palette = sharedDefaults.palette // palette // (config.palette or {});
    });
    configJson = mkConfigJson mergedConfig;
    renderedCss = mkRenderedCss {
      inherit palette colors;
      opacity = mergedConfig.opacity or sharedDefaults.opacity;
    };
  in pkgs.stdenv.mkDerivation {
    inherit pname version doCheck;
    src = ../src;

    nativeBuildInputs = [
      pkgs.gobject-introspection
      pkgs.makeWrapper
      pkgs.wrapGAppsHook3
    ];

    buildInputs = [
      pkgs.cairo
      pkgs.cinnamon-desktop
      pkgs.gdk-pixbuf
      pkgs.glib
      pkgs.gtk-layer-shell
      pkgs.gtk3
      pkgs.pango
    ];

    checkPhase = ''
      runHook preCheck
      mkdir -p "$TMPDIR/pyroot"
      ln -s "$PWD" "$TMPDIR/pyroot/src"
      PYTHONPATH="$TMPDIR/pyroot" ${pythonEnv}/bin/python3 -m unittest discover -s tests -v
      runHook postCheck
    '';

    installPhase = ''
      runHook preInstall
      mkdir -p $out/lib/fabric-island $out/bin
      cp -r . $out/lib/fabric-island/src

      makeWrapper ${pythonEnv}/bin/python3 $out/bin/my-fabric \
        --add-flags "-m src.main" \
        --set-default FABRIC_ISLAND_CSS "${renderedCss}" \
        --set-default FABRIC_ISLAND_CONFIG "${configJson}" \
        --prefix PYTHONPATH : "$out/lib/fabric-island" \
        --prefix PATH : ${lib.makeBinPath [ pkgs.coreutils pkgs.iproute2 pkgs.iputils pkgs.pipewire pkgs.wireguard-tools ]} \
        --prefix GI_TYPELIB_PATH : ${lib.makeSearchPath "lib/girepository-1.0" [
          pkgs.cinnamon-desktop
          pkgs.gdk-pixbuf
          pkgs.glib
          pkgs.gobject-introspection
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.pango
        ]} \
        --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [
          pkgs.cairo
          pkgs.cinnamon-desktop
          pkgs.gdk-pixbuf
          pkgs.glib
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.pango
        ]}
      runHook postInstall
    '';

    meta = {
      description = "Modular edge-attached Dynamic Island and desktop widgets built on Fabric";
      homepage = "https://codeberg.org/flatrat24/fabric";
      license = lib.licenses.gpl3Plus;
      mainProgram = "my-fabric";
      platforms = lib.platforms.linux;
    };
  };
}
