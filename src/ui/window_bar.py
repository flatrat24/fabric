"""Backwards-compatible WindowColumnsBar wrapper around unified `UIWindowView`."""

from __future__ import annotations

from .elements.window_view import UIWindowView, window_display_title


class WindowColumnsBar(UIWindowView):
    """Shared clickable horizontal/vertical columns + floating window bar with hover preview."""


__all__ = ["WindowColumnsBar", "window_display_title"]
