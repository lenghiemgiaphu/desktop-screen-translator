"""Collapsible side panel of the manager: everything about the selected entry."""
from __future__ import annotations

from typing import Callable, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from config import DEFAULT_THEME
from core.glossary import entry_languages, entry_pinyin, parse_contexts
from core.glossary_view import chip_text
from core.i18n import tr
from ui.controls import icon_button
from ui.form_kit import domain_label
from ui.icons import icon


class DetailPanel(QFrame):
    def __init__(self, speak: Optional[Callable[[str, str], object]] = None, theme: str = DEFAULT_THEME, parent=None):
        super().__init__(parent)
        self.setObjectName("DetailPanel")
        self._speak = speak
        self._speak_args = ("", "en")
        self.setMinimumWidth(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 10, 12)
        lay.setSpacing(8)

        def label(name: str = "") -> QLabel:
            widget = QLabel("")
            widget.setObjectName(name)
            widget.setWordWrap(True)
            return widget
        head = QHBoxLayout()
        self.title = label("DetailTitle")
        self.speak_btn = icon_button("speaker", theme, tr("popup.speak"), "Flat")
        self.speak_btn.clicked.connect(lambda: self._do_speak())
        head.addWidget(self.title, stretch=1)
        head.addWidget(self.speak_btn, alignment=Qt.AlignTop)
        lay.addLayout(head)
        self.pinyin, self.langs, self.contexts = label("PinyinText"), label("RowTitle"), label("DetailMeta")
        self.note, self.example, self.meta = label("RowTitle"), label("DetailMeta"), label("DetailMeta")
        self.parts = (self.title, self.pinyin, self.langs, self.contexts, self.note, self.example, self.meta)
        for widget in (self.title, self.langs, self.note):
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for widget in self.parts[1:]:
            lay.addWidget(widget)
        lay.addStretch()
        self.clear()

    def set_theme(self, theme: str) -> None:
        self.speak_btn.setIcon(icon("speaker", theme))

    def _do_speak(self) -> None:
        text, lang = self._speak_args
        if self._speak and text:
            self._speak(text, lang)

    def _hide_empty(self) -> None:
        for widget in self.parts:
            widget.setVisible(bool(widget.text()))

    def clear(self) -> None:
        for widget in self.parts:
            widget.setText("")
        self.contexts.setText(tr("dp.pick"))
        self.speak_btn.hide()
        self._hide_empty()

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
        self.contexts.setText(", ".join(domain_label(c) for c in ctx) if ctx else tr("gl.global"))
        self.note.setText(str(entry.get("note") or ""))
        ex = str(entry.get("example") or "")
        self.example.setText(f"“{ex}”" if ex else "")
        bits = [entry_id]
        if entry.get("uses"):
            bits.append(tr("dp.uses", n=entry["uses"]))
        for key in ("created", "updated", "due"):
            if entry.get(key):
                bits.append(tr(f"dp.{key}", date=str(entry[key])[:10]))
        self.meta.setText("\n".join(bits))
        self._speak_args = (langs.get(src, ""), src or "en")
        self.speak_btn.setVisible(bool(self._speak and langs.get(src)))
        self._hide_empty()
