"""Shared pin / z-order behaviour for the popup and the Glossary / Database windows.

``PinnableWindow`` is a mixin placed BEFORE the Qt window class (``class X(PinnableWindow, QWidget)``):

* **Unpinned**: the window can be moved and resized; when it stops being the active window to
  another application it goes BEHIND that window (normal Windows behaviour) and is not closed.
  Windows of our own process (Glossary window, file dialog, menu, language popup, snipper) never
  send it behind.
* **Pinned**: the window stays topmost whatever is clicked.
* z-order changes use ``ui.zorder`` (``SetWindowPos``); ``Qt.WindowStaysOnTopHint`` is never
  toggled at runtime (that recreates the native window).
* Geometry (size, and position where it makes sense) is persisted per screen in ``config``.

``EdgeGrips`` adds 6 px resize zones on the four edges and four corners of a frameless window.
"""
from __future__ import annotations

import logging
from typing import Optional

from PyQt5.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QWidget

from config import sanitize_geometry
from core.i18n import tr
from ui import zorder
from ui.effects import alive

log = logging.getLogger(__name__)

GRIP = 6                    # px width of the resize zones
DEACTIVATION_DELAY_MS = 40  # let Windows finish switching the foreground window first
FRONT_WATCH_MS = 300        # polling while a temporarily-topmost popup was never activated
GEOMETRY_SAVE_DELAY_MS = 600

POLICY_BEHIND = "behind"
POLICY_ONTOP = "ontop"


def screen_key(screen) -> str:
    return (screen.name() if screen is not None else "") or "primary"


def pick_screen(rect: QRect):
    screen = QGuiApplication.screenAt(rect.center())
    return screen or QGuiApplication.primaryScreen()


def fits_on_screen(rect: QRect, avail: QRect) -> bool:
    """A restored rectangle must still be reachable: at least 80 x 40 px of it inside the screen."""
    inter = rect.intersected(avail)
    return inter.width() >= 80 and inter.height() >= 40


