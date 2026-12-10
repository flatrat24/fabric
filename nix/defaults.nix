rec {
  durations = {
    notification = 5.0;
    music = 3.0;
    volume = 1.5;
    brightness = 1.5;
    compactIdle = 5000;
  };
  notificationHistoryLimit = 50;
  maxPopupNotifications = 4;
  notificationMode = "auto";
  suppressPopupsWhenExternalDaemon = true;
  reducedMotion = null;
  ellipsizedTextScroll = "hover";
  batteryWarningThreshold = 20;
  batteryCriticalThreshold = 10;

  borderWidth = 3;
  flareRadius = 14;
  bumpWidth = 75;
  bumpDepth = 5;
  bumpHoverPadding = 8;
  hoverDelayMs = 120;
  leaveDelayMs = 200;
  edgeMargin = 12;
  floating = true;
  floatingGap = 4;

  compactPaddingY = 6;
  compactPaddingX = 10;
  expandedHeaderPaddingY = 6;
  expandedPadding = 10;
  expandedBottomPadding = let
    pad = expandedPadding - borderWidth;
  in
    if pad > 0 then pad else 0;
  expandedMenuBottomPadding =
    if expandedHeaderPaddingY < expandedBottomPadding then expandedHeaderPaddingY else expandedBottomPadding;

  buttonPaddingY = 4;
  buttonPaddingX = 8;
  cardPadding = 8;
  cardContainerPadding = 0;

  opacity = 0.94;
  excludeSelfHost = true;

  compactHeight = 28;
  compactContentHeight = let
    contentHeight = compactHeight - (2 * compactPaddingY) - borderWidth;
  in
    if contentHeight > 10 then contentHeight else 10;

  transitionMs = 250;
  shellRadius = 16;
  cardRadius = 10;
  btnRadius = 8;

  center = {
    enabled = true;
    edge = "top";
    anchor = "top";
    marginTop = 0;
    marginRight = 0;
    marginBottom = 0;
    marginLeft = 0;
    maxPreviewWidth = 480;
    maxPreviewHeight = 560;
    maxExpandedWidth = 500;
    maxExpandedHeight = 760;
  };

  notifications = {
    enabled = true;
    edge = "top";
    anchor = "top left";
    marginTop = 0;
    marginRight = 0;
    marginBottom = 0;
    marginLeft = 360;
    maxPreviewWidth = 360;
    maxPreviewHeight = 120;
    maxExpandedWidth = 480;
    maxExpandedHeight = 560;
  };

  audioVisual = {
    enabled = true;
    edge = "top";
    anchor = "top right";
    marginTop = 0;
    marginRight = 360;
    marginBottom = 0;
    marginLeft = 0;
    maxPreviewWidth = 360;
    maxPreviewHeight = 120;
    maxExpandedWidth = 480;
    maxExpandedHeight = 640;
    sections = {
      playControls.defaultOpen = true;
      audioOutputs.defaultOpen = false;
      visualDisplay.defaultOpen = true;
    };
  };

  columns = {
    enabled = true;
    edge = "top";
    anchor = "top left";
    marginTop = 0;
    marginRight = 0;
    marginBottom = 0;
    marginLeft = 48;
    maxPreviewWidth = 360;
    maxPreviewHeight = 180;
    maxExpandedWidth = 400;
    maxExpandedHeight = 520;
  };

  workspaces = {
    enabled = true;
    edge = "left";
    anchor = "top left";
    marginTop = 48;
    marginRight = 0;
    marginBottom = 0;
    marginLeft = 0;
    maxPreviewWidth = 96;
    maxPreviewHeight = 420;
    maxExpandedWidth = 380;
    maxExpandedHeight = 560;
  };

  services = {
    enabled = true;
    edge = "top";
    anchor = "top right";
    marginTop = 0;
    marginRight = 48;
    marginBottom = 0;
    marginLeft = 0;
    maxPreviewWidth = 300;
    maxPreviewHeight = 120;
    maxExpandedWidth = 400;
    maxExpandedHeight = 560;
  };

  calendar = {
    enabled = true;
    edge = "right";
    anchor = "top right";
    marginTop = 48;
    marginRight = 0;
    marginBottom = 0;
    marginLeft = 0;
    maxPreviewWidth = 440;
    maxPreviewHeight = 160;
    maxExpandedWidth = 720;
    maxExpandedHeight = 460;
    directory = "~/.calendar";
    ignoreHiddenDirs = true;
    includeDirs = [ ];
    excludeDirs = [ ];
    categoryColors = { };
    defaultColor = "base04";
    upcomingDays = 30;
    upcomingLimit = 25;
    refreshIntervalSeconds = 60;
  };

  recording = {
    directory = null;
    filenameFormat = "Recording from %Y-%m-%d %H-%M-%S";
    extension = "ogv";
    countdownSeconds = 3;
    openCommand = "xdg-open";
    notifyOnFinish = true;
    openDirectoryCommand = "xdg-open";
  };

  colorScheme = "auto";

  lightPalette = {
    bg00 = "FAF4ED";
    bg01 = "FFFAF3";
    bg02 = "F2E9E1";
    fg00 = "575279";
    fg01 = "797593";
    fg02 = "393552";
    grey00 = "DFDAD9";
    grey01 = "F4EDE8";
    grey02 = "CECACD";
    base00 = "FAF4ED";
    base01 = "B4637A";
    base02 = "286983";
    base03 = "EA9D34";
    base04 = "56949F";
    base05 = "907AA9";
    base06 = "D7827E";
    base07 = "575279";
    base08 = "797593";
    base09 = "D7827E";
    base10 = "286983";
    base11 = "EA9D34";
    base12 = "56949F";
    base13 = "907AA9";
    base14 = "D7827E";
    base15 = "575279";
  };

  darkPalette = {
    bg00 = "232136";
    bg01 = "2A273F";
    bg02 = "393552";
    fg00 = "E0DEF4";
    fg01 = "908CAA";
    fg02 = "FAF4ED";
    grey00 = "44415A";
    grey01 = "2A283E";
    grey02 = "56526E";
    base00 = "232136";
    base01 = "EB6F92";
    base02 = "3E8FB0";
    base03 = "F6C177";
    base04 = "9CCFD8";
    base05 = "C4A7E7";
    base06 = "EA9A97";
    base07 = "E0DEF4";
    base08 = "908CAA";
    base09 = "EA9A97";
    base10 = "3E8FB0";
    base11 = "F6C177";
    base12 = "9CCFD8";
    base13 = "C4A7E7";
    base14 = "EA9A97";
    base15 = "E0DEF4";
  };

  palette = lightPalette;

  colors = {
    active = lightPalette.base02;
    brightness = lightPalette.base03;
    bump = lightPalette.bg00;
    hover = lightPalette.base04;
    info = lightPalette.base02;
    urgent = lightPalette.base01;
  };

  light = rec {
    palette = lightPalette;
    colors = {
      active = palette.base02;
      brightness = palette.base03;
      bump = palette.base11;
      hover = palette.base04;
      info = palette.base02;
      urgent = palette.base01;
    };
  };

  dark = rec {
    palette = darkPalette;
    colors = {
      active = palette.base02;
      brightness = palette.base03;
      bump = palette.base11;
      hover = palette.base04;
      info = palette.base02;
      urgent = palette.base01;
    };
  };
}
