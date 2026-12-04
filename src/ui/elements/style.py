"""Per-instance styling and color helpers for unified Fabric UI elements."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk


@dataclass(frozen=True)
class ElementStyle:
    """Optional per-instance style overrides applied via a scoped Gtk.CssProvider.

    All fields are optional; unset fields inherit from the shared stylesheet classes.
    """

    bg_color: str | None = None
    fg_color: str | None = None
    border_color: str | None = None
    border_width: int | float | None = None
    border_radius: int | float | None = None
    padding: int | tuple[int, int] | tuple[int, int, int, int] | None = None
    margin: int | tuple[int, int] | tuple[int, int, int, int] | None = None
    min_width: int | None = None
    min_height: int | None = None
    font_size: int | float | None = None
    font_weight: int | str | None = None
    opacity: float | None = None
    hover_bg_color: str | None = None
    hover_fg_color: str | None = None
    hover_border_color: str | None = None
    active_bg_color: str | None = None
    active_border_color: str | None = None
    extra_css: str | None = None


def parse_hex_rgb(hex_color: str, *, fallback: tuple[float, float, float] = (0.25, 0.56, 0.96)) -> tuple[float, float, float]:
    """Parse `#RRGGBB` or `RRGGBB` into normalized `(r, g, b)` floats in `[0.0, 1.0]`."""
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    try:
        return (
            int(cleaned[0:2], 16) / 255.0,
            int(cleaned[2:4], 16) / 255.0,
            int(cleaned[4:6], 16) / 255.0,
        )
    except ValueError:
        return fallback


def normalize_css_color(color: str) -> str:
    """Normalize a hex or CSS color string so bare 6-char hex gains `#`."""
    raw = (color or "").strip()
    if len(raw) == 6 and all(c in "0123456789abcdefABCDEF" for c in raw):
        return f"#{raw}"
    return raw


def _format_box_spacing(val: int | tuple[int, int] | tuple[int, int, int, int]) -> str:
    if isinstance(val, int):
        return f"{val}px"
    if len(val) == 2:
        return f"{val[0]}px {val[1]}px"
    if len(val) == 4:
        return f"{val[0]}px {val[1]}px {val[2]}px {val[3]}px"
    return "0px"


def build_element_css(style: ElementStyle | dict[str, Any] | str, *, selector: str = "*") -> str:
    """Compile an `ElementStyle`, dict, or raw CSS string into a GTK3 CSS snippet."""
    if isinstance(style, str):
        return style
    if isinstance(style, dict):
        style = ElementStyle(**style)

    rules: list[str] = []
    if style.bg_color is not None:
        rules.append(f"background-image: none; background-color: {normalize_css_color(style.bg_color)};")
    if style.fg_color is not None:
        rules.append(f"color: {normalize_css_color(style.fg_color)};")
    if style.border_color is not None:
        rules.append(f"border-color: {normalize_css_color(style.border_color)};")
    if style.border_width is not None:
        bw = float(style.border_width)
        bw_str = str(int(bw)) if bw.is_integer() else f"{bw:.2f}"
        rules.append(f"border-width: {bw_str}px; border-style: solid;")
    if style.border_radius is not None:
        br = float(style.border_radius)
        br_str = str(int(br)) if br.is_integer() else f"{br:.2f}"
        rules.append(f"border-radius: {br_str}px;")
    if style.padding is not None:
        rules.append(f"padding: {_format_box_spacing(style.padding)};")
    if style.margin is not None:
        rules.append(f"margin: {_format_box_spacing(style.margin)};")
    if style.min_width is not None:
        rules.append(f"min-width: {int(style.min_width)}px;")
    if style.min_height is not None:
        rules.append(f"min-height: {int(style.min_height)}px;")
    if style.font_size is not None:
        fs = float(style.font_size)
        fs_str = str(int(fs)) if fs.is_integer() else f"{fs:.1f}"
        rules.append(f"font-size: {fs_str}px;")
    if style.font_weight is not None:
        rules.append(f"font-weight: {style.font_weight};")
    if style.opacity is not None:
        rules.append(f"opacity: {max(0.0, min(1.0, float(style.opacity)))};")

    chunks: list[str] = []
    if rules:
        chunks.append(f"{selector} {{ {' '.join(rules)} }}")
    if style.fg_color is not None:
        chunks.append(f"{selector} label {{ color: {normalize_css_color(style.fg_color)}; }}")

    hover_rules: list[str] = []
    if style.hover_bg_color is not None:
        hover_rules.append(f"background-image: none; background-color: {normalize_css_color(style.hover_bg_color)};")
    if style.hover_fg_color is not None:
        hover_rules.append(f"color: {normalize_css_color(style.hover_fg_color)};")
    if style.hover_border_color is not None:
        hover_rules.append(f"border-color: {normalize_css_color(style.hover_border_color)};")
    if hover_rules:
        chunks.append(f"{selector}:hover {{ {' '.join(hover_rules)} }}")
    if style.hover_fg_color is not None:
        chunks.append(f"{selector}:hover label {{ color: {normalize_css_color(style.hover_fg_color)}; }}")

    active_rules: list[str] = []
    if style.active_bg_color is not None:
        active_rules.append(f"background-image: none; background-color: {normalize_css_color(style.active_bg_color)};")
    if style.active_border_color is not None:
        active_rules.append(f"border-color: {normalize_css_color(style.active_border_color)};")
    if active_rules:
        chunks.append(f"{selector}:active {{ {' '.join(active_rules)} }}")

    if style.extra_css:
        chunks.append(style.extra_css)
    return "\n".join(chunks)


def apply_style_classes(widget: Gtk.Widget, style_classes: Sequence[str] | None) -> None:
    """Attach CSS classes to `widget` if not already present."""
    if not style_classes:
        return
    ctx = widget.get_style_context()
    for cls in style_classes:
        if cls:
            ctx.add_class(cls)


def apply_element_style(
    widget: Gtk.Widget,
    style: ElementStyle | dict[str, Any] | str | None,
    *,
    selector: str = "*",
) -> Gtk.CssProvider | None:
    """Attach or update a per-widget Gtk.CssProvider for instance-level styling."""
    prev: Gtk.CssProvider | None = getattr(widget, "_ui_css_provider", None)
    ctx = widget.get_style_context()
    if prev is not None:
        try:
            ctx.remove_provider(prev)
        except Exception:
            pass
        setattr(widget, "_ui_css_provider", None)

    if style is None:
        return None
    css = build_element_css(style, selector=selector)
    if not css.strip():
        return None
    provider = Gtk.CssProvider()
    provider.load_from_data(css.encode("utf-8"))
    ctx.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
    setattr(widget, "_ui_css_provider", provider)
    return provider
