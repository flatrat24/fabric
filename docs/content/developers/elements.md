+++
title = "UI Elements"
description = "Complete reference for reusable elements under src/ui/elements/."
weight = 3
+++

All unified UI elements live in [`src.ui.elements`](/developers/api/elements/src-ui-elements/). Import them from `.elements`:

```python
from .elements import UIButton, UICard, UIDropdownList, UIPill, UISlider, UIText
```

## Primitives (`src.ui.elements.primitives`)

Full API: [`src.ui.elements.primitives`](/developers/api/elements/src-ui-elements-primitives/) • [pydoc](/pydoc/src.ui.elements.primitives.html)

| Element | Purpose | Key Options |
| --- | --- | --- |
| `UIText` | Styled label with role, wrap, ellipsize, and marquee scroll | `role`, `tabular`, `ellipsize`, `scroll_mode`, `center_ink` |
| `UIButton` | Button with `action`, `compact`, `icon`, `tile`, `plain` variants | `variant`, `icon`, `on_clicked`, `tooltip`, `focusable` |
| `UIPill` | Rounded badge with status styling | `variant`, `compact`, `style_classes` |
| `ColorDot` | Anti-aliased colored circle | `hex_color`, `diameter` |
| `ColorAccentBar` | Rounded vertical or horizontal color stripe | `hex_color`, `thickness`, `min_length`, `orientation` |
| `UIDivider` | Horizontal or vertical separator line | `orientation`, `no_show_all` |
| `UIMediaImage` | Rounded, clipped image or pixbuf box | `size`, `corner_radius`, `placeholder_icon` |

### Example

```python
pill = UIPill("2", variant="active")
title = UIText("Audio Outputs", role="title", ellipsize=True, max_chars=28)
btn = UIButton(label="Mute", variant="compact", on_clicked=lambda *_: toggle())
```

## Containers (`src.ui.elements.containers`)

Full API: [`src.ui.elements.containers`](/developers/api/elements/src-ui-elements-containers/) • [pydoc](/pydoc/src.ui.elements.containers.html)

- **`UICard`**: Info or media card with optional accent stripe, leading widget, pill, action buttons, and capped scrolling. Call `set_status_class(...)` or `set_variant(...)` to update in place.
- **`UIDropdownList`**: Collapsible section with clickable header row, chevron icon, optional extra header widgets, and animated child body.
- **`UIScrollArea`**: Thin-scrollbar `ScrolledWindow` with dynamic `min_height` and `max_height` bounds (`set_bounds(...)`).
- **`BumpElement`**: Edge bump sized by `(bump_width, bump_depth)` and `edge`.
- **`PreviewContainer`** / **`ExpandedContainer`**: Width-constrained containers for preview and expanded panels.
- **`clear_container(container)`**: Remove all child widgets from a GTK container.

### Example

```python
card = UICard(
    variant="info",
    title="Firefox",
    subtitle="Playing audio",
    accent_color="#408FF4",
    actions=[UIButton(label="Mute", variant="compact", on_clicked=on_mute)],
)
```

## Sliders and Level Bars (`src.ui.elements.slider`)

Full API: [`src.ui.elements.slider`](/developers/api/elements/src-ui-elements-slider/) • [pydoc](/pydoc/src.ui.elements.slider.html)

- **`UISlider`**: Horizontal or vertical slider with drag tracking, clickable icon button, dimming, and per-instance `SliderColors`.
  - Use `set_value(value)` to update programmatically without triggering `on_change` (skips while user drags).
  - Use `set_dimmed(True)` to show muted state.
- **`UILevelBar`**: Non-interactive progress bar used in center OSD popups (`set_level(fraction, dimmed=..., style_classes=...)`).
- **`SliderColors`**: Color overrides (`fill_color`, `trough_color`, `thumb_color`, `dimmed_fill_color`).

### Example

```python
slider = UISlider(
    orientation="h",
    value=50.0,
    min_value=0.0,
    max_value=100.0,
    colors=SliderColors(fill_color="#EFAE23"),
    on_change=lambda v: set_brightness(int(round(v))),
)
```

## Popups (`src.ui.elements.popup`)

Full API: [`src.ui.elements.popup`](/developers/api/elements/src-ui-elements-popup/) • [pydoc](/pydoc/src.ui.elements.popup.html)

- **`UIPopup`**: Clickable transient container with `set_content(widget)`, `set_max_width(width)`, and `set_on_click(callback)`. Inner buttons keep their own clicks; background clicks call `on_click`.
- **`PopupSpec`**: Declarative popup spec dataclass (`popup_id`, `content`, `duration_ms`, `priority`, `on_click`, `enable_1s_tick`).

## Window Bar (`src.ui.elements.window_view`)

Full API: [`src.ui.elements.window_view`](/developers/api/elements/src-ui-elements-window_view/) • [pydoc](/pydoc/src.ui.elements.window_view.html)

- **`UIWindowView`**: Horizontal or vertical column/window icon bar with hover-to-preview `UICard` and optional live `WindowPreviewService` thumbnails. Call `refresh(ColumnsSnapshot)` to diff and update buttons.
- **`window_display_title(win)`**: Return a clean short label for a `WindowInfo`.

## Styling Helpers (`src.ui.elements.style`)

Full API: [`src.ui.elements.style`](/developers/api/elements/src-ui-elements-style/) • [pydoc](/pydoc/src.ui.elements.style.html)

- **`ElementStyle`**: Scoped style dataclass (`bg_color`, `fg_color`, `border_color`, `border_radius`, `padding`, `hover_*`, `extra_css`).
- **`apply_element_style(widget, style)`**: Attach a per-widget `Gtk.CssProvider`.
- **`apply_style_classes(widget, classes)`**, **`build_element_css(...)`**, **`normalize_css_color(...)`**, **`parse_hex_rgb(...)`**.
