"""Settings > Context: website rules (with a Test box), sensitive applications and per-application profiles.

Everything is validated by the pure functions in :mod:`core.web_context` / :mod:`core.sensitive` when the dialog
is accepted (``values()``), so a bad row is dropped rather than stored.
"""
from __future__ import annotations

import json
from typing import Dict, List

from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from core import context_detector, jsonsafe
from core import sensitive as sens
from core import web_context as wc
from core.i18n import tr
from core.languages import LANG_MAP, display_name
from ui.form_kit import Combo, Group, Page, SettingRow, Switch, button, domain_label

KIND_KEYS = {"host": "ctx.kind_host", "title_contains": "ctx.kind_title_contains", "title_starts": "ctx.kind_title_starts"}


def _table(titles: List[str], name: str, height: int) -> QTableWidget:
    table = QTableWidget(0, len(titles))
    table.setHorizontalHeaderLabels(titles)
    table.horizontalHeader().setStretchLastSection(True)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(36)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setMinimumHeight(height)
    table.setAccessibleName(name)
    return table


def _stack(*parts) -> QWidget:
    """Widgets and layouts under each other, as the control of one row."""
    box = QWidget()
    box.setObjectName("Plain")
    column = QVBoxLayout(box)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(8)
    for part in parts:
        column.addWidget(part) if isinstance(part, QWidget) else column.addLayout(part)
    return box


def _bar(*actions) -> QHBoxLayout:
    bar = QHBoxLayout()
    for text, slot in actions:
        bar.addWidget(button(text, slot, "Flat"))
    bar.addStretch()
    return bar


class ContextPage(Page):
    def __init__(self, config):
        super().__init__(tr("set.context"))
        self.config = config
        self._build_rules()
        self._build_sensitive()
        self._build_profiles()

    def _build_rules(self) -> None:
        self.rules = _table([tr("ctx.col_kind"), tr("ctx.col_pattern"), tr("ctx.col_domain"), tr("ctx.col_label")],
                            tr("ctx.web_rules"), 120)
        for col, width in enumerate((150, 170, 130)):
            self.rules.setColumnWidth(col, width)
        for rule in wc.sanitize_web_rules(self.config.get("web_rules")):
            self._add_rule_row(rule)
        bar = _bar((tr("ctx.add"), lambda: self._add_rule_row({"kind": "host", "pattern": "", "domain": "ide"})),
                   (tr("ctx.delete"), lambda: self._delete_rows(self.rules)),
                   (tr("ctx.up"), lambda: self._move(-1)), (tr("ctx.down"), lambda: self._move(1)),
                   (tr("ctx.import"), self._import_rules), (tr("ctx.export"), self._export_rules))
        self.test_edit = QLineEdit()
        self.test_edit.setPlaceholderText(tr("ctx.test_placeholder"))
        self.test_edit.textChanged.connect(lambda _t: self._run_test())
        self.test_result = QLabel("")
        self.test_result.setObjectName("RowHint")
        self.test_result.setWordWrap(True)
        self.uia_cb = Switch(self.config.get("web_context_uia"))
        self.share_cb = Switch(self.config.get("share_site_with_ai"))
        self.add(Group(tr("ctx.web_rules"), (
            SettingRow("", _stack(self.rules, bar), tr("ctx.web_rules_hint"), below=True, keywords=tr("ctx.web_rules")),
            SettingRow(tr("fk.test_rules"), _stack(self.test_edit, self.test_result), below=True),
            SettingRow(tr("fk.read_address"), self.uia_cb, tr("ctx.uia_hint")),
            SettingRow(tr("fk.share_site"), self.share_cb, tr("fk.share_site_hint")))))

    def _build_sensitive(self) -> None:
        self.guard_cb = Switch(self.config.get("sensitive_guard"))
        self.procs_edit = QPlainTextEdit("\n".join(self.config.get("sensitive_processes")))
        self.titles_edit = QPlainTextEdit("\n".join(self.config.get("sensitive_titles")))
        lists = QGridLayout()
        lists.setHorizontalSpacing(12)
        for col, (name, edit) in enumerate(((tr("ctx.sensitive_procs"), self.procs_edit), (tr("ctx.sensitive_titles"), self.titles_edit))):
            label = QLabel(name)
            label.setObjectName("RowHint")
            edit.setAccessibleName(name)
            edit.setFixedHeight(110)
            lists.addWidget(label, 0, col)
            lists.addWidget(edit, 1, col)
        self.add(Group(tr("ctx.sensitive"), (
            SettingRow(tr("fk.guard"), self.guard_cb, tr("ctx.sensitive_guard")),
            SettingRow("", _stack(lists), below=True, keywords=" ".join((tr("ctx.sensitive_procs"), tr("ctx.sensitive_titles")))))))

    def _build_profiles(self) -> None:
        self.profiles = _table([tr("ctx.col_process"), tr("ctx.col_lang"), tr("ctx.col_engines"), tr("ctx.col_ocr"),
                                tr("ctx.col_compact"), tr("ctx.col_domain")], tr("ctx.profiles"), 120)
        for col, width in enumerate((115, 130, 95, 90, 50)):
            self.profiles.setColumnWidth(col, width)
        for proc, prof in sens.sanitize_app_profiles(self.config.get("app_profiles"), self._domains()).items():
            self._add_profile_row(proc, prof)
        bar = _bar((tr("ctx.add"), lambda: self._add_profile_row("", {})), (tr("ctx.delete"), lambda: self._delete_rows(self.profiles)))
        self.add(Group(tr("ctx.profiles"), (
            SettingRow("", _stack(self.profiles, bar), tr("ctx.profiles_hint"), below=True, keywords=tr("ctx.profiles")),)))

    # ----------------------------------------------------------------------------- helpers
    @staticmethod
    def _domains() -> List[str]:
        return sorted(set(context_detector.BUILTIN_DOMAIN_NAMES) | set(context_detector.CUSTOM_DOMAINS))

    def _combo(self, items, current: str) -> QComboBox:
        return Combo(items, current)

    def _add_rule_row(self, rule: Dict[str, str]) -> None:
        row = self.rules.rowCount()
        self.rules.insertRow(row)
        self.rules.setCellWidget(row, 0, self._combo([(k, tr(v)) for k, v in KIND_KEYS.items()], rule.get("kind", "host")))
        self.rules.setItem(row, 1, QTableWidgetItem(rule.get("pattern", "")))
        self.rules.setCellWidget(row, 2, self._combo([(d, domain_label(d)) for d in self._domains()], rule.get("domain", "ide")))
        self.rules.setItem(row, 3, QTableWidgetItem(rule.get("label", "")))

    def _add_profile_row(self, proc: str, prof: Dict[str, object]) -> None:
        row = self.profiles.rowCount()
        self.profiles.insertRow(row)
        self.profiles.setItem(row, 0, QTableWidgetItem(proc))
        self.profiles.setCellWidget(row, 1, self._combo([("", "-")] + [(n, display_name(n)) for n in LANG_MAP], str(prof.get("target_lang", ""))))
        self.profiles.setItem(row, 2, QTableWidgetItem(", ".join(prof.get("engines", []))))
        self.profiles.setCellWidget(row, 3, self._combo([("", "-")] + [(o, o) for o in sens.OCR_CHOICES], str(prof.get("ocr_engine", ""))))
        compact = QCheckBox()
        compact.setChecked(bool(prof.get("compact", False)))
        self.profiles.setCellWidget(row, 4, compact)
        self.profiles.setCellWidget(row, 5, self._combo([("", "-")] + [(d, domain_label(d)) for d in self._domains()], str(prof.get("domain", ""))))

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
