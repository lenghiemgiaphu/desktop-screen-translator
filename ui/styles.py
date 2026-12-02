"""Token-driven theme engine shared by the overlay, result cards and the settings dialog.

Every colour lives in a :class:`Palette`; the ``*_qss(theme)`` functions only
substitute those tokens into Qt style-sheet templates, so a widget never needs a
hardcoded hex value and adding a theme means adding one palette.

Two themes ship:

* ``academic_light`` (default) - paper-inspired "Academic Daylight" palette.
  Text/background pairs are WCAG AA (>= 4.5:1); see :data:`CONTRAST_PAIRS` and the unit tests.
* ``studio_dark`` - the original dark look.

The module is deliberately free of any Qt import so it can be unit-tested anywhere.
"""

from dataclasses import dataclass, fields
from string import Template
from typing import Dict, Mapping, Tuple

from config import DEFAULT_THEME, THEME_ACADEMIC_LIGHT, THEME_NAMES, THEME_STUDIO_DARK

BadgeColors = Tuple[str, str, str]          # (background, foreground, border)
BADGE_KINDS = ("local", "google", "cache", "error", "context", "history")


@dataclass(frozen=True)
class Palette:
    name: str
    label: str
    # surfaces
    container_bg: str
    container_border: str
    card_bg: str
    card_border: str
    card_hover_bg: str
    card_hover_border: str
    divider: str
    # primary accent (primary buttons, active toggles, progress chunks) + text on it
    accent: str
    accent_hover: str
    accent_text: str
    # secondary accent (pinyin phonetics, "+ Save")
    teal: str
    teal_bg: str
    teal_border: str
    teal_hover_bg: str
    # text
    text_header: str
    text_hint: str
    text_source: str
    text_pinyin: str
    text_translation: str
    text_meta: str
    text_warn: str
    # inputs and drop-down popups
    input_bg: str
    input_text: str
    input_border: str
    input_focus: str
    popup_bg: str
    popup_text: str
    popup_border: str
    popup_select_bg: str
    # header buttons
    btn_bg: str
    btn_text: str
    btn_border: str
    btn_hover_bg: str
    btn_hover_text: str
    danger_bg: str
    danger_text: str
    danger_border: str
    danger_hover_bg: str
    close_text: str
    close_hover_bg: str
    close_hover_text: str
    # card buttons
    copy_raw_bg: str
    copy_raw_text: str
    copy_raw_border: str
    copy_raw_hover_bg: str
    copy_raw_hover_text: str
    copy_trans_bg: str
    copy_trans_text: str
    copy_trans_border: str
    copy_trans_hover_bg: str
    copy_trans_hover_text: str
    copy_trans_off_bg: str
    copy_trans_off_text: str
    copy_trans_off_border: str
    # misc
    scrollbar: str
    progress_bg: str
    badges: Mapping[str, BadgeColors]

    def tokens(self) -> Dict[str, str]:
        """Flat ``{token: value}`` mapping used for template substitution."""
        return {f.name: getattr(self, f.name) for f in fields(self) if isinstance(getattr(self, f.name), str)}


ACADEMIC_LIGHT = Palette(
    name=THEME_ACADEMIC_LIGHT, label="Academic Light",
    container_bg="#F8FAFC", container_border="#CBD5E1",
    card_bg="#FFFFFF", card_border="#E2E8F0", card_hover_bg="#F1F5F9", card_hover_border="#94A3B8",
    divider="#E2E8F0",
    accent="#1E3A8A", accent_hover="#1D4ED8", accent_text="#FFFFFF",              # Academic Navy
    teal="#0F766E", teal_bg="#F0FDFA", teal_border="#99F6E4", teal_hover_bg="#CCFBF1",  # Scholarly Teal
    text_header="#475569", text_hint="#475569", text_source="#475569", text_pinyin="#0F766E",
    text_translation="#0F172A", text_meta="#586579", text_warn="#92400E",
    input_bg="#FFFFFF", input_text="#0F172A", input_border="#CBD5E1", input_focus="#1E3A8A",
    popup_bg="#FFFFFF", popup_text="#0F172A", popup_border="#CBD5E1", popup_select_bg="#E2E8F0",
    btn_bg="#FFFFFF", btn_text="#334155", btn_border="#CBD5E1", btn_hover_bg="#F1F5F9", btn_hover_text="#0F172A",
    danger_bg="#FEF2F2", danger_text="#B91C1C", danger_border="#FECACA", danger_hover_bg="#FEE2E2",
    close_text="#475569", close_hover_bg="#DC2626", close_hover_text="#FFFFFF",
    copy_raw_bg="#F8FAFC", copy_raw_text="#475569", copy_raw_border="#CBD5E1",
    copy_raw_hover_bg="#F1F5F9", copy_raw_hover_text="#0F172A",
    copy_trans_bg="#1E3A8A", copy_trans_text="#FFFFFF", copy_trans_border="#1E3A8A",
    copy_trans_hover_bg="#1D4ED8", copy_trans_hover_text="#FFFFFF",
    copy_trans_off_bg="#E2E8F0", copy_trans_off_text="#94A3B8", copy_trans_off_border="#CBD5E1",
    scrollbar="#CBD5E1", progress_bg="#E2E8F0",
    badges={
        "local": ("#DCFCE7", "#166534", "#86EFAC"),
        "google": ("#DBEAFE", "#1E40AF", "#93C5FD"),
        "cache": ("#EDE9FE", "#5B21B6", "#C4B5FD"),
        "error": ("#FEF3C7", "#92400E", "#FCD34D"),
        "context": ("#F1F5F9", "#334155", "#CBD5E1"),
        "history": ("#F1F5F9", "#334155", "#CBD5E1"),
    },
)

