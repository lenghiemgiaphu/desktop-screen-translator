"""A tiny snapshot undo / redo stack (Qt-free). Used by the Glossary / Database manager."""
from __future__ import annotations

from typing import Generic, List, Optional, TypeVar

T = TypeVar("T")
UNDO_LIMIT = 20


class UndoStack(Generic[T]):
    """Stores whole states. ``push(state_before_edit)`` before every edit; ``undo(current)`` returns
    the state to restore (and remembers ``current`` for redo); a new edit clears the redo list."""

    def __init__(self, limit: int = UNDO_LIMIT):
        self.limit = limit
        self._undo: List[T] = []
        self._redo: List[T] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def push(self, before: T) -> None:
        self._undo.append(before)
        del self._undo[:-self.limit]
        self._redo.clear()

    def undo(self, current: T) -> Optional[T]:
        if not self._undo:
            return None
        self._redo.append(current)
        return self._undo.pop()

    def redo(self, current: T) -> Optional[T]:
        if not self._redo:
            return None
        self._undo.append(current)
        return self._redo.pop()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