class PinnableWindow:
    """Mixin. A subclass calls :meth:`init_pinnable` once and gets pin, z-order and geometry."""

    pinned = False
    sized_by_user = False        # a resize zone was dragged; a popup that fitted itself to its rows must not be remembered
    _is_popup = False
    _geometry_key = ""
    _pin_button = None
    _config = None
    _front_watch: Optional[QTimer] = None
    _front_hwnd = 0

    # -------------------------------------------------------------------- setup
    def init_pinnable(self, config, geometry_key: str, pin_button=None, popup: bool = False) -> None:
        """``popup=True``: the frameless result popup (temporary topmost on show, honours the
        ``unpinned_behavior`` setting). ``popup=False``: an ordinary top-level window."""
        self._config = config
        self._geometry_key = geometry_key
        self._pin_button = pin_button
        self._is_popup = popup
        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(GEOMETRY_SAVE_DELAY_MS)
        self._geometry_timer.timeout.connect(self.save_geometry)
        self._front_watch = QTimer(self)
        self._front_watch.setInterval(FRONT_WATCH_MS)
        self._front_watch.timeout.connect(self._poll_front)
        self._update_pin_button()

    def unpinned_policy(self) -> str:
        if self._is_popup and self._config is not None:
            return self._config.get("unpinned_behavior") or POLICY_BEHIND
        return POLICY_BEHIND

    # ---------------------------------------------------------------------- pin
    def set_pinned(self, pinned: bool) -> None:
        """Pin / unpin without recreating the window (no flicker, no lost focus)."""
        self.pinned = bool(pinned)
        self._update_pin_button()
        if not self.isVisible():
            return
        if self.pinned or self.unpinned_policy() == POLICY_ONTOP:
            zorder.set_topmost(self, True)
            self._front_watch.stop()
        elif not self.isActiveWindow():
            self._send_behind()              # unpinned while another window has the focus: go back now
        else:
            zorder.set_topmost(self, False)  # active: clear the flag, deactivation does the rest

    def _update_pin_button(self) -> None:
        button = self._pin_button
        if button is None:
            return
        button.setProperty("active", "true" if self.pinned else "false")
        button.style().unpolish(button)
        button.style().polish(button)
        button.setToolTip(tr("pin.on") if self.pinned else tr("pin.off"))

    # ------------------------------------------------------------------ z-order
    def bring_to_front(self) -> None:
        """Show, raise and activate. An unpinned popup is temporarily topmost, because after a
        global hotkey Windows may refuse foreground rights and a normal window would appear
        BEHIND the browser."""
        self.show()
        if self._is_popup and not self.pinned:
            zorder.set_topmost(self, True)
            self._front_hwnd = zorder.foreground_hwnd()
            if self.unpinned_policy() == POLICY_BEHIND and not self.isActiveWindow():
                self._front_watch.start()
        elif self.pinned:
            zorder.set_topmost(self, True)
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange:
            if self.isActiveWindow():
                self._front_watch.stop()             # it got the focus: deactivation takes over
            elif self.isVisible() and not self.pinned:
                QTimer.singleShot(DEACTIVATION_DELAY_MS, lambda: self._after_deactivation() if alive(self) else None)

    def _after_deactivation(self) -> None:
        if self.isActiveWindow() or self.pinned or not self.isVisible():
            return
        if self.unpinned_policy() == POLICY_ONTOP:
            return
        self._send_behind()

    def _send_behind(self) -> None:
        self._front_watch.stop()
        zorder.send_behind_foreground(self)

    def _poll_front(self) -> None:
        """A popup that never became active (foreground refused) goes back as soon as the user
        clicks some other window, i.e. when the foreground window changes."""
        if self.isActiveWindow() or self.pinned or not self.isVisible():
            self._front_watch.stop()
            return
        current = zorder.foreground_hwnd()
        if current and current != self._front_hwnd:
            self._send_behind()

    def hideEvent(self, event) -> None:
        if self._front_watch is not None:
            self._front_watch.stop()
        super().hideEvent(event)

    # ----------------------------------------------------------------- geometry
    def restore_geometry(self, size_only: bool = False, near: Optional[QPoint] = None) -> bool:
        """Apply the geometry saved for the screen this window will be shown on.

        ``size_only`` keeps the current position (the popup is placed next to the capture).
        Returns True when something was applied.
        """
        if self._config is None or not self._geometry_key:
            return False
        saved = sanitize_geometry(self._config.get(self._geometry_key))
        screen = pick_screen(self.frameGeometry() if near is None else QRect(near, near))
        rect = saved.get(screen_key(screen))
        if not rect:
            return False
        x, y, w, h = rect
        avail = screen.availableGeometry()
        w, h = min(w, avail.width()), min(h, avail.height())
        if size_only:
            self.resize(max(w, self.minimumWidth()), max(h, self.minimumHeight()))
            return True
        target = QRect(x, y, w, h)
        if not fits_on_screen(target, avail):
            target.moveCenter(avail.center())
        self.setGeometry(target)
        return True

    def schedule_geometry_save(self) -> None:
        if self._config is not None and getattr(self, "_geometry_timer", None) is not None and self.isVisible():
            self._geometry_timer.start()

    def save_geometry(self) -> None:
        if self._config is None or not self._geometry_key or not self.isVisible():
            return
        if self._is_popup and not self.sized_by_user:
            return
        if self.isMaximized() or self.isFullScreen() or self.isMinimized():
            return                                   # remember the normal geometry, not the maximised one
        rect = self.geometry()
        key = screen_key(pick_screen(rect))
        stored = sanitize_geometry(self._config.get(self._geometry_key))
        value = [rect.x(), rect.y(), rect.width(), rect.height()]
        if stored.get(key) == value:
            return
        stored[key] = value
        try:
            self._config.update(**{self._geometry_key: stored})
        except Exception:  # noqa: BLE001 - never fail the GUI because the config cannot be written
            log.debug("could not save window geometry", exc_info=True)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self.schedule_geometry_save()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.schedule_geometry_save()


