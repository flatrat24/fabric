"""Top-most pill view: time + battery when compact, plus merged date when expanded."""

from __future__ import annotations

import time

from fabric.widgets.box import Box
from fabric.widgets.revealer import Revealer

from ..services.battery import BatteryInfo
from .elements import UIText


class CompactPill(Box):
    """Top-most island bar (time + optional battery; reveals date prefix when expanded)."""

    def __init__(self, *, reduced_motion: bool = False, transition_ms: int = 250, orientation: str = "h"):
        ori = "v" if orientation == "v" else "h"
        super().__init__(
            name="compact-pill",
            orientation=ori,
            spacing=0,
            h_align="center",
            v_align="center",
        )
        self._transition_ms = 0 if reduced_motion else transition_ms
        self.date_label = UIText(
            time.strftime("%A, %x"),
            name="compact-date",
            css_class="compact-date",
            ellipsize=True,
            max_chars=24,
            xalign=0.5,
        )
        self.date_sep = UIText("•", name="compact-date-sep", css_class="compact-sep", xalign=0.5)
        self.date_row = Box(
            orientation=ori,
            spacing=0,
            h_align="center",
            v_align="center",
            children=[self.date_label, self.date_sep],
        )
        self.date_revealer = Revealer(
            transition_type="none" if reduced_motion else ("slide-down" if ori == "v" else "slide-right"),
            transition_duration=self._transition_ms,
            child_revealed=False,
            child=self.date_row,
        )
        self.date_revealer.set_no_show_all(True)
        self.date_revealer.connect("notify::child-revealed", self._on_date_settled)

        self.time_label = UIText(
            time.strftime("%X"),
            name="compact-time",
            tabular=True,
            xalign=0.5,
        )
        self.sep_label = UIText("•", name="compact-sep", css_class="compact-sep", xalign=0.5)
        self.sep_label.set_no_show_all(True)
        self.battery_label = UIText(
            "",
            name="compact-battery",
            tabular=True,
            xalign=0.5,
        )
        self.battery_label.set_no_show_all(True)

        self.add(self.date_revealer)
        self.add(self.time_label)
        self.add(self.sep_label)
        self.add(self.battery_label)
        self.date_revealer.hide()
        self.sep_label.hide()
        self.battery_label.hide()

    def _on_date_settled(self, *_args) -> None:
        if not self.date_revealer.get_reveal_child() and not self.date_revealer.get_child_revealed():
            self.date_revealer.hide()

    def set_expanded(self, expanded: bool) -> None:
        """Show merged locale-aware date in the top-most bar only while expanded."""
        if expanded:
            self.date_label.set_label(time.strftime("%A, %x"))
            self.date_row.show_all()
            self.date_revealer.show()
            self.date_revealer.set_reveal_child(True)
        else:
            self.date_revealer.set_reveal_child(False)
            if self._transition_ms <= 0:
                self.date_revealer.hide()

    def update_time(self) -> None:
        """Refresh locale-aware time including seconds (and date if expanded)."""
        self.time_label.set_label(time.strftime("%X"))
        if self.date_revealer.get_reveal_child():
            self.date_label.set_label(time.strftime("%A, %x"))

    def update_battery(self, info: BatteryInfo) -> None:
        """Show battery % (and Nerd Font charging icon if charging), or omit cleanly if absent."""
        if not info.present:
            self.battery_label.set_label("")
            self.sep_label.hide()
            self.battery_label.hide()
            return

        ctx = self.battery_label.get_style_context()
        for cls in ("charging", "warning", "critical", "normal"):
            ctx.remove_class(cls)
        ctx.add_class(info.severity)

        # nf-fa-bolt (\uf0e7) from BlexMono Nerd Font (no emoji glyphs)
        prefix = "\uf0e7 " if info.state == "Charging" else ""
        self.battery_label.set_label(f"{prefix}{info.percentage}%")
        self.sep_label.show()
        self.battery_label.show()
