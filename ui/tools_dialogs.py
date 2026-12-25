"""Glossary power-tool dialogs: duplicates / conflicts, bulk edit, find & replace, import preview.

They only gather the user's choices; the work is done by the pure functions in :mod:`core.glossary_tools`
and committed by the manager through its undo-aware ``_mutate``.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
                             QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QButtonGroup, QHeaderView)

from core import glossary_tools as gt
from core.context_detector import GENERAL, GLOBAL_CONTEXT, all_domain_choices
from core.i18n import tr
from ui.form_kit import Combo, domain_label, dress


def _buttons(dialog: QDialog, ok_text: str) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setText(ok_text)
    box.button(QDialogButtonBox.Cancel).setText(tr("cancel"))
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class DuplicatesDialog(QDialog):
    """Side-by-side resolution of duplicate groups. ``result_snapshot()`` is the merged snapshot."""

    def __init__(self, snapshot: Dict[str, dict], theme: str, parent=None):
        super().__init__(parent)
        self.snapshot = snapshot
        self.groups = gt.find_duplicates(snapshot)
        self._choices: Dict[int, Dict[str, QButtonGroup]] = {}
        self._merge: Dict[int, QCheckBox] = {}
        self.setWindowTitle(tr("mgr.duplicates"))
        dress(self, theme)
        self.resize(640, 480)
        root = QVBoxLayout(self)
        if not self.groups:
            root.addWidget(QLabel(tr("td.no_duplicates_found")))
            box = QDialogButtonBox(QDialogButtonBox.Close)
            box.rejected.connect(self.reject)
            box.button(QDialogButtonBox.Close).setText(tr("close"))
            box.button(QDialogButtonBox.Close).clicked.connect(self.reject)
            root.addWidget(box)
            return
        self.tree = QListWidget()
        self.tree.setSelectionMode(QAbstractItemView.NoSelection)
        root.addWidget(QLabel(tr("td.groups", n=len(self.groups))), 0)
        from PyQt5.QtWidgets import QScrollArea, QWidget
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        for gi, group in enumerate(self.groups):
            parts = [f"“{group.key}”", ", ".join(domain_label(c) for c in sorted(group.contexts)) or tr("gl.global"),
                     tr("td.entries", n=len(group.entry_ids))]
            if group.has_conflict:
                parts.append(tr("td.conflicting"))
            title = QCheckBox("  ·  ".join(parts))
            title.setChecked(True)
            self._merge[gi] = title
            lay.addWidget(title)
            self._choices[gi] = {}
            for lang, rows in group.conflicts.items():
                grp = QButtonGroup(self)
                row = QHBoxLayout()
                row.addWidget(QLabel(f"    {lang}:"))
                for k, (eid, text) in enumerate(rows):
                    rb = QRadioButton(f"{text}  ({eid})")
                    rb.setProperty("entry_id", eid)
                    rb.setChecked(k == 0)
                    grp.addButton(rb)
                    row.addWidget(rb)
                row.addStretch()
                lay.addLayout(row)
                self._choices[gi][lang] = grp
        lay.addStretch()
        scroll.setWidget(inner)
        root.addWidget(scroll, stretch=1)
        root.addWidget(_buttons(self, tr("td.merge")))

    def result_snapshot(self) -> Dict[str, dict]:
        out = self.snapshot
        for gi, group in enumerate(self.groups):
            if not self._merge.get(gi) or not self._merge[gi].isChecked():
                continue
            choices = {}
            for lang, grp in self._choices[gi].items():
                checked = grp.checkedButton()
                if checked is not None:
                    choices[lang] = checked.property("entry_id")
            keep = group.entry_ids[0]
            out = gt.merge_group(out, keep, group.entry_ids[1:], choices)
        return out


class BulkEditDialog(QDialog):
    def __init__(self, count: int, theme: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("mgr.bulk"))
        dress(self, theme)
        self.setMinimumWidth(400)
        form = QFormLayout(self)
        form.addRow(QLabel(tr("td.selected", n=count)))
        self.set_context = QCheckBox(tr("td.set_context"))
        self.context_combo = Combo()
        self.context_combo.addItem(tr("gl.global"), GLOBAL_CONTEXT)
        for value, label in all_domain_choices():
            if value and value != GENERAL:
                self.context_combo.addItem(domain_label(value, label), value)
        form.addRow(self.set_context, self.context_combo)
        self.add_tags = QLineEdit()
        self.add_tags.setPlaceholderText("tag1, tag2")
        self.remove_tags = QLineEdit()
        self.remove_tags.setPlaceholderText("tag1, tag2")
        form.addRow(tr("td.add_tags"), self.add_tags)
        form.addRow(tr("td.remove_tags"), self.remove_tags)
        self.star = Combo()
        self.star.addItem(tr("td.leave_stars_as_they"), None)
        self.star.addItem(tr("td.star"), True)
        self.star.addItem(tr("td.unstar"), False)
        form.addRow(tr("td.star"), self.star)
        form.addRow(_buttons(self, tr("td.apply")))

    @staticmethod
    def _split(text: str) -> List[str]:
        return [t.strip() for t in text.replace(";", ",").split(",") if t.strip()]

    def options(self) -> dict:
        return {"context": self.context_combo.currentData() if self.set_context.isChecked() else None,
                "add_tags": self._split(self.add_tags.text()), "remove_tags": self._split(self.remove_tags.text()),
                "starred": self.star.currentData()}


class FindReplaceDialog(QDialog):
    """Preview every change, untick the ones you do not want, then apply."""

    def __init__(self, snapshot: Dict[str, dict], theme: str, selected_ids: Optional[Sequence[str]] = None, parent=None):
        super().__init__(parent)
        self.snapshot, self.selected_ids = snapshot, list(selected_ids or [])
        self.changes: List[gt.Change] = []
        self.setWindowTitle(tr("mgr.replace"))
        dress(self, theme)
        self.resize(680, 460)
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.find = QLineEdit()
        self.replace = QLineEdit()
        self.case = QCheckBox(tr("td.match_case"))
        self.word = QCheckBox(tr("td.whole_word"))
        self.regex = QCheckBox(tr("td.regular_expression"))
        self.only_selected = QCheckBox(tr("td.only_selected", n=len(self.selected_ids)))
        self.only_selected.setEnabled(bool(self.selected_ids))
        form.addRow(tr("td.find"), self.find)
        form.addRow(tr("td.replace_with"), self.replace)
        opts = QHBoxLayout()
        for w in (self.case, self.word, self.regex, self.only_selected):
            opts.addWidget(w)
        form.addRow(opts)
        root.addLayout(form)
        self.preview_btn = QPushButton(tr("td.preview"))
        self.preview_btn.setAutoDefault(False)
        self.preview_btn.clicked.connect(lambda: self.preview())
        root.addWidget(self.preview_btn)
        self.status = QLabel("")
        root.addWidget(self.status)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("td.apply"), tr("td.entry"), tr("td.before"), tr("td.after")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, stretch=1)
        root.addWidget(_buttons(self, tr("td.replace_checked")))

    def preview(self) -> None:
        try:
            self.changes = gt.find_replace(self.snapshot, self.find.text(), self.replace.text(),
                                           ids=self.selected_ids if self.only_selected.isChecked() else None,
                                           case_sensitive=self.case.isChecked(), whole_word=self.word.isChecked(),
                                           use_regex=self.regex.isChecked())
        except ValueError as exc:
            self.changes = []
            self.status.setText(str(exc))
            self.table.setRowCount(0)
            return
        self.status.setText(tr("td.changes", n=len(self.changes)))
        self.table.setRowCount(len(self.changes))
        for r, c in enumerate(self.changes):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            check.setCheckState(Qt.Checked)
            self.table.setItem(r, 0, check)
            for col, text in ((1, f"{c.entry_id} [{c.lang}]"), (2, c.old), (3, c.new)):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemIsEnabled)
                self.table.setItem(r, col, item)

    def checked_changes(self) -> List[gt.Change]:
        return [c for r, c in enumerate(self.changes)
                if self.table.item(r, 0) is not None and self.table.item(r, 0).checkState() == Qt.Checked]


class ImportPreviewDialog(QDialog):
    """Per-row report BEFORE committing. Conflicts can be overwritten row by row."""

    STATUSES = ("new", "duplicate", "conflict", "invalid")

    def __init__(self, rows: Sequence[gt.ImportRow], theme: str, parent=None):
        super().__init__(parent)
        self.rows = list(rows)
        self.setWindowTitle(tr("mgr.import"))
        dress(self, theme)
        self.resize(760, 480)
        root = QVBoxLayout(self)
        counts = {k: sum(1 for r in rows if r.status == k) for k in self.STATUSES}
        root.addWidget(QLabel("  ·  ".join(f"{tr(f'td.status_{k}')}: {n}" for k, n in counts.items())))
        self.table = QTableWidget(len(self.rows), 6)
        self.table.setHorizontalHeaderLabels([tr("td.overwrite"), tr("td.status"), tr("gl.source"), tr("gl.translation"), tr("td.existing"),
                                              tr("gl.note")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for r, row in enumerate(self.rows):
            check = QTableWidgetItem()
            if row.status == "conflict":
                check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                check.setCheckState(Qt.Unchecked)
            else:
                check.setFlags(Qt.NoItemFlags)
            self.table.setItem(r, 0, check)
            for col, text in ((1, tr(f"td.status_{row.status}")), (2, f"{row.source} [{row.source_lang}]"),
                              (3, f"{row.target} [{row.target_lang}]"), (4, row.existing_translation), (5, row.reason)):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemIsEnabled)
                self.table.setItem(r, col, item)
        root.addWidget(self.table, stretch=1)
        box = _buttons(self, tr("td.import_new", n=counts["new"]))
        box.button(QDialogButtonBox.Ok).setEnabled(counts["new"] > 0 or counts["conflict"] > 0)
        root.addWidget(box)

    def overwrite_lines(self) -> List[int]:
        return [self.rows[r].line for r in range(len(self.rows))
                if self.table.item(r, 0) is not None and self.table.item(r, 0).checkState() == Qt.Checked]
