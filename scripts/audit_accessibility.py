#!/usr/bin/env python3
"""Static accessibility audit of ui/*.py (no Qt needed). It measures only what source code and theme tokens can show:

* WCAG contrast of every (text, background) pair of every theme (the same pairs tests/test_ui_themes.py asserts);
* controls (buttons, tool buttons, line edits, combo boxes, check boxes ...) assigned to ``self.<attr>`` and whether that
  attribute gets ``setAccessibleName`` (or, for buttons, visible text); icon-only buttons without an accessible name are listed;
* shortcuts and tab-order calls found in the source;
* whether the code reacts to the system high-contrast / forced-colours mode (search for the Windows API names).

It does NOT run the application, a screen reader, or a keyboard walk-through: those are listed as NOT TESTED in
docs/ACCESSIBILITY.md. Heuristic by design (an AST scan cannot follow every assignment): read the counts as a floor of what to review.

    python scripts/audit_accessibility.py            # markdown report on stdout
    python scripts/audit_accessibility.py --json
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CONTROLS = {"QPushButton", "QToolButton", "QLineEdit", "QComboBox", "LanguageBox", "QCheckBox", "QRadioButton", "QSpinBox", "QSlider",
            "QPlainTextEdit", "QTextEdit", "QListWidget", "QTableWidget", "QTreeWidget", "QTabWidget"}
BUTTONS = {"QPushButton", "QToolButton"}
HIGH_CONTRAST_MARKERS = ("SPI_GETHIGHCONTRAST", "HIGHCONTRAST", "forced-colors", "forced_colors", "highcontrast")


def _call_name(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name):
            return f.id
        if isinstance(f, ast.Attribute):
            return f.attr
    return None


def _self_attr(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return None


def audit_file(path: Path) -> Dict[str, object]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    controls: Dict[str, Dict[str, object]] = {}
    named: set = set()
    tooltip: set = set()
    shortcuts: List[str] = []
    tab_orders = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            attr, kind = _self_attr(node.targets[0]), _call_name(node.value)
            if attr and kind in CONTROLS:
                first = node.value.args[0] if node.value.args else None            # type: ignore[attr-defined]
                has_text = isinstance(first, ast.Constant) and isinstance(first.value, str) and bool(first.value.strip()) \
                    or (first is not None and not isinstance(first, ast.Constant))
                controls[attr] = {"kind": kind, "line": node.lineno, "has_text": bool(has_text)}
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = _self_attr(node.func.value)
            if node.func.attr in ("setAccessibleName", "setAccessibleDescription") and owner:
                named.add(owner)
            elif node.func.attr == "setToolTip" and owner:
                tooltip.add(owner)
            elif node.func.attr in ("setShortcut", "setShortcuts") and node.args:
                a = node.args[0]
                shortcuts.append(ast.unparse(a) if hasattr(ast, "unparse") else "?")
            elif node.func.attr == "setTabOrder":
                tab_orders += 1
        if _call_name(node) == "QShortcut" and isinstance(node, ast.Call) and node.args:
            shortcuts.append(ast.unparse(node.args[0]) if hasattr(ast, "unparse") else "?")
    icon_only_unnamed = sorted(a for a, c in controls.items()
                               if c["kind"] in BUTTONS and not c["has_text"] and a not in named)
    unnamed_edits = sorted(a for a, c in controls.items()
                           if c["kind"] in ("QLineEdit", "QComboBox", "LanguageBox", "QSpinBox", "QPlainTextEdit", "QTextEdit")
                           and a not in named)
    return {"controls": len(controls), "named": len([a for a in controls if a in named]),
            "icon_only_buttons_without_accessible_name": icon_only_unnamed,
            "input_controls_without_accessible_name": unnamed_edits,
            "tooltips_on_controls": len([a for a in controls if a in tooltip]),
            "shortcuts": shortcuts, "tab_order_calls": tab_orders}


def contrast_table() -> List[Dict[str, object]]:
    from ui import styles
    rows = []
    for theme in styles.THEMES:
        tokens = styles.palette(theme) if hasattr(styles, "palette") else styles.THEMES[theme]
        t = tokens.as_dict() if hasattr(tokens, "as_dict") else dict(vars(tokens)) if not isinstance(tokens, dict) else tokens
        for fg, bg in styles.CONTRAST_PAIRS:
            r = styles.contrast_ratio(t[fg], t[bg])
            rows.append({"theme": theme, "text": fg, "background": bg, "ratio": round(r, 2), "aa_text_4.5": r >= styles.WCAG_AA})
        for fg, bg in styles.NON_TEXT_PAIRS:
            r = styles.contrast_ratio(t[fg], t[bg])
            rows.append({"theme": theme, "text": fg, "background": bg, "ratio": round(r, 2), "non_text_3.0": r >= styles.WCAG_NON_TEXT})
    return rows


def high_contrast_support() -> Dict[str, object]:
    hits = []
    for path in sorted(list((ROOT / "ui").glob("*.py")) + list((ROOT / "core").glob("*.py")) + [ROOT / "main.py", ROOT / "config.py"]):
        text = path.read_text(encoding="utf-8")
        for marker in HIGH_CONTRAST_MARKERS:
            if re.search(re.escape(marker), text, re.IGNORECASE):
                hits.append(f"{path.relative_to(ROOT)}: {marker}")
    return {"markers_searched": list(HIGH_CONTRAST_MARKERS), "hits": hits, "responds_to_system_high_contrast": bool(hits)}


def run() -> Dict[str, object]:
    files = {p.name: audit_file(p) for p in sorted((ROOT / "ui").glob("*.py")) if p.name != "__init__.py"}
    totals = {
        "files": len(files),
        "controls": sum(f["controls"] for f in files.values()),                         # type: ignore[misc]
        "controls_with_accessible_name": sum(f["named"] for f in files.values()),       # type: ignore[misc]
        "icon_only_buttons_without_accessible_name": sorted(
            f"{n}:{a}" for n, f in files.items() for a in f["icon_only_buttons_without_accessible_name"]),   # type: ignore[attr-defined]
        "input_controls_without_accessible_name": sum(len(f["input_controls_without_accessible_name"]) for f in files.values()),  # type: ignore[arg-type]
        "shortcut_definitions": sum(len(f["shortcuts"]) for f in files.values()),       # type: ignore[arg-type]
        "tab_order_calls": sum(f["tab_order_calls"] for f in files.values()),           # type: ignore[misc]
    }
    contrast = contrast_table()
    fails = [r for r in contrast if r.get("aa_text_4.5") is False or r.get("non_text_3.0") is False]
    return {"totals": totals, "per_file": files, "high_contrast": high_contrast_support(),
            "contrast": {"themes": sorted({r["theme"] for r in contrast}), "pairs_checked": len(contrast),
                         "failures": fails, "lowest_text_ratio": min((r["ratio"] for r in contrast if "aa_text_4.5" in r), default=None)}}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    report = run()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    t, c, h = report["totals"], report["contrast"], report["high_contrast"]
    print(f"contrast: {c['pairs_checked']} pairs over {len(c['themes'])} themes, failures: {len(c['failures'])}, lowest text ratio {c['lowest_text_ratio']}")
    print(f"controls found: {t['controls']} in {t['files']} files; with setAccessibleName: {t['controls_with_accessible_name']}")
    print(f"icon-only buttons without an accessible name ({len(t['icon_only_buttons_without_accessible_name'])}): "
          + ", ".join(t["icon_only_buttons_without_accessible_name"]))
    print(f"input controls without an accessible name: {t['input_controls_without_accessible_name']}")
    print(f"shortcut definitions: {t['shortcut_definitions']}; setTabOrder calls: {t['tab_order_calls']}")
    print(f"responds to system high contrast: {h['responds_to_system_high_contrast']} ({len(h['hits'])} hits)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
