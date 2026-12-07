"""Small, optional animations (fade / slide / pop). Every helper is a no-op unless effects are "full", so
"Reduced" and "Off" (and Windows' own "Animation effects" switch) keep the UI instant and the CPU idle."""
from __future__ import annotations

from typing import Iterable

from PyQt5.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QTimer
from PyQt5.QtWidgets import QGraphicsOpacityEffect, QWidget

from ui.styles import MOTION_EASING, MOTION_MS, STAGGER_MAX_CARDS, STAGGER_MS

try:                                    # PyQt5 >= 5.11 ships sip inside the package
    from PyQt5 import sip
except ImportError:                     # pragma: no cover - very old PyQt5
    import sip                          # type: ignore[no-redef]


def alive(widget) -> bool:
    """False once the C++ object behind ``widget`` is gone (a card replaced by a new render, a closed window).

    Delayed callbacks (QTimer.singleShot) must check this: touching a deleted widget raises RuntimeError
    inside the Qt event loop, which pytest-qt turns into a failure of whatever test runs at that moment."""
    return widget is not None and not sip.isdeleted(widget)


def _curve(name: str) -> QEasingCurve:
    return QEasingCurve(getattr(QEasingCurve, MOTION_EASING.get(name, "OutCubic")))


def _keep(widget: QWidget, anim) -> None:
    keep = widget.__dict__.setdefault("_anims", [])
    keep.append(anim)
    anim.finished.connect(lambda: keep.remove(anim) if anim in keep else None)


def fade_in(widget: QWidget, level: str = "full", ms: int = MOTION_MS["base"]) -> None:
    if level != "full" or not alive(widget):
        return
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(_curve("enter"))
    anim.finished.connect(lambda: widget.setGraphicsEffect(None) if alive(widget) else None)   # no permanent effect: it blocks crisp text
    _keep(widget, anim)
    anim.start()


def slide_fade_in(widget: QWidget, level: str = "full", dy: int = 10, ms: int = MOTION_MS["base"]) -> None:
    if level != "full" or not alive(widget):
        return
    fade_in(widget, level, ms)
    end = widget.pos()
    anim = QPropertyAnimation(widget, b"pos", widget)
    anim.setDuration(ms)
    anim.setStartValue(QPoint(end.x(), end.y() + dy))
    anim.setEndValue(end)
    anim.setEasingCurve(_curve("enter"))
    _keep(widget, anim)
    anim.start()


def stagger_in(widgets: Iterable[QWidget], level: str = "full") -> None:
    """Fade + slide up with a 40 ms stagger, at most the first 6 widgets (the rest appear immediately)."""
    if level != "full":
        return
    for i, w in enumerate(list(widgets)[:STAGGER_MAX_CARDS]):
        QTimer.singleShot(i * STAGGER_MS, lambda w=w: slide_fade_in(w, level) if alive(w) else None)


def pop(widget: QWidget, level: str = "full", lift: int = 3) -> None:
    """The Save success pop: a small upward nudge that settles with a slight overshoot (OutBack)."""
    if level != "full" or not alive(widget):
        return
    base = widget.pos()
    anim = QPropertyAnimation(widget, b"pos", widget)
    anim.setDuration(MOTION_MS["slow"])
    anim.setStartValue(QPoint(base.x(), base.y() - lift))
    anim.setEndValue(base)
    anim.setEasingCurve(_curve("success"))
    _keep(widget, anim)
    anim.start()