STUDIO_DARK = Palette(
    name=THEME_STUDIO_DARK, label="Studio Dark",
    container_bg="#1D1E23", container_border="#3A3D47",
    card_bg="#272930", card_border="#353842", card_hover_bg="#2B2E36", card_hover_border="#4B505E",
    divider="#353842",
    accent="#2563EB", accent_hover="#1D4ED8", accent_text="#FFFFFF",
    teal="#5EEAD4", teal_bg="#12312F", teal_border="#1F5F59", teal_hover_bg="#17403D",
    text_header="#9CA3AF", text_hint="#8E95A5", text_source="#9CA3AF", text_pinyin="#5EEAD4",
    text_translation="#F3F4F6", text_meta="#8E95A5", text_warn="#FBBF24",
    input_bg="#272930", input_text="#F3F4F6", input_border="#3A3D47", input_focus="#5B6275",
    popup_bg="#272930", popup_text="#E5E7EB", popup_border="#454957", popup_select_bg="#373B47",
    btn_bg="#272930", btn_text="#D1D5DB", btn_border="#3A3D47", btn_hover_bg="#32353E", btn_hover_text="#FFFFFF",
    danger_bg="#2E2326", danger_text="#F87171", danger_border="#4B2E33", danger_hover_bg="#3F282C",
    close_text="#9CA3AF", close_hover_bg="#DC2626", close_hover_text="#FFFFFF",
    copy_raw_bg="#2F323B", copy_raw_text="#9CA3AF", copy_raw_border="#3E424E",
    copy_raw_hover_bg="#3B3F4B", copy_raw_hover_text="#E5E7EB",
    copy_trans_bg="#373B47", copy_trans_text="#E5E7EB", copy_trans_border="#4A4F5E",
    copy_trans_hover_bg="#464B59", copy_trans_hover_text="#FFFFFF",
    copy_trans_off_bg="#2A2C33", copy_trans_off_text="#5B6070", copy_trans_off_border="#343741",
    scrollbar="#3E424E", progress_bg="#272930",
    badges={
        "local": ("#16301F", "#4ADE80", "#2E5A44"),
        "google": ("#1B2A44", "#60A5FA", "#2B4470"),
        "cache": ("#2A2A3D", "#A5B4FC", "#41416B"),
        "error": ("#3A2A12", "#FBBF24", "#6B4A12"),
        "context": ("#262932", "#9CA3AF", "#3A3D47"),
        "history": ("#262932", "#9CA3AF", "#3A3D47"),
    },
)

THEMES: Dict[str, Palette] = {ACADEMIC_LIGHT.name: ACADEMIC_LIGHT, STUDIO_DARK.name: STUDIO_DARK}
THEME_LABELS: Dict[str, str] = {name: p.label for name, p in THEMES.items()}


def palette(theme: str = DEFAULT_THEME) -> Palette:
    """The palette for ``theme``; an unknown name falls back to the default theme."""
    return THEMES.get(theme, THEMES[DEFAULT_THEME])


