"""Shared GTK3/Fabric widget utilities, 4-edge Cairo shell, and smooth geometry clipping."""

from __future__ import annotations

import math

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from fabric.widgets.box import Box
from fabric.widgets.image import Image

from .elements.containers import clear_container
from .elements.primitives import (
    CenteredButton,
    CenteredLabel,
    UIText,
    apply_tabular_numerals,
    resolve_app_pixbuf,
    set_accessible_name,
)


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
        self._alt_cap: int | None = None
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

    def set_alt_cap(self, size: int | None) -> None:
        """Set animated orthogonal-axis cap in pixels, or None to use child's natural size."""
        new_cap = max(0, int(size)) if size is not None else None
        if new_cap != self._alt_cap:
            self._alt_cap = new_cap
            self.queue_resize()

    def set_width_cap(self, width: int | None) -> None:
        """Compatibility alias for width-axis size cap."""
        self.set_size_cap(width)

    @property
    def size_cap(self) -> int | None:
        return self._size_cap

    @property
    def alt_cap(self) -> int | None:
        return self._alt_cap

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
        if self._axis == "height" and self._alt_cap is not None:
            cap = max(0, self._alt_cap)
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
        if self._alt_cap is not None:
            cap = max(0, self._alt_cap)
            return (cap, cap)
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
        if self._alt_cap is not None:
            cap = max(0, self._alt_cap)
            return (cap, cap)
        if self._size_cap is None:
            return ch.get_preferred_height_for_width(width)
        _mn, nat = ch.get_preferred_width()
        return ch.get_preferred_height_for_width(max(nat, width))

    def do_size_allocate(self, alloc: Gdk.Rectangle) -> None:
        self.set_allocation(alloc)
        ch = self.get_child()
        if ch is not None and ch.get_visible():
            ca = Gdk.Rectangle()
            if self._size_cap is None and self._alt_cap is None:
                ca.x = alloc.x
                ca.y = alloc.y
                ca.width = alloc.width
                ca.height = alloc.height
            else:
                _mn_w, nat_w = ch.get_preferred_width()
                cap_w_active = (self._axis == "width" and self._size_cap is not None) or (
                    self._axis == "height" and self._alt_cap is not None
                )
                cw = max(alloc.width, nat_w) if cap_w_active else alloc.width
                _mn_h, nat_h = ch.get_preferred_height_for_width(max(1, cw))
                cap_h_active = (self._axis == "height" and self._size_cap is not None) or (
                    self._axis == "width" and self._alt_cap is not None
                )
                ch_h = max(alloc.height, nat_h) if cap_h_active else alloc.height
                ca.x = alloc.x + (self._aligned_offset(alloc.width, cw) if cw != alloc.width else 0)
                ca.y = alloc.y + (self._aligned_offset(alloc.height, ch_h) if ch_h != alloc.height else 0)
                ca.width = cw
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
        floating: bool = False,
        arm_provider=None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._attached_edge = attached_edge if attached_edge in ("top", "bottom", "left", "right") else "top"
        self._flare_radius = max(2.0, float(flare_radius))
        self._bottom_radius = max(2.0, float(bottom_radius))
        self._border_width = max(0.0, float(border_width))
        self._floating = bool(floating)
        self._shell_padding: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._inset_child: Gtk.Widget | None = None
        self._applied_insets: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._arm_provider = arm_provider
        self.set_app_paintable(True)

    def set_floating(self, floating: bool) -> None:
        """Toggle cosmetic floating rounded-box mode vs. edge-attached flare mode."""
        want = bool(floating)
        if want != self._floating:
            self._floating = want
            self._sync_insets()
            self.queue_draw()

    def set_inset_child(self, child: Gtk.Widget) -> None:
        """Register the single inner content box whose margins implement animated padding + border."""
        self._inset_child = child
        self._sync_insets()

    def _sync_insets(self) -> None:
        if self._inset_child is None:
            return
        pt, pr, pb, pl = self._shell_padding
        bw = self._border_width
        if self._floating:
            insets = (
                max(0, int(round(pt + bw))),
                max(0, int(round(pr + bw))),
                max(0, int(round(pb + bw))),
                max(0, int(round(pl + bw))),
            )
        elif self._attached_edge == "left":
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

        if self._floating:
            arm = (
                self._arm_provider()
                if self._arm_provider is not None and self._attached_edge in ("left", "right") and not ctx.has_class("bump")
                else None
            )
            rb = min(
                float(self._bottom_radius),
                max(1.5, (w - bw) * 0.45),
                max(1.5, (h - bw) * 0.45),
            )
            x_left = half
            y_top = half
            x_right = w - half
            y_bot = h - half

            def trace_floating_perimeter() -> None:
                if arm is not None and arm[0] < w - bw - 2.0 and self._attached_edge == "left":
                    x_mid = max(x_left + rb + 2.0, min(x_right - 8.0, float(arm[0])))
                    y_arm_top = max(y_top, float(arm[1]))
                    y_arm_bot = min(y_bot, max(y_arm_top + 8.0, float(arm[2])))
                    if y_arm_top - y_top < 8.0:
                        y_arm_top = y_top
                    if y_bot - y_arm_bot < 8.0:
                        y_arm_bot = y_bot
                    rb_base = min(rb, max(1.5, (x_mid - x_left) * 0.42), max(1.5, (y_bot - y_top) * 0.42))
                    rb_arm = min(rb, max(1.5, (y_arm_bot - y_arm_top) * 0.42), max(1.5, (x_right - x_mid) * 0.42))

                    cr.arc(x_left + rb_base, y_top + rb_base, rb_base, math.pi, 1.5 * math.pi)
                    if y_arm_top > y_top:
                        r_st = min(rb_base, (y_arm_top - y_top) * 0.45, (x_mid - x_left) * 0.45, (x_right - x_mid) * 0.45)
                        cr.line_to(x_mid - r_st, y_top)
                        cr.arc(x_mid - r_st, y_top + r_st, r_st, -0.5 * math.pi, 0.0)
                        cr.line_to(x_mid, y_arm_top - r_st)
                        cr.arc_negative(x_mid + r_st, y_arm_top - r_st, r_st, math.pi, 0.5 * math.pi)

                    cr.line_to(x_right - rb_arm, y_arm_top)
                    cr.arc(x_right - rb_arm, y_arm_top + rb_arm, rb_arm, -0.5 * math.pi, 0.0)
                    cr.line_to(x_right, y_arm_bot - rb_arm)
                    cr.arc(x_right - rb_arm, y_arm_bot - rb_arm, rb_arm, 0.0, 0.5 * math.pi)

                    if y_arm_bot < y_bot:
                        r_sb = min(rb_base, (y_bot - y_arm_bot) * 0.45, (x_mid - x_left) * 0.45, (x_right - x_mid) * 0.45)
                        cr.line_to(x_mid + r_sb, y_arm_bot)
                        cr.arc_negative(x_mid + r_sb, y_arm_bot + r_sb, r_sb, 1.5 * math.pi, math.pi)
                        cr.line_to(x_mid, y_bot - r_sb)
                        cr.arc(x_mid - r_sb, y_bot - r_sb, r_sb, 0.0, 0.5 * math.pi)

                    cr.line_to(x_left + rb_base, y_bot)
                    cr.arc(x_left + rb_base, y_bot - rb_base, rb_base, 0.5 * math.pi, math.pi)
                    cr.close_path()
                elif arm is not None and arm[0] < w - bw - 2.0 and self._attached_edge == "right":
                    x_mid = min(x_right - rb - 2.0, max(x_left + 8.0, w - float(arm[0])))
                    y_arm_top = max(y_top, float(arm[1]))
                    y_arm_bot = min(y_bot, max(y_arm_top + 8.0, float(arm[2])))
                    if y_arm_top - y_top < 8.0:
                        y_arm_top = y_top
                    if y_bot - y_arm_bot < 8.0:
                        y_arm_bot = y_bot
                    rb_base = min(rb, max(1.5, (x_right - x_mid) * 0.42), max(1.5, (y_bot - y_top) * 0.42))
                    rb_arm = min(rb, max(1.5, (y_arm_bot - y_arm_top) * 0.42), max(1.5, (x_mid - x_left) * 0.42))

                    cr.arc(x_right - rb_base, y_top + rb_base, rb_base, 1.5 * math.pi, 2.0 * math.pi)
                    if y_arm_bot < y_bot:
                        r_sb = min(rb_base, (y_bot - y_arm_bot) * 0.45, (x_right - x_mid) * 0.45, (x_mid - x_left) * 0.45)
                        cr.line_to(x_right, y_bot - rb_base)
                        cr.arc(x_right - rb_base, y_bot - rb_base, rb_base, 0.0, 0.5 * math.pi)
                        cr.line_to(x_mid + r_sb, y_bot)
                        cr.arc(x_mid + r_sb, y_bot - r_sb, r_sb, 0.5 * math.pi, math.pi)
                        cr.line_to(x_mid, y_arm_bot + r_sb)
                        cr.arc_negative(x_mid - r_sb, y_arm_bot + r_sb, r_sb, 0.0, 1.5 * math.pi)
                    else:
                        cr.line_to(x_right, y_bot - rb_base)
                        cr.arc(x_right - rb_base, y_bot - rb_base, rb_base, 0.0, 0.5 * math.pi)
                        cr.line_to(x_left + rb_arm, y_bot)

                    cr.line_to(x_left + rb_arm, y_arm_bot)
                    cr.arc(x_left + rb_arm, y_arm_bot - rb_arm, rb_arm, 0.5 * math.pi, math.pi)
                    cr.line_to(x_left, y_arm_top + rb_arm)
                    cr.arc(x_left + rb_arm, y_arm_top + rb_arm, rb_arm, math.pi, 1.5 * math.pi)

                    if y_arm_top > y_top:
                        r_st = min(rb_base, (y_arm_top - y_top) * 0.45, (x_right - x_mid) * 0.45, (x_mid - x_left) * 0.45)
                        cr.line_to(x_mid - r_st, y_arm_top)
                        cr.arc_negative(x_mid - r_st, y_arm_top - r_st, r_st, 0.5 * math.pi, 0.0)
                        cr.line_to(x_mid, y_top + r_st)
                        cr.arc(x_mid + r_st, y_top + r_st, r_st, math.pi, 1.5 * math.pi)

                    cr.line_to(x_right - rb_base, y_top)
                    cr.close_path()
                else:
                    cr.arc(x_left + rb, y_top + rb, rb, math.pi, 1.5 * math.pi)
                    cr.line_to(x_right - rb, y_top)
                    cr.arc(x_right - rb, y_top + rb, rb, 1.5 * math.pi, 2.0 * math.pi)
                    cr.line_to(x_right, y_bot - rb)
                    cr.arc(x_right - rb, y_bot - rb, rb, 0.0, 0.5 * math.pi)
                    cr.line_to(x_left + rb, y_bot)
                    cr.arc(x_left + rb, y_bot - rb, rb, 0.5 * math.pi, math.pi)
                    cr.close_path()

            cr.save()
            trace_floating_perimeter()
            cr.set_source_rgba(bg.red, bg.green, bg.blue, bg.alpha)
            cr.fill()
            cr.restore()

            if border.alpha > 0.0 and bw > 0.0:
                cr.save()
                trace_floating_perimeter()
                cr.set_source_rgba(border.red, border.green, border.blue, border.alpha)
                cr.set_line_width(bw)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
                cr.restore()

            for child in self.get_children():
                self.propagate_draw(child, cr)
            return False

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
) -> UIText:
    """Create a configured `UIText` label with optional wrapping, ellipsizing, and tabular numerals."""
    return UIText(
        text,
        name=name,
        css_class=css_class,
        wrap=wrap,
        max_chars=max_chars,
        ellipsize=ellipsize,
        tabular=tabular,
        xalign=xalign,
        h_expand=h_expand,
    )


def clear_box(box: Gtk.Container) -> None:
    """Remove all children from a GTK container."""
    clear_container(box)


def load_app_icon(app_id: str, size: int = 16) -> Gtk.Widget:
    """Return a cached GTK icon widget for `app_id`, falling back to a generic icon/glyph."""
    pb = resolve_app_pixbuf(app_id, size)
    if pb is not None:
        return Image(pixbuf=pb)
    # nf-fa-window_maximize (\uf2d0) fallback from BlexMono Nerd Font
    lbl = CenteredLabel("\uf2d0", center_vertical=True)
    lbl.get_style_context().add_class("app-icon-fallback")
    lbl.set_size_request(size, size)
    return lbl
