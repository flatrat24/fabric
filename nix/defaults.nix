rec {
  borderWidth = 3;
  flareRadius = 14;
  bumpWidth = 200;
  bumpHeight = 5;
  bumpHoverPadding = 8;
  hoverDelayMs = 120;
  leaveDelayMs = 200;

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

  maxExpandedWidth = 500;
  marginTop = 0;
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
    bumpWidth = 75;
    bumpHeight = 5;
    maxPreviewWidth = 460;
    maxPreviewHeight = 260;
    maxExpandedWidth = 500;
    maxExpandedHeight = 760;
    sections = {
      playControls.defaultOpen = true;
      notifications.defaultOpen = true;
      audioOutputs.defaultOpen = false;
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
    bumpWidth = 75;
    bumpHeight = 5;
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
    bumpWidth = 5;
    bumpHeight = 75;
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
    bumpWidth = 75;
    bumpHeight = 5;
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
    bumpWidth = 5;
    bumpHeight = 75;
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

  palette = {
    bg00 = "FAF4ED";
    bg01 = "FFFAF3";
    bg02 = "F2E9E1";
    fg00 = "575279";
    fg01 = "9893A5";
    fg02 = "393552";
    grey00 = "DFDAD9";
    grey01 = "F4EDE8";
    grey02 = "CECACD";
    base00 = "FAF4ED";
    base01 = "A01A40";
    base02 = "4C9344";
    base03 = "EFAE23";
    base04 = "408FF4";
    base05 = "6352BF";
    base06 = "0599BB";
    base07 = "575279";
    base08 = "F2E9E1";
    base09 = "D83F5D";
    base10 = "89BA40";
    base11 = "F9CD3D";
    base12 = "7DD1F7";
    base13 = "BB8ECF";
    base14 = "37A9C2";
    base15 = "9893A5";
  };

  colors = {
    active = palette.base02;
    brightness = palette.base03;
    hover = palette.base04;
    info = palette.base02;
    urgent = palette.base01;
  };
}