# ------------------------------------------------------------------- WCAG contrast
# (foreground token, background token): every pair that carries readable text.
CONTRAST_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("text_header", "container_bg"), ("text_hint", "container_bg"), ("text_warn", "container_bg"),
    ("close_text", "container_bg"),
    ("text_source", "card_bg"), ("text_source", "card_hover_bg"),
    ("text_pinyin", "card_bg"), ("text_pinyin", "card_hover_bg"),
    ("text_translation", "card_bg"), ("text_translation", "card_hover_bg"),
    ("text_meta", "card_bg"), ("text_meta", "card_hover_bg"), ("text_warn", "card_bg"),
    ("input_text", "input_bg"), ("popup_text", "popup_bg"), ("popup_text", "popup_select_bg"),
    ("btn_text", "btn_bg"), ("btn_hover_text", "btn_hover_bg"),
    ("danger_text", "danger_bg"), ("danger_text", "danger_hover_bg"),
    ("accent_text", "accent"), ("accent_text", "accent_hover"),
    ("teal", "teal_bg"), ("teal", "teal_hover_bg"),
    ("copy_raw_text", "copy_raw_bg"), ("copy_raw_hover_text", "copy_raw_hover_bg"),
    ("copy_trans_text", "copy_trans_bg"), ("copy_trans_hover_text", "copy_trans_hover_bg"),
)
WCAG_AA = 4.5


def _linear(channel: int) -> float:
    c = channel / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    """WCAG relative luminance of ``#RRGGBB``."""
    value = color.lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio (1.0 - 21.0) between two ``#RRGGBB`` colours."""
    a, b = relative_luminance(foreground), relative_luminance(background)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


# ----------------------------------------------------------------- style sheets
def _render(template: str, theme: str) -> str:
    return Template(template).substitute(palette(theme).tokens())


