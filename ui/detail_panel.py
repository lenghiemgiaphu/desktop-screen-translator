"""Collapsible side panel of the manager: everything about the selected entry."""
from __future__ import annotations

from typing import Callable, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from core.glossary import entry_languages, entry_pinyin, parse_contexts
from core.glossary_view import chip_text
from core.i18n import tr


class DetailPanel(QFrame):
    def __init__(self, speak: Optional[Callable[[str, str], object]] = None, parent=None):
        super().__init__(parent)
        self.setObjectName("DetailPanel")
        self._speak = speak
        self._speak_args = ("", "en")
        self.setMinimumWidth(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(6)
        self.title = QLabel("")
        self.title.setObjectName("DetailTitle")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.title)
        self.langs = QLabel("")
        self.langs.setWordWrap(True)
        self.langs.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.langs)
        row = QHBoxLayout()
        self.pinyin = QLabel("")
        self.pinyin.setObjectName("PinyinText")
        row.addWidget(self.pinyin, stretch=1)
        self.speak_btn = QPushButton(tr("popup.speak"))
        self.speak_btn.setAutoDefault(False)
        self.speak_btn.setAccessibleName(tr("popup.speak"))
        self.speak_btn.clicked.connect(lambda: self._do_speak())
        row.addWidget(self.speak_btn)
        lay.addLayout(row)
        self.contexts = QLabel("")
        self.contexts.setObjectName("DetailMeta")
        self.contexts.setWordWrap(True)
        lay.addWidget(self.contexts)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.example = QLabel("")
        self.example.setObjectName("DetailMeta")
        self.example.setWordWrap(True)
        lay.addWidget(self.example)
        self.meta = QLabel("")
        self.meta.setObjectName("DetailMeta")
        self.meta.setWordWrap(True)
        lay.addWidget(self.meta)
        lay.addStretch()
        self.clear()

    def _do_speak(self) -> None:
        text, lang = self._speak_args
        if self._speak and text:
            self._speak(text, lang)

    def clear(self) -> None:
        for w in (self.title, self.langs, self.pinyin, self.contexts, self.note, self.example, self.meta):
            w.setText("")
        self.speak_btn.setEnabled(False)

    def show_entry(self, entry_id: str, entry: Optional[dict]) -> None:
        if not entry:
            self.clear()
            return
        langs = entry_languages(entry)
        src = entry.get("src_lang") if entry.get("src_lang") in langs else next(iter(langs), "")
        self.title.setText(langs.get(src, entry_id))
        self.langs.setText("\n".join(f"{chip_text(l)}  {t}" for l, t in langs.items() if l != src))
        self.pinyin.setText(entry_pinyin(entry))
        ctx = sorted(parse_contexts(entry.get("context")))
        self.contexts.setText(", ".join(ctx) if ctx else "global")
        self.note.setText(str(entry.get("note") or ""))
        ex = str(entry.get("example") or "")
        self.example.setText(f"“{ex}”" if ex else "")
        bits = [entry_id]
        if entry.get("uses"):
            bits.append(f"uses {entry['uses']}")
        for key, label in (("created", "created"), ("updated", "updated"), ("due", "next review")):
            if entry.get(key):
                bits.append(f"{label} {str(entry[key])[:10]}")
        self.meta.setText(" · ".join(bits))
        self._speak_args = (langs.get(src, ""), src or "en")
        self.speak_btn.setEnabled(bool(self._speak and langs.get(src)))
