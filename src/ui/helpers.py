"""Shared GTK3/Fabric widget utilities, 4-edge Cairo shell, and smooth geometry clipping."""

from __future__ import annotations

import math

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, Gtk, Pango

from fabric.widgets.box import Box
from fabric.widgets.button import Button
from fabric.widgets.image import Image
from fabric.widgets.label import Label


class CenteredLabel(Label):
    """Label that centers its rendered glyph ink bounds inside its allocation."""

    def __init__(self, text: str = "", *, center_vertical: bool = True, **kwargs):
        super().__init__(label=text, **kwargs)
        self._center_vertical = center_vertical

    def do_get_preferred_width(self) -> tuple[int, int]:
        min_w, nat_w = Label.do_get_preferred_width(self)
        layout = self.get_layout()
        if layout is not None:
            ink, _log = layout.get_pixel_extents()
            min_w = max(min_w, ink.width)
            nat_w = max(nat_w, ink.width)
        return min_w, nat_w

    def do_get_preferred_height(self) -> tuple[int, int]:
        min_h, nat_h = Label.do_get_preferred_height(self)
        layout = self.get_layout()
        if layout is not None:
            ink, _log = layout.get_pixel_extents()
            min_h = max(min_h, ink.height)
            nat_h = max(nat_h, ink.height)
        return min_h, nat_h

    def do_draw(self, cr: cairo.Context) -> bool:
        layout = self.get_layout()
        if layout is None:
            return Label.do_draw(self, cr)
        alloc = self.get_allocation()
        ink, log = layout.get_pixel_extents()
        if ink.width <= 0 or ink.height <= 0:
            return Label.do_draw(self, cr)
        x = (alloc.width - ink.width) * 0.5 - ink.x
        y = (
            (alloc.height - ink.height) * 0.5 - ink.y
            if self._center_vertical
            else (alloc.height - log.height) * 0.5 - log.y
        )
        Gtk.render_layout(self.get_style_context(), cr, x, y, layout)
        return False


class CenteredButton(Button):
    """Fabric Button whose label ink bounds are centered inside the button."""

    def __init__(self, label: str = "", *, center_vertical: bool = True, **kwargs):
        self._centered_label = CenteredLabel(label, center_vertical=center_vertical)
        super().__init__(child=self._centered_label, **kwargs)
        self.set_focus_on_click(False)

    def set_label(self, label: str) -> None:
        """Update the centered label without replacing the child widget."""
        self._centered_label.set_label(label)

    def get_label(self) -> str:
        """Return the current button label text."""
        return self._centered_label.get_label()


class ConstrainedBox(Box):
    """Box container clamping preferred width to a configured maximum width."""

    def __init__(self, *, max_width: int = 500, **kwargs):
        super().__init__(**kwargs)
        self._max_width = max(40, int(max_width))

    def set_max_width(self, max_width: int) -> None:
        self._max_width = max(40, int(max_width))
        self.queue_resize()

    def do_get_preferred_width(self) -> tuple[int, int]:
        minimum, natural = Box.do_get_preferred_width(self)
        return min(minimum, self._max_width), min(natural, self._max_width)


