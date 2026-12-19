"""Settings > Context: website rules (with a Test box), sensitive applications and per-application profiles.

Everything is validated by the pure functions in :mod:`core.web_context` / :mod:`core.sensitive` when the dialog
is accepted (``values()``), so a bad row is dropped rather than stored.
"""
from __future__ import annotations

import json
from typing import Dict, List

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from core import context_detector, jsonsafe
from core import sensitive as sens
from core import web_context as wc
from core.i18n import tr
from core.languages import LANG_MAP

KIND_KEYS = {"host": "ctx.kind_host", "title_contains": "ctx.kind_title_contains", "title_starts": "ctx.kind_title_starts"}


def _button(text: str, slot) -> QPushButton:
    btn = QPushButton(text)
    btn.setAutoDefault(False)
    btn.clicked.connect(lambda _c=False: slot())
    return btn


class ContextPage(QWidget):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # ------------------------------------------------------------------ website rules
        title = QLabel(tr("ctx.web_rules"))
        title.setObjectName("Section")
        root.addWidget(title)
        hint = QLabel(tr("ctx.web_rules_hint"))
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.rules = QTableWidget(0, 4)
        self.rules.setHorizontalHeaderLabels([tr("ctx.col_kind"), tr("ctx.col_pattern"), tr("ctx.col_domain"),
                                              tr("ctx.col_label")])
        self.rules.horizontalHeader().setStretchLastSection(True)
        self.rules.setSelectionBehavior(QTableWidget.SelectRows)
        self.rules.setMinimumHeight(130)
        self.rules.setAccessibleName(tr("ctx.web_rules"))
        root.addWidget(self.rules)
        for rule in wc.sanitize_web_rules(config.get("web_rules")):
            self._add_rule_row(rule)
        bar = QHBoxLayout()
        for text, slot in ((tr("ctx.add"), lambda: self._add_rule_row({"kind": "host", "pattern": "", "domain": "ide"})),
                           (tr("ctx.delete"), lambda: self._delete_rows(self.rules)),
                           (tr("ctx.up"), lambda: self._move(-1)), (tr("ctx.down"), lambda: self._move(1)),
                           (tr("ctx.import"), self._import_rules), (tr("ctx.export"), self._export_rules)):
            bar.addWidget(_button(text, slot))
        bar.addStretch()
        root.addLayout(bar)
        test = QHBoxLayout()
        self.test_edit = QLineEdit()
        self.test_edit.setPlaceholderText(tr("ctx.test_placeholder"))
        self.test_edit.setAccessibleName(tr("ctx.test"))
        self.test_edit.textChanged.connect(lambda _t: self._run_test())
        self.test_result = QLabel("")
        self.test_result.setObjectName("Status")
        self.test_result.setWordWrap(True)
        test.addWidget(QLabel(tr("ctx.test")))
        test.addWidget(self.test_edit, stretch=1)
        root.addLayout(test)
        root.addWidget(self.test_result)

        self.uia_cb = QCheckBox(tr("ctx.uia"))
        self.uia_cb.setChecked(bool(config.get("web_context_uia")))
        self.uia_cb.setToolTip(tr("ctx.uia_hint"))
        self.share_cb = QCheckBox(tr("ctx.share_site"))
        self.share_cb.setChecked(bool(config.get("share_site_with_ai")))
        root.addWidget(self.uia_cb)
        uia_hint = QLabel(tr("ctx.uia_hint"))
        uia_hint.setWordWrap(True)
        root.addWidget(uia_hint)
        root.addWidget(self.share_cb)

        # ------------------------------------------------------------ sensitive applications
        title = QLabel(tr("ctx.sensitive"))
        title.setObjectName("Section")
        root.addWidget(title)
        self.guard_cb = QCheckBox(tr("ctx.sensitive_guard"))
        self.guard_cb.setChecked(bool(config.get("sensitive_guard")))
        root.addWidget(self.guard_cb)
        lists = QHBoxLayout()
        self.procs_edit = QPlainTextEdit("\n".join(config.get("sensitive_processes")))
        self.procs_edit.setAccessibleName(tr("ctx.sensitive_procs"))
        self.titles_edit = QPlainTextEdit("\n".join(config.get("sensitive_titles")))
        self.titles_edit.setAccessibleName(tr("ctx.sensitive_titles"))
        for label, edit in ((tr("ctx.sensitive_procs"), self.procs_edit), (tr("ctx.sensitive_titles"), self.titles_edit)):
            col = QVBoxLayout()
            col.addWidget(QLabel(label))
            edit.setMaximumHeight(90)
            col.addWidget(edit)
            lists.addLayout(col)
        root.addLayout(lists)

        # -------------------------------------------------------------- application profiles
        title = QLabel(tr("ctx.profiles"))
        title.setObjectName("Section")
        root.addWidget(title)
        hint = QLabel(tr("ctx.profiles_hint"))
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.profiles = QTableWidget(0, 6)
        self.profiles.setHorizontalHeaderLabels([tr("ctx.col_process"), tr("ctx.col_lang"), tr("ctx.col_engines"),
                                                 tr("ctx.col_ocr"), tr("ctx.col_compact"), tr("ctx.col_domain")])
        self.profiles.horizontalHeader().setStretchLastSection(True)
        self.profiles.setSelectionBehavior(QTableWidget.SelectRows)
        self.profiles.setMinimumHeight(100)
        self.profiles.setAccessibleName(tr("ctx.profiles"))
        root.addWidget(self.profiles)
        for proc, prof in sens.sanitize_app_profiles(config.get("app_profiles"), self._domains()).items():
            self._add_profile_row(proc, prof)
        bar = QHBoxLayout()
        bar.addWidget(_button(tr("ctx.add"), lambda: self._add_profile_row("", {})))
        bar.addWidget(_button(tr("ctx.delete"), lambda: self._delete_rows(self.profiles)))
        bar.addStretch()
        root.addLayout(bar)
        root.addStretch()

    # ----------------------------------------------------------------------------- helpers
    @staticmethod
    def _domains() -> List[str]:
        return sorted(set(context_detector.BUILTIN_DOMAIN_NAMES) | set(context_detector.CUSTOM_DOMAINS))

    def _combo(self, items, current: str) -> QComboBox:
        box = QComboBox()
        for data, label in items:
            box.addItem(label, data)
        box.setCurrentIndex(max(box.findData(current), 0))
        return box

    def _add_rule_row(self, rule: Dict[str, str]) -> None:
        row = self.rules.rowCount()
        self.rules.insertRow(row)
        self.rules.setCellWidget(row, 0, self._combo([(k, tr(v)) for k, v in KIND_KEYS.items()], rule.get("kind", "host")))
        self.rules.setItem(row, 1, QTableWidgetItem(rule.get("pattern", "")))
        self.rules.setCellWidget(row, 2, self._combo([(d, d) for d in self._domains()], rule.get("domain", "ide")))
        self.rules.setItem(row, 3, QTableWidgetItem(rule.get("label", "")))

    def _add_profile_row(self, proc: str, prof: Dict[str, object]) -> None:
        row = self.profiles.rowCount()
        self.profiles.insertRow(row)
        self.profiles.setItem(row, 0, QTableWidgetItem(proc))
        self.profiles.setCellWidget(row, 1, self._combo([("", "-")] + [(n, n) for n in LANG_MAP], str(prof.get("target_lang", ""))))
        self.profiles.setItem(row, 2, QTableWidgetItem(", ".join(prof.get("engines", []))))
        self.profiles.setCellWidget(row, 3, self._combo([("", "-")] + [(o, o) for o in sens.OCR_CHOICES], str(prof.get("ocr_engine", ""))))
        compact = QCheckBox()
        compact.setChecked(bool(prof.get("compact", False)))
        self.profiles.setCellWidget(row, 4, compact)
        self.profiles.setCellWidget(row, 5, self._combo([("", "-")] + [(d, d) for d in self._domains()], str(prof.get("domain", ""))))

    @staticmethod
    def _delete_rows(table: QTableWidget) -> None:
        for row in sorted({i.row() for i in table.selectedIndexes()}, reverse=True):
            table.removeRow(row)

    def _move(self, delta: int) -> None:
        rows = sorted({i.row() for i in self.rules.selectedIndexes()})
        if len(rows) != 1:
            return
        row, target = rows[0], rows[0] + delta
        if not 0 <= target < self.rules.rowCount():
            return
        current = self._rules_from_table()
        current[row], current[target] = current[target], current[row]
        self.rules.setRowCount(0)
        for rule in current:
            self._add_rule_row(rule)
        self.rules.selectRow(target)

    # ----------------------------------------------------------------------------- web rules
    def _rules_from_table(self) -> List[Dict[str, str]]:
        out = []
        for row in range(self.rules.rowCount()):
            pattern = self.rules.item(row, 1)
            label = self.rules.item(row, 3)
            out.append({"kind": self.rules.cellWidget(row, 0).currentData(), "pattern": pattern.text() if pattern else "",
                        "domain": self.rules.cellWidget(row, 2).currentData(), "label": label.text() if label else ""})
        return out

    def web_rules(self) -> List[Dict[str, str]]:
        return wc.sanitize_web_rules(self._rules_from_table(), None)

    def _run_test(self) -> None:
        text = self.test_edit.text().strip()
        if not text:
            self.test_result.setText("")
            return
        host = wc.hostname_only(text)
        rules = [wc.SiteRule(r["kind"], r["pattern"], r["domain"], r.get("label", "")) for r in self.web_rules()]
        result = wc.resolve("chrome.exe", "" if host else text, host, user_rules=rules,
                            app_rules=context_detector.sanitize_app_rules(self.config.get("app_rules")))
        self.test_result.setText(result.describe())

    def _import_rules(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, tr("ctx.import"), "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = jsonsafe.load(fh)
            rules = wc.sanitize_web_rules(data)
        except (OSError, ValueError):
            self.test_result.setText(tr("ctx.import_failed"))
            return
        if not rules:
            self.test_result.setText(tr("ctx.import_failed"))
            return
        for rule in rules:
            self._add_rule_row(rule)

    def _export_rules(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, tr("ctx.export"), "web_rules.json", "JSON (*.json)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(self.web_rules(), fh, ensure_ascii=False, indent=1)
            except OSError:
                pass

    # ------------------------------------------------------------------------------- profiles
    def profiles_value(self) -> Dict[str, Dict[str, object]]:
        raw: Dict[str, Dict[str, object]] = {}
        for row in range(self.profiles.rowCount()):
            item = self.profiles.item(row, 0)
            proc = item.text().strip() if item else ""
            if not proc:
                continue
            engines = self.profiles.item(row, 2)
            raw[proc] = {"target_lang": self.profiles.cellWidget(row, 1).currentData(),
                         "engines": [e.strip() for e in (engines.text() if engines else "").split(",") if e.strip()],
                         "ocr_engine": self.profiles.cellWidget(row, 3).currentData(),
                         "compact": self.profiles.cellWidget(row, 4).isChecked() or None,
                         "domain": self.profiles.cellWidget(row, 5).currentData()}
        return sens.sanitize_app_profiles({p: {k: v for k, v in spec.items() if v not in ("", None, [])}
                                           for p, spec in raw.items()}, self._domains())

    # --------------------------------------------------------------------------------- values
    def values(self) -> dict:
        return {
            "web_rules": self.web_rules(),
            "web_context_uia": self.uia_cb.isChecked(),
            "share_site_with_ai": self.share_cb.isChecked(),
            "sensitive_guard": self.guard_cb.isChecked(),
            "sensitive_processes": sens.sanitize_process_list(self.procs_edit.toPlainText().splitlines()),
            "sensitive_titles": sens.sanitize_text_list(self.titles_edit.toPlainText().splitlines()),
            "app_profiles": self.profiles_value(),
        }

    def reset(self) -> None:
        from config import DEFAULTS
        self.rules.setRowCount(0)
        self.profiles.setRowCount(0)
        self.uia_cb.setChecked(False)
        self.share_cb.setChecked(False)
        self.guard_cb.setChecked(True)
        self.procs_edit.setPlainText("\n".join(DEFAULTS["sensitive_processes"]))
        self.titles_edit.setPlainText("\n".join(DEFAULTS["sensitive_titles"]))