def badge_qss(kind: str, theme: str = DEFAULT_THEME) -> str:
    """Pill style for a source / context / history badge."""
    badges = palette(theme).badges
    bg, fg, border = badges.get(kind, badges["history"])
    return (f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 8px; padding: 1px 7px; font-family: 'Segoe UI'; font-size: 7.5pt; font-weight: 600;")


_OVERLAY = """
QWidget#MainContainer { background-color: $container_bg; border: 1px solid $container_border; border-radius: 10px; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel#HeaderTitle { color: $text_header; font-family: "Segoe UI"; font-size: 8.5pt; font-weight: 600; }
QLabel#Hint { color: $text_hint; font-family: "Segoe UI"; font-size: 9pt; padding: 8px 2px; }
QLabel#ErrorHint { color: $text_warn; font-family: "Segoe UI"; font-size: 9pt; padding: 8px 2px; }
QComboBox { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; border-radius: 5px;
            padding: 3px 8px; font-family: "Segoe UI"; font-size: 9pt; min-width: 160px; }
QComboBox:hover, QComboBox:focus { border-color: $input_focus; }
QComboBox#DomainCombo { min-width: 74px; padding: 1px 6px; font-size: 8pt; border-radius: 8px; }
QComboBox QLineEdit { background: transparent; color: $input_text; border: none; selection-background-color: $accent;
                      selection-color: $accent_text; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border;
                              selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QLineEdit#HistorySearch { background-color: $input_bg; color: $input_text; border: 1px solid $input_border;
                          border-radius: 5px; padding: 5px 9px; font-family: "Segoe UI"; font-size: 9pt; }
QLineEdit#HistorySearch:focus { border-color: $input_focus; }
QPushButton#HeaderBtn, QPushButton#PinBtn { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border;
                        border-radius: 5px; padding: 3px 9px; font-family: "Segoe UI", "Segoe UI Emoji"; font-size: 8.5pt;
                        font-weight: 600; }
QPushButton#PinBtn { padding: 3px 7px; }
QPushButton#HeaderBtn:hover, QPushButton#PinBtn:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#HeaderBtn[active="true"], QPushButton#PinBtn[active="true"] { background-color: $accent;
                        border-color: $accent; color: $accent_text; }
QPushButton#DangerBtn { background-color: $danger_bg; color: $danger_text; border: 1px solid $danger_border; border-radius: 5px;
                        padding: 4px 9px; font-size: 8.5pt; }
QPushButton#DangerBtn:hover { background-color: $danger_hover_bg; }
QPushButton#CloseBtn { background-color: transparent; color: $close_text; border: none; border-radius: 5px;
                       font-size: 11pt; font-weight: bold; }
QPushButton#CloseBtn:hover { background-color: $close_hover_bg; color: $close_hover_text; }
QPushButton#HeaderBtn:disabled { background-color: transparent; color: $text_hint; border: 1px solid $btn_border; }
QPushButton#SplitArrow { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border; border-left: none;
                         border-top-left-radius: 0; border-bottom-left-radius: 0; border-top-right-radius: 5px;
                         border-bottom-right-radius: 5px; padding: 3px 4px; font-size: 7pt; }
QPushButton#SplitArrow:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#SplitArrow:disabled { background-color: transparent; color: $text_hint; }
QPushButton#SaveAllBtn { background-color: $accent; color: $accent_text; border: 1px solid $accent; border-radius: 5px;
                         padding: 3px 12px; font-family: "Segoe UI"; font-size: 8.5pt; font-weight: 600; }
QPushButton#SaveAllBtn:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton#SaveAllBtn:disabled { background-color: transparent; color: $text_hint; border: 1px solid $btn_border; }
QLabel#StatusLine { color: $text_hint; font-family: "Segoe UI"; font-size: 8pt; padding: 0 2px; }
QLabel#StatusLine[kind="error"] { color: $text_warn; }
QLabel#GripGlyph { color: $text_hint; font-family: "Segoe UI"; font-size: 9pt; }
QMenu { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px; }
QMenu::item { padding: 4px 18px; border-radius: 4px; }
QMenu::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QMenu::item:disabled { color: $text_hint; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 2px 0; }
QScrollBar::handle:vertical { background: $scrollbar; border-radius: 3px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QProgressBar { background-color: $progress_bg; border: none; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background-color: $accent; border-radius: 2px; }
"""

_CARD = """
QWidget#ResultCard { background-color: $card_bg; border: 1px solid $card_border; border-radius: 7px; }
QWidget#ResultCard:hover { border: 1px solid $card_hover_border; background-color: $card_hover_bg; }
QWidget#ResultCard QLabel { background: transparent; }
QLabel#MetaTag { color: $text_meta; font-family: "Segoe UI"; font-size: 8pt; font-weight: 600; }
QLabel#SourceText { color: $text_source; font-family: "Segoe UI"; font-size: 9pt; }
QLabel#PinyinText { color: $text_pinyin; font-family: "Segoe UI"; font-size: 8.5pt; }
QLabel#TransText { color: $text_translation; font-family: "Segoe UI"; font-size: 10.5pt; font-weight: 600; }
QLabel#ErrorText { color: $text_warn; font-family: "Segoe UI"; font-size: 9pt; font-weight: 600; }
QFrame#CardDivider { background-color: $divider; border: none; min-height: 1px; max-height: 1px; }
QPushButton#CopyRawBtn { background-color: $copy_raw_bg; color: $copy_raw_text; border: 1px solid $copy_raw_border;
                         border-radius: 4px; font-family: "Segoe UI"; font-size: 8pt; }
QPushButton#CopyRawBtn:hover { background-color: $copy_raw_hover_bg; color: $copy_raw_hover_text; }
QPushButton#CopyTransBtn { background-color: $copy_trans_bg; color: $copy_trans_text; border: 1px solid $copy_trans_border;
                           border-radius: 4px; font-family: "Segoe UI"; font-size: 8pt; font-weight: 600; }
QPushButton#CopyTransBtn:hover { background-color: $copy_trans_hover_bg; color: $copy_trans_hover_text; }
QPushButton#CopyTransBtn:disabled { background-color: $copy_trans_off_bg; color: $copy_trans_off_text;
                                    border-color: $copy_trans_off_border; }
QPushButton#SpeakRawBtn { background-color: $copy_raw_bg; color: $copy_raw_text; border: 1px solid $copy_raw_border;
                          border-radius: 4px; font-family: "Segoe UI Emoji", "Segoe UI"; font-size: 9pt; }
QPushButton#SpeakRawBtn:hover { background-color: $copy_raw_hover_bg; color: $copy_raw_hover_text; }
QPushButton#SpeakRawBtn:disabled { background-color: $copy_trans_off_bg; color: $copy_trans_off_text;
                                   border-color: $copy_trans_off_border; }
QPushButton#SpeakTransBtn { background-color: $copy_trans_bg; color: $copy_trans_text; border: 1px solid $copy_trans_border;
                            border-radius: 4px; font-family: "Segoe UI Emoji", "Segoe UI"; font-size: 9pt; }
QPushButton#SpeakTransBtn:hover { background-color: $copy_trans_hover_bg; color: $copy_trans_hover_text; }
QPushButton#SpeakTransBtn:disabled { background-color: $copy_trans_off_bg; color: $copy_trans_off_text;
                                     border-color: $copy_trans_off_border; }
QPushButton#SaveBtn { background-color: $teal_bg; color: $teal; border: 1px solid $teal_border; border-radius: 4px;
                      font-family: "Segoe UI"; font-size: 8pt; font-weight: 600; padding: 0 8px; }
QPushButton#SaveBtn:hover { background-color: $teal_hover_bg; }
"""

_DIALOG = """
QDialog, QWidget#ManagerWindow { background-color: $container_bg; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel { color: $text_source; font-family: "Segoe UI"; font-size: 9pt; }
QCheckBox { color: $text_source; font-family: "Segoe UI"; font-size: 9pt; }
QListWidget { background-color: $card_bg; color: $text_source; border: 1px solid $card_border; border-radius: 6px;
              selection-background-color: $accent; selection-color: $accent_text; outline: none; }
QMenu { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px; }
QMenu::item { padding: 4px 18px; border-radius: 4px; }
QMenu::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QMenu::item:disabled { color: $text_hint; }
QPushButton:disabled { background-color: transparent; color: $text_hint; border: 1px solid $btn_border; }
QPushButton#PinBtn { padding: 5px 9px; }
QPushButton#PinBtn[active="true"] { background-color: $accent; border-color: $accent; color: $accent_text; }
QLabel#Section { color: $text_header; font-size: 8.5pt; font-weight: 600; }
QLabel#Status { color: $text_hint; font-size: 8.5pt; }
QLineEdit { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; border-radius: 5px;
            padding: 5px 8px; }
QLineEdit:focus { border-color: $input_focus; }
QComboBox { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; border-radius: 5px;
            padding: 4px 8px; font-family: "Segoe UI"; font-size: 9pt; }
QComboBox:hover, QComboBox:focus { border-color: $input_focus; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border;
                              selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QCheckBox { color: $input_text; font-family: "Segoe UI"; font-size: 9pt; spacing: 8px; }
QPushButton { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border; border-radius: 5px;
              padding: 5px 14px; }
QPushButton:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton:default { background-color: $accent; border-color: $accent; color: $accent_text; }
QPushButton:default:hover { background-color: $accent_hover; border-color: $accent_hover; }
"""


_GLOSSARY = """
QDialog { background-color: $container_bg; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel { color: $text_source; font-family: "Segoe UI"; font-size: 9pt; }
QLabel#Section { color: $text_header; font-size: 8.5pt; font-weight: 600; }
QLabel#Status { color: $text_hint; font-size: 8.5pt; }
QTableWidget { background-color: $card_bg; color: $text_source; border: 1px solid $card_border; border-radius: 6px;
               gridline-color: $divider; selection-background-color: $accent; selection-color: $accent_text;
               alternate-background-color: $card_hover_bg; }
QTableWidget::item { padding: 4px 6px; border: none; }
QTableWidget::item:selected { background-color: $accent; color: $accent_text; }
QHeaderView::section { background-color: $card_bg; color: $text_meta; border: none;
                        border-bottom: 1px solid $divider; padding: 6px 8px; font-weight: 600; }
QComboBox, QLineEdit { background-color: $input_bg; color: $input_text; border: 1px solid $input_border;
                       border-radius: 5px; padding: 5px 8px; font-family: "Segoe UI"; font-size: 9pt; }
QComboBox:hover, QComboBox:focus, QLineEdit:focus { border-color: $input_focus; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border;
                              selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QPushButton { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border; border-radius: 5px;
              padding: 5px 14px; }
QPushButton:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton:default { background-color: $accent; border-color: $accent; color: $accent_text; }
QPushButton:default:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton#DangerBtn { background-color: $danger_bg; color: $danger_text; border: 1px solid $danger_border;
                        border-radius: 5px; padding: 5px 14px; }
QPushButton#DangerBtn:hover { background-color: $danger_hover_bg; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 2px 0; }
QScrollBar::handle:vertical { background: $scrollbar; border-radius: 3px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""


def overlay_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the translation overlay window (container, header, controls)."""
    return _render(_OVERLAY, theme)


def card_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of one result card (bands, typography, copy / save buttons)."""
    return _render(_CARD, theme)


def dialog_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the settings dialog."""
    return _render(_DIALOG, theme)


def glossary_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the glossary manager dialog."""
    return _render(_GLOSSARY, theme)


def copied_qss(theme: str = DEFAULT_THEME) -> str:
    """Transient "copied" confirmation style applied to a copy button."""
    bg, fg, border = palette(theme).badges["local"]
    return (f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 4px; font-size: 8.5pt; font-weight: bold;")


def saved_qss(theme: str = DEFAULT_THEME) -> str:
    """Style of the ``+ Save`` button once the entry is stored (reuses the green "local" badge colours)."""
    bg, fg, border = palette(theme).badges["local"]
    return (f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 4px; font-family: 'Segoe UI'; font-size: 8pt; font-weight: 600; padding: 0 8px;")


assert set(THEMES) == set(THEME_NAMES), "ui.styles palettes and config.THEME_NAMES are out of sync"
