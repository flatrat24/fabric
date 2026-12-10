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

  hexLuma = rawHex: let
    h = normalizeHex rawHex;
    r = hexPairToInt (builtins.substring 0 2 h);
    g = hexPairToInt (builtins.substring 2 2 h);
    b = hexPairToInt (builtins.substring 4 2 h);
  in 299 * r + 587 * g + 114 * b;

  toHexByte = n: let
    clamped = if n < 0 then 0 else if n > 255 then 255 else n;
    h = lib.toUpper (lib.toHexString clamped);
  in if builtins.stringLength h == 1 then "0${h}" else h;

  darkenHex = rawHex: pct: let
    h = normalizeHex rawHex;
    r = ((hexPairToInt (builtins.substring 0 2 h)) * pct) / 100;
    g = ((hexPairToInt (builtins.substring 2 2 h)) * pct) / 100;
    b = ((hexPairToInt (builtins.substring 4 2 h)) * pct) / 100;
  in "${toHexByte r}${toHexByte g}${toHexByte b}";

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

  mkTabJsonWithGlobals = globals: tab: {
    enabled = tab.enabled;
    edge = tab.edge;
    anchor = tab.anchor;
    marginTop = tab.marginTop;
    marginRight = tab.marginRight;
    marginBottom = tab.marginBottom;
    marginLeft = tab.marginLeft;
    bumpWidth = if (tab.bumpWidth or null) != null then tab.bumpWidth else globals.bumpWidth;
    bumpDepth = if (tab.bumpDepth or null) != null then tab.bumpDepth else globals.bumpDepth;
    bumpPosition = tab.bumpPosition or null;
    hoverPadding = if (tab.hoverPadding or null) != null then tab.hoverPadding else globals.bumpHoverPadding;
    hoverDelayMs = if (tab.hoverDelayMs or null) != null then tab.hoverDelayMs else globals.hoverDelayMs;
    leaveDelayMs = if (tab.leaveDelayMs or null) != null then tab.leaveDelayMs else globals.leaveDelayMs;
    maxPreviewWidth = tab.maxPreviewWidth;
    maxPreviewHeight = tab.maxPreviewHeight;
    maxExpandedWidth = tab.maxExpandedWidth;
    maxExpandedHeight = tab.maxExpandedHeight;
    opacity = tab.opacity or null;
    edgeMargin = tab.edgeMargin or null;
    floating = tab.floating or null;
    floatingGap = tab.floatingGap or null;
  };

  mkTabJson = mkTabJsonWithGlobals sharedDefaults;

  mkAudioVisualJsonWithGlobals = globals: av: (mkTabJsonWithGlobals globals av) // {
    sections = {
      playControls.defaultOpen = av.sections.playControls.defaultOpen;
      audioOutputs.defaultOpen = av.sections.audioOutputs.defaultOpen;
      visualDisplay.defaultOpen = av.sections.visualDisplay.defaultOpen;
    };
  };

  mkCalendarJsonWithGlobals = globals: cal: (mkTabJsonWithGlobals globals cal) // {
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

  mkCalendarJson = mkCalendarJsonWithGlobals sharedDefaults;

  cleanNullColors = c: lib.filterAttrs (_: v: v != null) (if c == null then {} else c);

  isHex6 = s: builtins.match "[0-9A-Fa-f]{6}" s != null;

  resolveModeTheme = {
    mode,
    basePalette ? sharedDefaults.palette,
    baseColors ? {},
    modeCfg ? {},
  }: let
    modePaletteOverride = modeCfg.palette or {};
    baseWasCustomized = basePalette != sharedDefaults.palette;
    effectivePalette =
      if mode == "dark" then
        if modePaletteOverride == {} && baseWasCustomized
        then sharedDefaults.light.palette // basePalette
        else sharedDefaults.dark.palette // modePaletteOverride
      else sharedDefaults.light.palette // basePalette // modePaletteOverride;
    defaultModeColors =
      if modePaletteOverride == {} && !baseWasCustomized
      then cleanNullColors (sharedDefaults.${mode}.colors or {})
      else {};
    effectiveColors = defaultModeColors // (cleanNullColors baseColors) // (cleanNullColors (modeCfg.colors or {}));
  in {
    palette = effectivePalette;
    colors = effectiveColors;
  };

  mkRenderedCss = {
    palette ? sharedDefaults.palette,
    colors ? {},
    opacity ? sharedDefaults.opacity,
  }: let
    mergedPalette = sharedDefaults.palette // palette;
    resolveColor = key: fallbackToken: let
      raw = colors.${key} or null;
      resolved = if raw != null then (mergedPalette.${raw} or raw) else mergedPalette.${fallbackToken};
    in normalizeHex resolved;
    hoverHex = resolveColor "hover" "base04";
    activeHex = resolveColor "active" "base02";
    urgentHex = resolveColor "urgent" "base01";
    infoHex = resolveColor "info" "base02";
    brightnessHex = resolveColor "brightness" "base03";
    bg00Hex = normalizeHex mergedPalette.bg00;
    bumpHex = let c = resolveColor "bump" "bg00"; in if isHex6 c then c else bg00Hex;
    fg00Hex = normalizeHex mergedPalette.fg00;
    fg02Hex = normalizeHex (mergedPalette.fg02 or mergedPalette.fg00);
    bg00Luma = hexLuma bg00Hex;
    lumaContrast = h: let d = (hexLuma h) - bg00Luma; in if d < 0 then -d else d;
    sliderThumbHex =
      if (lumaContrast fg02Hex) >= (lumaContrast fg00Hex)
      then fg02Hex
      else fg00Hex;
    sliderThumbHoverHex =
      darkenHex sliderThumbHex (if (hexLuma sliderThumbHex) < 128000 then 50 else 65);
  in pkgs.replaceVars ../src/style.css.in {
    bg00 = bg00Hex;
    bg01 = normalizeHex mergedPalette.bg01;
    bg02 = normalizeHex mergedPalette.bg02;
    bg00_rgb = hexToRgbStr mergedPalette.bg00;
    bg02_rgb = hexToRgbStr mergedPalette.bg02;
    fg00 = fg00Hex;
    fg01 = normalizeHex mergedPalette.fg01;
    fg02 = normalizeHex mergedPalette.fg02;
    slider_thumb = sliderThumbHex;
    slider_thumb_hover = sliderThumbHoverHex;
    grey00 = normalizeHex mergedPalette.grey00;
    grey02 = normalizeHex mergedPalette.grey02;
    grey02_rgb = hexToRgbStr mergedPalette.grey02;
    base01 = urgentHex;
    base02 = activeHex;
    base03 = brightnessHex;
    base04 = infoHex;
    base04_rgb = hexToRgbStr infoHex;
    base05 = hoverHex;
    base05_rgb = hexToRgbStr hoverHex;
    bump_rgb = hexToRgbStr bumpHex;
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

  mkThemeCssSet = {
    palette ? sharedDefaults.palette,
    colors ? {},
    light ? {},
    dark ? {},
    colorScheme ? sharedDefaults.colorScheme,
    opacity ? sharedDefaults.opacity,
  }: let
    lightTheme = resolveModeTheme {
      mode = "light";
      basePalette = palette;
      baseColors = colors;
      modeCfg = light;
    };
    darkTheme = resolveModeTheme {
      mode = "dark";
      basePalette = palette;
      baseColors = colors;
      modeCfg = dark;
    };
    lightCss = mkRenderedCss {
      palette = lightTheme.palette;
      colors = lightTheme.colors;
      inherit opacity;
    };
    darkCss = mkRenderedCss {
      palette = darkTheme.palette;
      colors = darkTheme.colors;
      inherit opacity;
    };
  in {
    light = lightCss;
    dark = darkCss;
    default = if colorScheme == "dark" then darkCss else lightCss;
  };

  mkConfigFromModuleCfg = cfg: let
    lightTheme = resolveModeTheme {
      mode = "light";
      basePalette = cfg.palette;
      baseColors = cfg.colors;
      modeCfg = cfg.light;
    };
    darkTheme = resolveModeTheme {
      mode = "dark";
      basePalette = cfg.palette;
      baseColors = cfg.colors;
      modeCfg = cfg.dark;
    };
  in {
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
    ellipsizedTextScroll = cfg.ellipsizedTextScroll;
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
    transitionMs = cfg.transitionMs;
    borderWidth = cfg.borderWidth;
    flareRadius = cfg.flareRadius;
    bumpWidth = cfg.bumpWidth;
    bumpDepth = cfg.bumpDepth;
    bumpHoverPadding = cfg.bumpHoverPadding;
    hoverDelayMs = cfg.hoverDelayMs;
    leaveDelayMs = cfg.leaveDelayMs;
    edgeMargin = cfg.edgeMargin;
    floating = cfg.floating;
    floatingGap = cfg.floatingGap;
    opacity = cfg.opacity;
    excludeSelfHost = cfg.excludeSelfHost;
    center = mkTabJsonWithGlobals cfg cfg.center;
    notifications = mkTabJsonWithGlobals cfg cfg.notifications;
    audioVisual = mkAudioVisualJsonWithGlobals cfg cfg.audioVisual;
    columns = mkTabJsonWithGlobals cfg cfg.columns;
    workspaces = mkTabJsonWithGlobals cfg cfg.workspaces;
    services = mkTabJsonWithGlobals cfg cfg.services;
    calendar = mkCalendarJsonWithGlobals cfg cfg.calendar;
    recording = {
      directory = cfg.recording.directory;
      filenameFormat = cfg.recording.filenameFormat;
      extension = cfg.recording.extension;
      countdownSeconds = cfg.recording.countdownSeconds;
      openCommand = cfg.recording.openCommand;
      notifyOnFinish = cfg.recording.notifyOnFinish;
      openDirectoryCommand = cfg.recording.openDirectoryCommand;
    };
    colorScheme = cfg.colorScheme;
    palette = if cfg.colorScheme == "dark" then darkTheme.palette else lightTheme.palette;
    colors = cleanNullColors cfg.colors;
    light = lightTheme;
    dark = darkTheme;
    remoteHosts = cfg.remoteHosts;
  };

  defaultConfigAttr = {
    durations = sharedDefaults.durations;
    notificationHistoryLimit = sharedDefaults.notificationHistoryLimit;
    maxPopupNotifications = sharedDefaults.maxPopupNotifications;
    notificationMode = sharedDefaults.notificationMode;
    suppressPopupsWhenExternalDaemon = sharedDefaults.suppressPopupsWhenExternalDaemon;
    reducedMotion = sharedDefaults.reducedMotion;
    ellipsizedTextScroll = sharedDefaults.ellipsizedTextScroll;
    batteryWarningThreshold = sharedDefaults.batteryWarningThreshold;
    batteryCriticalThreshold = sharedDefaults.batteryCriticalThreshold;
    compactHeight = sharedDefaults.compactHeight;
    compactPaddingY = sharedDefaults.compactPaddingY;
    compactPaddingX = sharedDefaults.compactPaddingX;
    expandedHeaderPaddingY = sharedDefaults.expandedHeaderPaddingY;
    expandedPadding = sharedDefaults.expandedPadding;
    buttonPaddingY = sharedDefaults.buttonPaddingY;
    buttonPaddingX = sharedDefaults.buttonPaddingX;
    cardPadding = sharedDefaults.cardPadding;
    cardContainerPadding = sharedDefaults.cardContainerPadding;
    transitionMs = sharedDefaults.transitionMs;
    borderWidth = sharedDefaults.borderWidth;
    flareRadius = sharedDefaults.flareRadius;
    bumpWidth = sharedDefaults.bumpWidth;
    bumpDepth = sharedDefaults.bumpDepth;
    bumpHoverPadding = sharedDefaults.bumpHoverPadding;
    hoverDelayMs = sharedDefaults.hoverDelayMs;
    leaveDelayMs = sharedDefaults.leaveDelayMs;
    edgeMargin = sharedDefaults.edgeMargin;
    floating = sharedDefaults.floating;
    floatingGap = sharedDefaults.floatingGap;
    opacity = sharedDefaults.opacity;
    excludeSelfHost = sharedDefaults.excludeSelfHost;
    center = mkTabJsonWithGlobals sharedDefaults sharedDefaults.center;
    notifications = mkTabJsonWithGlobals sharedDefaults sharedDefaults.notifications;
    audioVisual = mkAudioVisualJsonWithGlobals sharedDefaults sharedDefaults.audioVisual;
    columns = mkTabJsonWithGlobals sharedDefaults sharedDefaults.columns;
    workspaces = mkTabJsonWithGlobals sharedDefaults sharedDefaults.workspaces;
    services = mkTabJsonWithGlobals sharedDefaults sharedDefaults.services;
    calendar = mkCalendarJsonWithGlobals sharedDefaults sharedDefaults.calendar;
    recording = sharedDefaults.recording;
    colorScheme = sharedDefaults.colorScheme;
    palette = sharedDefaults.palette;
    colors = {};
    light = {
      palette = sharedDefaults.light.palette;
      colors = cleanNullColors (sharedDefaults.light.colors or {});
    };
    dark = {
      palette = sharedDefaults.dark.palette;
      colors = cleanNullColors (sharedDefaults.dark.colors or {});
    };
    remoteHosts = [ ];
  };

  mkConfigJson = configAttr:
    pkgs.writeText "fabric-island-config.json" (builtins.toJSON configAttr);
in {
  inherit
    sharedDefaults
    fabricPythonPkg
    pythonEnv
    resolveModeTheme
    mkRenderedCss
    mkThemeCssSet
    mkConfigJson
    mkConfigFromModuleCfg
    mkTabJson
    mkCalendarJson
    defaultConfigAttr
    ;

  mkFabric = lib.makeOverridable ({
    config ? {},
    palette ? sharedDefaults.palette,
    colors ? {},
    light ? {},
    dark ? {},
    colorScheme ? (config.colorScheme or sharedDefaults.colorScheme),
    pname ? "fabricctl",
    version ? "1.0.1",
    doCheck ? true,
  }: let
    resolvedGlobals = sharedDefaults // config;
    basePalette = palette // (config.palette or {});
    baseColors = (cleanNullColors colors) // (cleanNullColors (config.colors or {}));
    lightOverride = {
      palette = (config.light.palette or {}) // (light.palette or {});
      colors = (cleanNullColors (config.light.colors or {})) // (cleanNullColors (light.colors or {}));
    };
    darkOverride = {
      palette = (config.dark.palette or {}) // (dark.palette or {});
      colors = (cleanNullColors (config.dark.colors or {})) // (cleanNullColors (dark.colors or {}));
    };
    lightTheme = resolveModeTheme {
      mode = "light";
      inherit basePalette baseColors;
      modeCfg = lightOverride;
    };
    darkTheme = resolveModeTheme {
      mode = "dark";
      inherit basePalette baseColors;
      modeCfg = darkOverride;
    };
    tabBase = {
      center = mkTabJsonWithGlobals resolvedGlobals sharedDefaults.center;
      notifications = mkTabJsonWithGlobals resolvedGlobals sharedDefaults.notifications;
      audioVisual = mkAudioVisualJsonWithGlobals resolvedGlobals sharedDefaults.audioVisual;
      columns = mkTabJsonWithGlobals resolvedGlobals sharedDefaults.columns;
      workspaces = mkTabJsonWithGlobals resolvedGlobals sharedDefaults.workspaces;
      services = mkTabJsonWithGlobals resolvedGlobals sharedDefaults.services;
      calendar = mkCalendarJsonWithGlobals resolvedGlobals sharedDefaults.calendar;
    };
    mergedConfig = lib.recursiveUpdate (defaultConfigAttr // tabBase) (config // {
      inherit colorScheme;
      palette = if colorScheme == "dark" then darkTheme.palette else lightTheme.palette;
      colors = baseColors;
      light = lightTheme;
      dark = darkTheme;
    });
    configJson = mkConfigJson mergedConfig;
    themeCss = mkThemeCssSet {
      palette = basePalette;
      colors = baseColors;
      light = lightOverride;
      dark = darkOverride;
      inherit colorScheme;
      opacity = mergedConfig.opacity or sharedDefaults.opacity;
    };
  in pkgs.stdenv.mkDerivation {
    inherit
      pname
      version
      doCheck
      ;
    src = ../src;

    nativeBuildInputs = [
      pkgs.gobject-introspection
      pkgs.installShellFiles
      pkgs.makeWrapper
      pkgs.wrapGAppsHook3
    ];

    buildInputs = [
      pkgs.cairo
      pkgs.gdk-pixbuf
      pkgs.glib
      pkgs.gsettings-desktop-schemas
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

      makeWrapper ${pythonEnv}/bin/python3 $out/bin/fabricctl \
        --add-flags "-m src.main" \
        --set-default FABRIC_ISLAND_CSS "${themeCss.default}" \
        --set-default FABRIC_ISLAND_LIGHT_CSS "${themeCss.light}" \
        --set-default FABRIC_ISLAND_DARK_CSS "${themeCss.dark}" \
        --set-default FABRIC_ISLAND_CONFIG "${configJson}" \
        --prefix PYTHONPATH : "$out/lib/fabric-island" \
        --prefix XDG_DATA_DIRS : "${pkgs.gsettings-desktop-schemas}/share/gsettings-schemas/${pkgs.gsettings-desktop-schemas.name}" \
        --prefix PATH : ${lib.makeBinPath [ pkgs.coreutils pkgs.iproute2 pkgs.iputils pkgs.pipewire pkgs.pulseaudio pkgs.wireguard-tools pkgs.wl-screenrec pkgs.xdg-utils ]} \
        --prefix GI_TYPELIB_PATH : ${lib.makeSearchPath "lib/girepository-1.0" [
          pkgs.gdk-pixbuf
          pkgs.glib
          pkgs.gobject-introspection
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.pango
        ]} \
        --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [
          pkgs.cairo
          pkgs.gdk-pixbuf
          pkgs.glib
          pkgs.gtk-layer-shell
          pkgs.gtk3
          pkgs.pango
        ]}

      PYTHONPATH="$out/lib/fabric-island" ${pythonEnv}/bin/python3 -m src.completions --out-dir "$TMPDIR/completions"
      installShellCompletion --bash --name fabricctl "$TMPDIR/completions/fabricctl.bash"
      installShellCompletion --zsh --name _fabricctl "$TMPDIR/completions/_fabricctl"
      installShellCompletion --fish --name fabricctl.fish "$TMPDIR/completions/fabricctl.fish"
      installShellCompletion --nushell --name fabricctl.nu "$TMPDIR/completions/fabricctl.nu"
      runHook postInstall
    '';

    meta = {
      description = "Modular edge-attached Dynamic Island and desktop widgets built on Fabric (100% AI-generated codebase)";
      homepage = "https://codeberg.org/flatrat24/fabric";
      license = lib.licenses.gpl3Plus;
      mainProgram = "fabricctl";
      platforms = lib.platforms.linux;
    };
  });
}