class SmoothAxisClip(Gtk.Bin):
    """Bin that smoothly animates cross-axis size while allocating full child size and clipping."""

    def __init__(self, child: Gtk.Widget, *, axis: str = "width", align: str = "center"):
        super().__init__()
        self._axis = axis if axis in ("width", "height") else "width"
        self._align = align if align in ("start", "center", "end") else "center"
        self._size_cap: int | None = None
        self.add(child)

    def set_axis(self, axis: str, *, align: str | None = None) -> None:
        new_axis = axis if axis in ("width", "height") else "width"
        new_align = align if align in ("start", "center", "end") else self._align
        if new_axis != self._axis or new_align != self._align:
            self._axis = new_axis
            self._align = new_align
            self.queue_resize()

    def set_size_cap(self, size: int | None) -> None:
        """Set animated cross-axis cap in pixels, or None to use child's natural size."""
        new_cap = max(0, int(size)) if size is not None else None
        if new_cap != self._size_cap:
            self._size_cap = new_cap
            self.queue_resize()

    def set_width_cap(self, width: int | None) -> None:
        """Compatibility alias for width-axis size cap."""
        self.set_size_cap(width)

    @property
    def size_cap(self) -> int | None:
        return self._size_cap

    def _aligned_offset(self, container: int, child: int) -> int:
        if self._align == "start":
            return 0
        if self._align == "end":
            return container - child
        return (container - child) // 2

    def do_get_preferred_width(self) -> tuple[int, int]:
        ch = self.get_child()
        if ch is None or not ch.get_visible():
            return (0, 0)
        mn, nat = ch.get_preferred_width()
        if self._axis == "width" and self._size_cap is not None:
            cap = max(0, self._size_cap)
            return (cap, cap)
        return (mn, nat)

    def do_get_preferred_height(self) -> tuple[int, int]:
        ch = self.get_child()
        if ch is None or not ch.get_visible():
            return (0, 0)
        if self._axis == "height":
            mn, nat = ch.get_preferred_height()
            if self._size_cap is not None:
                cap = max(0, self._size_cap)
                return (cap, cap)
            return (mn, nat)
        _mn, nat = ch.get_preferred_width()
        return ch.get_preferred_height_for_width(max(nat, self._size_cap or 0))

    def do_get_preferred_height_for_width(self, width: int) -> tuple[int, int]:
        ch = self.get_child()
        if ch is None or not ch.get_visible():
            return (0, 0)
        if self._axis == "height":
            mn, nat = ch.get_preferred_height_for_width(width)
            if self._size_cap is not None:
                cap = max(0, self._size_cap)
                return (cap, cap)
            return (mn, nat)
        if self._size_cap is None:
            return ch.get_preferred_height_for_width(width)
        _mn, nat = ch.get_preferred_width()
        return ch.get_preferred_height_for_width(max(nat, width))

    def do_size_allocate(self, alloc: Gdk.Rectangle) -> None:
        self.set_allocation(alloc)
        ch = self.get_child()
        if ch is not None and ch.get_visible():
            ca = Gdk.Rectangle()
            if self._size_cap is None:
                ca.x = alloc.x
                ca.y = alloc.y
                ca.width = alloc.width
                ca.height = alloc.height
            elif self._axis == "width":
                _mn, nat_w = ch.get_preferred_width()
                cw = max(alloc.width, nat_w)
                ca.x = alloc.x + self._aligned_offset(alloc.width, cw)
                ca.y = alloc.y
                ca.width = cw
                ca.height = alloc.height
            else:
                _mn, nat_h = ch.get_preferred_height_for_width(max(1, alloc.width))
                ch_h = max(alloc.height, nat_h)
                ca.x = alloc.x
                ca.y = alloc.y + self._aligned_offset(alloc.height, ch_h)
                ca.width = alloc.width
                ca.height = ch_h
            ch.size_allocate(ca)

    def do_draw(self, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cr.save()
        cr.rectangle(0, 0, alloc.width, alloc.height)
        cr.clip()
        res = Gtk.Bin.do_draw(self, cr)
        cr.restore()
        return res


class SmoothWidthClip(SmoothAxisClip):
    """Backwards-compatible width-axis SmoothAxisClip."""

    def __init__(self, child: Gtk.Widget, *, align: str = "center"):
        super().__init__(child, axis="width", align=align)


def ease_in_out(progress: float) -> float:
    """Smoothstep easing (kept for compatibility)."""
    p = min(1.0, max(0.0, float(progress)))
    return p * p * (3.0 - 2.0 * p)


def ease_out_cubic(progress: float) -> float:
    """Cubic ease-out curve synchronized with GTK3 Revealer and Stack transitions."""
    p = min(1.0, max(0.0, float(progress)))
    inv = 1.0 - p
    return 1.0 - inv * inv * inv


def lerp(a: float, b: float, progress: float) -> float:
    """Linearly interpolate between two values by an eased progress factor."""
    return float(a) + (float(b) - float(a)) * progress


class IslandShellBox(ConstrainedBox):
    """Edge-attached island shell drawn via Cairo with smooth inverted edge fillets on all 4 edges."""

    def __init__(
        self,
        *,
        attached_edge: str = "top",
        flare_radius: float = 14,
        bottom_radius: float = 16,
        border_width: float = 3.0,
        arm_provider=None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._attached_edge = attached_edge if attached_edge in ("top", "bottom", "left", "right") else "top"
        self._flare_radius = max(2.0, float(flare_radius))
        self._bottom_radius = max(2.0, float(bottom_radius))
        self._border_width = max(0.0, float(border_width))
        self._shell_padding: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._inset_child: Gtk.Widget | None = None
        self._applied_insets: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._arm_provider = arm_provider
        self.set_app_paintable(True)

    def set_inset_child(self, child: Gtk.Widget) -> None:
        """Register the single inner content box whose margins implement animated padding + border."""
        self._inset_child = child
        self._sync_insets()

    def _sync_insets(self) -> None:
        if self._inset_child is None:
            return
        pt, pr, pb, pl = self._shell_padding
        bw = self._border_width
        if self._attached_edge == "left":
            insets = (
                max(0, int(round(pt + bw))),
                max(0, int(round(pr + bw))),
                max(0, int(round(pb + bw))),
                max(0, int(round(pl))),
            )
        elif self._attached_edge == "right":
            insets = (
                max(0, int(round(pt + bw))),
                max(0, int(round(pr))),
                max(0, int(round(pb + bw))),
                max(0, int(round(pl + bw))),
            )
        elif self._attached_edge == "bottom":
            insets = (
                max(0, int(round(pt + bw))),
                max(0, int(round(pr + bw))),
                max(0, int(round(pb))),
                max(0, int(round(pl + bw))),
            )
        else:
            insets = (
                max(0, int(round(pt))),
                max(0, int(round(pr + bw))),
                max(0, int(round(pb + bw))),
                max(0, int(round(pl + bw))),
            )
        if insets != self._applied_insets:
            self._applied_insets = insets
            self._inset_child.set_margin_top(insets[0])
            self._inset_child.set_margin_right(insets[1])
            self._inset_child.set_margin_bottom(insets[2])
            self._inset_child.set_margin_left(insets[3])

    def set_shell_padding(self, top: float, right: float, bottom: float, left: float) -> None:
        """Update animated interior padding (top, right, bottom, left) in pixels."""
        new_pad = (
            max(0.0, float(top)),
            max(0.0, float(right)),
            max(0.0, float(bottom)),
            max(0.0, float(left)),
        )
        if new_pad != self._shell_padding:
            self._shell_padding = new_pad
            self._sync_insets()

    def set_radii(self, *, flare: float, bottom: float) -> None:
        """Update concave flare and outer convex corner radii and redraw."""
        new_f = max(2.0, float(flare))
        new_b = max(2.0, float(bottom))
        if new_f != self._flare_radius or new_b != self._bottom_radius:
            self._flare_radius = new_f
            self._bottom_radius = new_b
            self.queue_draw()

    def set_border_width(self, width: float) -> None:
        """Set the (possibly fractional) Cairo border width used for drawing."""
        new_width = max(0.0, float(width))
        if new_width != self._border_width:
            self._border_width = new_width
            self._sync_insets()
            self.queue_draw()

    @staticmethod
    def _resolve_border_rgba(ctx: Gtk.StyleContext, state: Gtk.StateFlags) -> Gdk.RGBA:
        for prop in ("border-bottom-color", "border-right-color", "border-left-color", "border-top-color"):
            try:
                col = ctx.get_property(prop, state)
                if isinstance(col, Gdk.RGBA) and col.alpha > 0.0:
                    return col
            except Exception:
                pass
        return ctx.get_border_color(state)

    def do_draw(self, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 2.0 or h <= 2.0:
            return False

        ctx = self.get_style_context()
        state = ctx.get_state()
        bg = ctx.get_background_color(state)
        border = self._resolve_border_rgba(ctx, state)
        bw = self._border_width
        half = bw * 0.5

        if self._attached_edge == "left":
            arm = self._arm_provider() if self._arm_provider is not None and not ctx.has_class("bump") else None
            base_w = float(arm[0]) if arm is not None else w
            rt = min(float(self._flare_radius), max(2.0, (base_w - bw) * 0.48), max(2.0, h * 0.22))
            rb = min(
                float(self._bottom_radius),
                max(1.5, base_w - rt - bw - 0.5),
                max(1.5, (h - 2.0 * rt - bw) * 0.45),
            )
            y_top = rt + half
            y_bot = h - rt - half
            x_right = w - half

            def trace_perimeter() -> None:
                cr.arc_negative(rt, half, rt, math.pi, 0.5 * math.pi)
                if arm is None or arm[0] >= w - bw - 2.0:
                    cr.line_to(x_right - rb, y_top)
                    cr.arc(x_right - rb, y_top + rb, rb, -0.5 * math.pi, 0.0)
                    cr.line_to(x_right, y_bot - rb)
                    cr.arc(x_right - rb, y_bot - rb, rb, 0.0, 0.5 * math.pi)
                    cr.line_to(rt, y_bot)
                else:
                    x_mid = max(rt + rb + 2.0, min(x_right - 8.0, float(arm[0])))
                    y_arm_top = max(y_top, float(arm[1]))
                    y_arm_bot = min(y_bot, max(y_arm_top + 8.0, float(arm[2])))
                    if y_arm_top - y_top < 8.0:
                        y_arm_top = y_top
                    if y_bot - y_arm_bot < 8.0:
                        y_arm_bot = y_bot

                    rb_arm = min(
                        rb,
                        max(1.5, (y_arm_bot - y_arm_top) * 0.42),
                        max(1.5, (x_right - x_mid) * 0.42),
                    )
                    if y_arm_top > y_top:
                        r_st = min(rb, (y_arm_top - y_top) * 0.45, (x_mid - rt) * 0.45, (x_right - x_mid) * 0.45)
                        cr.line_to(x_mid - r_st, y_top)
                        cr.arc(x_mid - r_st, y_top + r_st, r_st, -0.5 * math.pi, 0.0)
                        cr.line_to(x_mid, y_arm_top - r_st)
                        cr.arc_negative(x_mid + r_st, y_arm_top - r_st, r_st, math.pi, 0.5 * math.pi)

                    cr.line_to(x_right - rb_arm, y_arm_top)
                    cr.arc(x_right - rb_arm, y_arm_top + rb_arm, rb_arm, -0.5 * math.pi, 0.0)
                    cr.line_to(x_right, y_arm_bot - rb_arm)
                    cr.arc(x_right - rb_arm, y_arm_bot - rb_arm, rb_arm, 0.0, 0.5 * math.pi)

                    if y_arm_bot < y_bot:
                        r_sb = min(rb, (y_bot - y_arm_bot) * 0.45, (x_mid - rt) * 0.45, (x_right - x_mid) * 0.45)
                        cr.line_to(x_mid + r_sb, y_arm_bot)
                        cr.arc_negative(x_mid + r_sb, y_arm_bot + r_sb, r_sb, 1.5 * math.pi, math.pi)
                        cr.line_to(x_mid, y_bot - r_sb)
                        cr.arc(x_mid - r_sb, y_bot - r_sb, r_sb, 0.0, 0.5 * math.pi)

                    cr.line_to(rt, y_bot)
                cr.arc_negative(rt, h - half, rt, 1.5 * math.pi, math.pi)

            cr.save()
            cr.move_to(0.0, 0.0)
            cr.line_to(0.0, half)
            trace_perimeter()
            cr.line_to(0.0, h)
            cr.close_path()
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

            if border.alpha > 0.0 and bw > 0.0:
                cr.save()
                trace_perimeter()
                cr.set_source_rgba(border.red, border.green, border.blue, border.alpha)
                cr.set_line_width(bw)
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
                cr.restore()
        elif self._attached_edge == "right":
            arm = self._arm_provider() if self._arm_provider is not None and not ctx.has_class("bump") else None
            base_w = float(arm[0]) if arm is not None else w
            rt = min(float(self._flare_radius), max(2.0, (base_w - bw) * 0.48), max(2.0, h * 0.22))
            rb = min(
                float(self._bottom_radius),
                max(1.5, base_w - rt - bw - 0.5),
                max(1.5, (h - 2.0 * rt - bw) * 0.45),
            )
            y_top = rt + half
            y_bot = h - rt - half
            x_left = half
            x_flare = w - rt

            def trace_right_perimeter() -> None:
                cr.arc(x_flare, half, rt, 0.0, 0.5 * math.pi)
                if arm is None or arm[0] >= w - bw - 2.0:
                    cr.line_to(x_left + rb, y_top)
                    cr.arc_negative(x_left + rb, y_top + rb, rb, 1.5 * math.pi, math.pi)
                    cr.line_to(x_left, y_bot - rb)
                    cr.arc_negative(x_left + rb, y_bot - rb, rb, math.pi, 0.5 * math.pi)
                    cr.line_to(x_flare, y_bot)
                else:
                    x_mid = min(x_flare - rb - 2.0, max(x_left + 8.0, w - float(arm[0])))
                    y_arm_top = max(y_top, float(arm[1]))
                    y_arm_bot = min(y_bot, max(y_arm_top + 8.0, float(arm[2])))
                    if y_arm_top - y_top < 8.0:
                        y_arm_top = y_top
                    if y_bot - y_arm_bot < 8.0:
                        y_arm_bot = y_bot

                    rb_arm = min(
                        rb,
                        max(1.5, (y_arm_bot - y_arm_top) * 0.42),
                        max(1.5, (x_mid - x_left) * 0.42),
                    )
                    if y_arm_top > y_top:
                        r_st = min(rb, (y_arm_top - y_top) * 0.45, (x_flare - x_mid) * 0.45, (x_mid - x_left) * 0.45)
                        cr.line_to(x_mid + r_st, y_top)
                        cr.arc_negative(x_mid + r_st, y_top + r_st, r_st, 1.5 * math.pi, math.pi)
                        cr.line_to(x_mid, y_arm_top - r_st)
                        cr.arc(x_mid - r_st, y_arm_top - r_st, r_st, 0.0, 0.5 * math.pi)

                    cr.line_to(x_left + rb_arm, y_arm_top)
                    cr.arc_negative(x_left + rb_arm, y_arm_top + rb_arm, rb_arm, 1.5 * math.pi, math.pi)
                    cr.line_to(x_left, y_arm_bot - rb_arm)
                    cr.arc_negative(x_left + rb_arm, y_arm_bot - rb_arm, rb_arm, math.pi, 0.5 * math.pi)

                    if y_arm_bot < y_bot:
                        r_sb = min(rb, (y_bot - y_arm_bot) * 0.45, (x_flare - x_mid) * 0.45, (x_mid - x_left) * 0.45)
                        cr.line_to(x_mid - r_sb, y_arm_bot)
                        cr.arc(x_mid - r_sb, y_arm_bot + r_sb, r_sb, 1.5 * math.pi, 2.0 * math.pi)
                        cr.line_to(x_mid, y_bot - r_sb)
                        cr.arc_negative(x_mid + r_sb, y_bot - r_sb, r_sb, math.pi, 0.5 * math.pi)

                    cr.line_to(x_flare, y_bot)
                cr.arc(x_flare, h - half, rt, 1.5 * math.pi, 2.0 * math.pi)

            cr.save()
            cr.move_to(w, 0.0)
            cr.line_to(w, half)
            trace_right_perimeter()
            cr.line_to(w, h)
            cr.close_path()
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

            if border.alpha > 0.0 and bw > 0.0:
                cr.save()
                trace_right_perimeter()
                cr.set_source_rgba(border.red, border.green, border.blue, border.alpha)
                cr.set_line_width(bw)
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
                cr.restore()
        elif self._attached_edge == "bottom":
            rt = min(float(self._flare_radius), max(2.0, (h - bw) * 0.48), max(2.0, w * 0.22))
            rb = min(
                float(self._bottom_radius),
                max(1.5, h - rt - bw - 0.5),
                max(1.5, (w - 2.0 * rt - bw) * 0.45),
            )
            x_left = rt + half
            x_right = w - rt - half
            y_top = half
            y_flare = h - rt

            def trace_bottom_perimeter() -> None:
                cr.arc_negative(half, y_flare, rt, 0.5 * math.pi, 0.0)
                cr.line_to(x_left, y_top + rb)
                cr.arc(x_left + rb, y_top + rb, rb, math.pi, 1.5 * math.pi)
                cr.line_to(x_right - rb, y_top)
                cr.arc(x_right - rb, y_top + rb, rb, 1.5 * math.pi, 2.0 * math.pi)
                cr.line_to(x_right, y_flare)
                cr.arc_negative(w - half, y_flare, rt, math.pi, 0.5 * math.pi)

            cr.save()
            cr.move_to(0.0, h)
            cr.line_to(half, h)
            trace_bottom_perimeter()
            cr.line_to(w, h)
            cr.close_path()
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

            if border.alpha > 0.0 and bw > 0.0:
                cr.save()
                trace_bottom_perimeter()
                cr.set_source_rgba(border.red, border.green, border.blue, border.alpha)
                cr.set_line_width(bw)
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
                cr.restore()
        else:
            rt = min(float(self._flare_radius), max(2.0, (h - bw) * 0.48), max(2.0, w * 0.22))
            rb = min(
                float(self._bottom_radius),
                max(1.5, h - rt - bw - 0.5),
                max(1.5, (w - 2.0 * rt - bw) * 0.45),
            )
            x_left = rt + half
            x_right = w - rt - half
            y_bot = h - half

            def trace_top_perimeter() -> None:
                cr.arc(half, rt, rt, -math.pi * 0.5, 0.0)
                cr.line_to(x_left, y_bot - rb)
                cr.arc_negative(x_left + rb, y_bot - rb, rb, math.pi, math.pi * 0.5)
                cr.line_to(x_right - rb, y_bot)
                cr.arc_negative(x_right - rb, y_bot - rb, rb, math.pi * 0.5, 0.0)
                cr.line_to(x_right, rt)
                cr.arc(w - half, rt, rt, math.pi, 1.5 * math.pi)

            cr.save()
            cr.move_to(0.0, 0.0)
            cr.line_to(half, 0.0)
            trace_top_perimeter()
            cr.line_to(w, 0.0)
            cr.close_path()
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

            if border.alpha > 0.0 and bw > 0.0:
                cr.save()
                trace_top_perimeter()
                cr.set_source_rgba(border.red, border.green, border.blue, border.alpha)
                cr.set_line_width(bw)
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
                cr.restore()

        for child in self.get_children():
            self.propagate_draw(child, cr)
        return False


def apply_tabular_numerals(label: Gtk.Label) -> None:
    """Apply OpenType tabular-nums (`tnum=1`) to prevent layout jitter on numeric updates."""
    try:
        attrs = label.get_attributes() or Pango.AttrList()
        attrs.insert(Pango.attr_font_features_new("tnum=1"))
        label.set_attributes(attrs)
    except Exception:
        pass


def make_label(
    text: str = "",
    *,
    name: str | None = None,
    css_class: str | None = None,
    wrap: bool = False,
    max_chars: int = 44,
    ellipsize: bool = False,
    tabular: bool = False,
    xalign: float = 0.0,
    h_expand: bool = False,
) -> Label:
    """Create a configured Fabric Label with optional wrapping, ellipsizing, and tabular numerals."""
    lbl = Label(label=text, name=name, h_expand=h_expand)
    if css_class:
        lbl.get_style_context().add_class(css_class)
    if wrap:
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl.set_max_width_chars(max_chars)
    elif ellipsize:
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_max_width_chars(max_chars)
    lbl.set_xalign(xalign)
    if tabular:
        apply_tabular_numerals(lbl)
    return lbl


def set_accessible_name(widget: Gtk.Widget, name: str) -> None:
    """Assign an accessible name to icon-only or interactive controls."""
    try:
        atk_obj = widget.get_accessible()
        if atk_obj is not None:
            atk_obj.set_name(name)
    except Exception:
        pass


def clear_box(box: Gtk.Container) -> None:
    """Remove all children from a GTK container."""
    for child in list(box.get_children()):
        box.remove(child)


_APP_ICON_CACHE: dict[tuple[str, int], GdkPixbuf.Pixbuf | None] = {}


def _resolve_app_pixbuf(app_id: str, size: int) -> GdkPixbuf.Pixbuf | None:
    key = ((app_id or "").strip().lower(), int(size))
    if key in _APP_ICON_CACHE:
        return _APP_ICON_CACHE[key]

    theme = Gtk.IconTheme.get_default()
    pb: GdkPixbuf.Pixbuf | None = None
    raw = (app_id or "").strip()

    if theme is not None and raw:
        candidates = [raw, raw.lower()]
        if "." in raw:
            candidates.append(raw.rsplit(".", 1)[-1].lower())
        if raw.endswith(".desktop"):
            candidates.append(raw[:-8].lower())

        for name in candidates:
            if name and theme.has_icon(name):
                try:
                    pb = theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    if pb is not None:
                        break
                except Exception:
                    pass

        if pb is None:
            for desktop_name in (raw if raw.endswith(".desktop") else f"{raw}.desktop", f"{raw.lower()}.desktop"):
                try:
                    app_info = Gio.DesktopAppInfo.new(desktop_name)
                    if app_info is not None and (gicon := app_info.get_icon()) is not None:
                        info = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                        if info is not None:
                            pb = info.load_icon()
                            if pb is not None:
                                break
                except Exception:
                    pass

        if pb is None:
            try:
                matches = Gio.DesktopAppInfo.search(raw)
                for group in matches:
                    if not group:
                        continue
                    app_info = Gio.DesktopAppInfo.new(group[0])
                    if app_info is not None and (gicon := app_info.get_icon()) is not None:
                        info = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                        if info is not None:
                            pb = info.load_icon()
                            if pb is not None:
                                break
                    if pb is not None:
                        break
            except Exception:
                pass

    if pb is None and theme is not None:
        for fallback in ("application-x-executable", "window", "utilities-terminal"):
            if theme.has_icon(fallback):
                try:
                    pb = theme.load_icon(fallback, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    if pb is not None:
                        break
                except Exception:
                    pass

    _APP_ICON_CACHE[key] = pb
    return pb


def load_app_icon(app_id: str, size: int = 16) -> Gtk.Widget:
    """Return a cached GTK icon widget for `app_id`, falling back to a generic icon/glyph."""
    pb = _resolve_app_pixbuf(app_id, size)
    if pb is not None:
        return Image(pixbuf=pb)
    # nf-fa-window_maximize (\uf2d0) fallback from BlexMono Nerd Font
    lbl = CenteredLabel("\uf2d0", center_vertical=True)
    lbl.get_style_context().add_class("app-icon-fallback")
    lbl.set_size_request(size, size)
    return lbl