# ---------------------------------------------------------------- frameless resize
L, R, T, B = int(Qt.LeftEdge), int(Qt.RightEdge), int(Qt.TopEdge), int(Qt.BottomEdge)   # plain ints: hashable keys
_EDGE_CURSORS = {
    L: Qt.SizeHorCursor, R: Qt.SizeHorCursor, T: Qt.SizeVerCursor, B: Qt.SizeVerCursor,
    L | T: Qt.SizeFDiagCursor, R | B: Qt.SizeFDiagCursor, R | T: Qt.SizeBDiagCursor, L | B: Qt.SizeBDiagCursor,
}


def grip_rects(width: int, height: int, grip: int = GRIP) -> dict:
    """Geometry ``(x, y, w, h)`` of the eight resize zones (keys: ``L | T`` ... bit masks)."""
    g = grip
    return {
        L | T: (0, 0, g * 2, g * 2),
        R | T: (width - g * 2, 0, g * 2, g * 2),
        L | B: (0, height - g * 2, g * 2, g * 2),
        R | B: (width - g * 2, height - g * 2, g * 2, g * 2),
        T: (g * 2, 0, max(0, width - g * 4), g),
        B: (g * 2, height - g, max(0, width - g * 4), g),
        L: (0, g * 2, g, max(0, height - g * 4)),
        R: (width - g, g * 2, g, max(0, height - g * 4)),
    }


def resized_rect(start: QRect, edges: int, delta: QPoint, min_w: int, min_h: int) -> QRect:
    """The window rectangle after dragging ``edges`` (bit mask) by ``delta``; never below the minimum."""
    left, top, right, bottom = start.left(), start.top(), start.right(), start.bottom()
    if edges & L:
        left = min(left + delta.x(), right - min_w + 1)
    if edges & R:
        right = max(right + delta.x(), left + min_w - 1)
    if edges & T:
        top = min(top + delta.y(), bottom - min_h + 1)
    if edges & B:
        bottom = max(bottom + delta.y(), top + min_h - 1)
    return QRect(QPoint(left, top), QPoint(right, bottom))


class _EdgeGrip(QWidget):
    def __init__(self, window: QWidget, edges: int):
        super().__init__(window)
        self._window, self.edges = window, edges
        self._start_pos: Optional[QPoint] = None
        self._start_rect: Optional[QRect] = None
        self.setCursor(_EDGE_CURSORS[edges])
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("EdgeGrip")

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        self._window.sized_by_user = True
        handle = self._window.windowHandle()
        if handle is not None and hasattr(handle, "startSystemResize") and zorder.IS_WINDOWS:
            if handle.startSystemResize(Qt.Edges(self.edges)):            # native: live, snap-aware
                return
        self._start_pos, self._start_rect = event.globalPos(), self._window.geometry()

    def mouseMoveEvent(self, event) -> None:
        if self._start_pos is not None and self._start_rect is not None:
            win = self._window
            win.setGeometry(resized_rect(self._start_rect, self.edges, event.globalPos() - self._start_pos,
                                         win.minimumWidth(), win.minimumHeight()))

    def mouseReleaseEvent(self, event) -> None:
        self._start_pos = self._start_rect = None


class EdgeGrips:
    """Eight invisible resize zones (4 edges + 4 corners) laid over a frameless window."""

    def __init__(self, window: QWidget):
        self.window = window
        self.grips = [_EdgeGrip(window, edges) for edges in grip_rects(100, 100)]
        self.layout()

    def layout(self) -> None:
        rects = grip_rects(self.window.width(), self.window.height())
        for grip in self.grips:
            x, y, w, h = rects[grip.edges]
            grip.setGeometry(x, y, w, h)
            grip.raise_()
