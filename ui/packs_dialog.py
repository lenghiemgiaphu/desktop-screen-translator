"""Domain packs window: import, enable / disable, reorder, remove and export (single instance, non-modal).

All the work (validation, preview, storage) is in :mod:`core.packs`; this file only shows it. Importing never
touches ``glossary.json`` or ``database.json``.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                             QMessageBox, QPushButton, QVBoxLayout)

import config as cfg_mod
from core import packs
from core.i18n import tr
from ui.styles import all_qss

log = logging.getLogger(__name__)


class PacksDialog(QDialog):
    changed = pyqtSignal()            # the enabled packs or their order changed: lookup stores must be rebuilt

    def __init__(self, store: packs.PackStore, config, glossary, parent=None):
        super().__init__(parent)
        self.store, self.config, self.glossary = store, config, glossary
        self.setWindowTitle(tr("packs.title"))
        self.setStyleSheet(all_qss(config.get("theme")))
        self.setMinimumSize(560, 420)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        root = QVBoxLayout(self)
        heading = QLabel(tr("packs.enable"))
        heading.setObjectName("Section")
        root.addWidget(heading)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("packs.title"))
        self.list.itemChanged.connect(lambda _i: self._save_order())
        self.list.currentItemChanged.connect(lambda *_a: self._show_detail())
        root.addWidget(self.list, stretch=1)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setObjectName("Status")
        root.addWidget(self.detail)
        self.status = QLabel("")
        self.status.setObjectName("Status")
        root.addWidget(self.status)

        row = QHBoxLayout()
        for text, slot in ((tr("packs.import"), self.import_pack), (tr("packs.starter"), self.import_starter),
                           (tr("packs.up"), lambda: self._move(-1)), (tr("packs.down"), lambda: self._move(1)),
                           (tr("packs.remove"), self.remove_pack)):
            btn = QPushButton(text)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _c=False, f=slot: f())
            row.addWidget(btn)
        row.addStretch()
        root.addLayout(row)
        row2 = QHBoxLayout()
        export = QPushButton(tr("packs.export"))
        export.setAutoDefault(False)
        export.clicked.connect(lambda: self.export_glossary())
        row2.addWidget(export)
        row2.addStretch()
        close = QPushButton(tr("ok"))
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        row2.addWidget(close)
        root.addLayout(row2)
        self.refresh()

    # --------------------------------------------------------------------------------- list
    def refresh(self) -> None:
        installed = self.store.installed()
        order = [i for i in self.config.get("pack_order") if i in installed]
        blocked = self.list.blockSignals(True)
        self.list.clear()
        for pack_id in order + [i for i in installed if i not in order]:        # enabled first, in the user's order
            pack = installed[pack_id]
            m = pack.manifest
            item = QListWidgetItem(f"{m.name}   v{m.version}  \u2022  {len(pack.entries)}  \u2022  {m.domain}"
                                   + ("" if m.reviewed else "  \u2022  " + tr("packs.unreviewed").split(" - ")[0]))
            item.setData(Qt.UserRole, pack_id)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if pack_id in order else Qt.Unchecked)
            self.list.addItem(item)
        self.list.blockSignals(blocked)
        if not installed:
            self.detail.setText(tr("packs.none"))
        self._show_detail()

    def _ids(self, only_checked) -> List[str]:
        out = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if not only_checked or item.checkState() == Qt.Checked:
                out.append(item.data(Qt.UserRole))
        return out

    def _save_order(self) -> None:
        enabled = self._ids(True)
        self.config.update(pack_order=enabled)
        self.changed.emit()

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.list.count():
            return
        blocked = self.list.blockSignals(True)
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)
        self.list.blockSignals(blocked)
        self._save_order()

    def _show_detail(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        pack = self.store.installed().get(item.data(Qt.UserRole))
        if pack is None:
            return
        m = pack.manifest
        lines = [m.description, f"{m.author}  \u2022  {m.license}".strip(" \u2022")]
        if not m.reviewed:
            lines.append(tr("packs.unreviewed"))
        self.detail.setText("\n".join(l for l in lines if l))

    def _say(self, text: str) -> None:
        self.status.setText(text)

    # ------------------------------------------------------------------------------- import
    def import_pack(self, start_dir: str = "") -> None:
        path, _filter = QFileDialog.getOpenFileName(self, tr("packs.import"), start_dir,
                                                    "Domain pack (*.cutpack.json);;JSON (*.json)")
        if path:
            self._import_file(Path(path))

    def import_starter(self) -> None:
        self.import_pack(str(cfg_mod.BASE_DIR / "starter_packs"))

    def _import_file(self, path: Path) -> None:
        try:
            raw = path.read_bytes()
            pack = packs.parse_pack(raw, app_version=cfg_mod.APP_VERSION)
        except (OSError, packs.PackError) as exc:
            self._say(tr("packs.invalid", reason=str(exc) if isinstance(exc, packs.PackError) else "file"))
            return
        installed = self.store.installed().get(pack.manifest.id)
        lang = (pack.manifest.target_langs or ["vi"])[0]
        preview = packs.preview_import(pack, self.glossary, installed, lang)
        text = tr("packs.preview", name=pack.manifest.name, version=pack.manifest.version, entries=preview.entries,
                  conflicts=len(preview.conflicts), license=preview.license or "-")
        if preview.replaces_version:
            text += "\n" + tr("packs.replace", version=preview.replaces_version)
        if not preview.reviewed:
            text += "\n" + tr("packs.unreviewed")
        if QMessageBox.question(self, tr("packs.import"), text) != QMessageBox.Yes:
            return
        try:
            self.store.commit(raw)
        except (OSError, packs.PackError) as exc:
            self._say(tr("packs.invalid", reason=str(exc)))
            return
        order = list(self.config.get("pack_order"))
        if pack.manifest.id not in order:
            order.append(pack.manifest.id)
            self.config.update(pack_order=order)
        self.refresh()
        self._say(tr("packs.imported", name=pack.manifest.name))
        self.changed.emit()

    def remove_pack(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        pack_id = item.data(Qt.UserRole)
        self.store.remove(pack_id)
        self.config.update(pack_order=[i for i in self.config.get("pack_order") if i != pack_id])
        self.refresh()
        self.changed.emit()

    # ------------------------------------------------------------------------------- export
    def export_glossary(self) -> None:
        domain, ok = QInputDialog.getText(self, tr("packs.export"), tr("packs.export_filter"))
        if not ok:
            return
        name, ok = QInputDialog.getText(self, tr("packs.export"), tr("packs.title"), text="My pack")
        if not ok or not name.strip():
            return
        keep = QMessageBox.question(self, tr("packs.export"), tr("packs.keep_notes") + "?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")[:40] or "my-pack"
        manifest = packs.Manifest(id=slug, name=name.strip()[:60], domain=domain.strip().lower() or "general",
                                  source_lang="", target_langs=[], author="", license="")
        try:
            raw = packs.export_glossary_as_pack(self.glossary, manifest, domain=domain.strip().lower() or None,
                                                keep_notes=keep)
            count = len(packs.parse_pack(raw, app_version=cfg_mod.APP_VERSION).entries)
        except packs.PackError as exc:
            self._say(tr("packs.invalid", reason=str(exc)))
            return
        path, _filter = QFileDialog.getSaveFileName(self, tr("packs.export"), f"{slug}{packs.PACK_SUFFIX}",
                                                    "Domain pack (*.cutpack.json)")
        if path:
            try:
                Path(path).write_bytes(raw)
            except OSError as exc:
                self._say(str(exc))
                return
            self._say(tr("packs.exported", n=count))
