"""Token-driven theme engine shared by the overlay, result cards and the settings dialog.

Every colour lives in a :class:`Palette`; the ``*_qss(theme)`` functions only
substitute those tokens into Qt style-sheet templates, so a widget never needs a
hardcoded hex value and adding a theme means adding one palette.

Themes (all text / background pairs are WCAG AA, >= 4.5:1; see :data:`CONTRAST_PAIRS` and the unit tests):

* ``academic_light`` (default) - paper-inspired "Academic Daylight" palette.
* ``studio_dark`` - the original dark look.
* ``midnight_glass`` - deep blue-black; translucent surfaces where the OS backdrop allows it.
* ``sepia_paper`` - warm, low-glare reading theme.
* ``system`` - not a palette: resolves to light or dark following Windows (see :func:`set_system_dark`).

Design tokens (spacing / radius / elevation / motion / type scale) are exported as constants and substituted
into the style sheets as ``$r_card``, ``$font_ui`` ... A "Use Windows accent colour" override re-derives the
accent family with the contrast clamped to AA.

The module is deliberately free of any Qt import so it can be unit-tested anywhere.
"""

from dataclasses import dataclass, fields, replace
from string import Template
from typing import Dict, Mapping, Optional, Tuple

from config import (BASE_DIR, DEFAULT_THEME, THEME_ACADEMIC_LIGHT, THEME_MIDNIGHT_GLASS, THEME_NAMES, THEME_SEPIA_PAPER,
                    THEME_STUDIO_DARK, THEME_SYSTEM)

PICTURES_DIR = BASE_DIR / "ui" / "pictures"                    # the tick of a check box: a style sheet can only load it from a file

# ------------------------------------------------------------------ design tokens
SPACING = (4, 8, 12, 16, 24)                                   # 4 px grid
RADIUS = {"control": 6, "card": 10, "window": 14}
# elevation: (blur radius px, y offset px, alpha 0-255) of the drop shadow
ELEVATION = {"card": (12, 2, 28), "window": (32, 8, 64)}
MOTION_MS = {"fast": 90, "base": 160, "slow": 240, "palette": 120}
MOTION_EASING = {"enter": "OutCubic", "exit": "InCubic", "success": "OutBack"}     # QEasingCurve names
STAGGER_MS, STAGGER_MAX_CARDS = 40, 6
TYPE_PT = {"caption": 8.5, "body": 9.5, "translation": 11.0, "title": 12.0, "prompt": 20.0}
FONT_UI = ("Segoe UI Variable", "Segoe UI")
FONT_CJK = ("Microsoft YaHei UI", "Yu Gothic UI", "Malgun Gothic")
FONT_EMOJI = "Segoe UI Emoji"


def font_stack(*names: str) -> str:
    return ", ".join(f'"{n}"' for n in names)


def design_tokens() -> Dict[str, str]:
    """Non-colour tokens for style-sheet substitution."""
    return {"r_control": str(RADIUS["control"]), "r_card": str(RADIUS["card"]), "r_window": str(RADIUS["window"]),
            "font_ui": font_stack(*FONT_UI, *FONT_CJK), "font_ui_emoji": font_stack(*FONT_UI, FONT_EMOJI, *FONT_CJK),
            "font_emoji_ui": font_stack(FONT_EMOJI, *FONT_UI, *FONT_CJK),
            "fs_caption": str(TYPE_PT["caption"]), "fs_body": str(TYPE_PT["body"]),
            "fs_translation": str(TYPE_PT["translation"]), "fs_title": str(TYPE_PT["title"]),
            "fs_prompt": str(TYPE_PT["prompt"]), "sp_1": str(SPACING[0]), "sp_2": str(SPACING[1]),
            "sp_3": str(SPACING[2]), "sp_4": str(SPACING[3]), "sp_5": str(SPACING[4])}

BadgeColors = Tuple[str, str, str]          # (background, foreground, border)
MENU_ARROW = "\u25be"


def menu_label(text: str) -> str:
    """Label of a button that opens a menu: the arrow sits on the same line, inside the button."""
    return f"{text} {MENU_ARROW}"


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
    # --- v3 tokens (derived from the base tokens when a palette does not set them) -----------------
    is_dark: bool = False
    glass_alpha: int = 255                  # 255 = opaque; < 255 lets an OS backdrop (Mica) show through
    chip_bg: str = ""
    chip_text: str = ""
    chip_border: str = ""
    banner_bg: str = ""
    banner_text: str = ""
    banner_border: str = ""
    toast_bg: str = ""
    toast_text: str = ""
    highlight_bg: str = ""
    highlight_text: str = ""
    focus_ring: str = ""
    skeleton_base: str = ""
    skeleton_shine: str = ""
    shadow: str = "#000000"
    grade_again_bg: str = ""
    grade_again_text: str = ""
    grade_good_bg: str = ""
    grade_good_text: str = ""

    def __post_init__(self) -> None:
        err_bg, err_fg, err_border = self.badges["error"]
        defaults = {
            "chip_bg": self.teal_bg, "chip_text": self.teal, "chip_border": self.teal_border,
            "banner_bg": err_bg, "banner_text": err_fg, "banner_border": err_border,
            "toast_bg": self.accent, "toast_text": self.accent_text,
            "highlight_bg": self.teal_hover_bg, "highlight_text": self.text_translation,
            "focus_ring": self.input_focus, "skeleton_base": self.card_border, "skeleton_shine": self.card_hover_bg,
            "grade_again_bg": self.danger_bg, "grade_again_text": self.danger_text,
            "grade_good_bg": self.accent, "grade_good_text": self.accent_text,
        }
        for name, value in defaults.items():
            if not getattr(self, name):
                object.__setattr__(self, name, value)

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
    name=THEME_STUDIO_DARK, label="Studio Dark", is_dark=True, focus_ring="#6B8CFF",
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

MIDNIGHT_GLASS = Palette(
    name=THEME_MIDNIGHT_GLASS, label="Midnight Glass", is_dark=True, glass_alpha=232,
    container_bg="#0B1020", container_border="#2A3556",
    card_bg="#121A31", card_border="#26304F", card_hover_bg="#18223F", card_hover_border="#3D4E80",
    divider="#26304F",
    accent="#2F5FE0", accent_hover="#2650C4", accent_text="#FFFFFF",
    teal="#67E8D5", teal_bg="#0E2B33", teal_border="#1E5560", teal_hover_bg="#143A44",
    text_header="#A8B4D6", text_hint="#98A5C8", text_source="#A8B4D6", text_pinyin="#67E8D5",
    text_translation="#F3F6FF", text_meta="#98A5C8", text_warn="#FCD34D",
    input_bg="#121A31", input_text="#F3F6FF", input_border="#2A3556", input_focus="#6C8CFF",
    popup_bg="#121A31", popup_text="#E6EBFA", popup_border="#3D4E80", popup_select_bg="#223057",
    btn_bg="#121A31", btn_text="#D3DBF2", btn_border="#2A3556", btn_hover_bg="#1C2848", btn_hover_text="#FFFFFF",
    danger_bg="#2E1D2A", danger_text="#FF8A8A", danger_border="#54303F", danger_hover_bg="#3F2634",
    close_text="#A8B4D6", close_hover_bg="#DC2626", close_hover_text="#FFFFFF",
    copy_raw_bg="#18223F", copy_raw_text="#A8B4D6", copy_raw_border="#2F3C63",
    copy_raw_hover_bg="#223057", copy_raw_hover_text="#E6EBFA",
    copy_trans_bg="#2A3A6B", copy_trans_text="#E6EBFA", copy_trans_border="#3D4E80",
    copy_trans_hover_bg="#35498A", copy_trans_hover_text="#FFFFFF",
    copy_trans_off_bg="#141C33", copy_trans_off_text="#5E6A8F", copy_trans_off_border="#222B49",
    scrollbar="#33416B", progress_bg="#18223F",
    badges={
        "local": ("#12301F", "#5FE39A", "#27563C"),
        "google": ("#14264A", "#7DB2FF", "#2A4A86"),
        "cache": ("#241F4A", "#B4B8FF", "#3C3A7E"),
        "error": ("#3A2C12", "#FCD34D", "#6B5016"),
        "context": ("#182140", "#A8B4D6", "#2A3556"),
        "history": ("#182140", "#A8B4D6", "#2A3556"),
    },
)

SEPIA_PAPER = Palette(
    name=THEME_SEPIA_PAPER, label="Sepia Paper",
    container_bg="#F3EAD3", container_border="#D2C29A",
    card_bg="#FBF5E4", card_border="#E3D6B4", card_hover_bg="#F1E6CB", card_hover_border="#B89F6A",
    divider="#E3D6B4",
    accent="#6B3410", accent_hover="#55280C", accent_text="#FFFFFF",
    teal="#1F5F4F", teal_bg="#E4EEDD", teal_border="#A9C8B5", teal_hover_bg="#D3E4CB",
    text_header="#5A4A33", text_hint="#5A4A33", text_source="#5A4A33", text_pinyin="#1F5F4F",
    text_translation="#241A10", text_meta="#66553C", text_warn="#8A3B0B",
    input_bg="#FBF5E4", input_text="#241A10", input_border="#D2C29A", input_focus="#6B3410",
    popup_bg="#FBF5E4", popup_text="#241A10", popup_border="#D2C29A", popup_select_bg="#EADFC2",
    btn_bg="#FBF5E4", btn_text="#4A3B27", btn_border="#D2C29A", btn_hover_bg="#F1E6CB", btn_hover_text="#241A10",
    danger_bg="#FBEAE3", danger_text="#A12A12", danger_border="#EBC4B5", danger_hover_bg="#F6D9CD",
    close_text="#5A4A33", close_hover_bg="#B91C1C", close_hover_text="#FFFFFF",
    copy_raw_bg="#F3EAD3", copy_raw_text="#5A4A33", copy_raw_border="#D2C29A",
    copy_raw_hover_bg="#EADFC2", copy_raw_hover_text="#241A10",
    copy_trans_bg="#6B3410", copy_trans_text="#FFFFFF", copy_trans_border="#6B3410",
    copy_trans_hover_bg="#55280C", copy_trans_hover_text="#FFFFFF",
    copy_trans_off_bg="#E8DCBD", copy_trans_off_text="#9A8A68", copy_trans_off_border="#D2C29A",
    scrollbar="#CDBB8E", progress_bg="#E3D6B4",
    badges={
        "local": ("#E1EFD6", "#245C2A", "#A9D09A"),
        "google": ("#DCE8F3", "#1E4E7A", "#9DBBD8"),
        "cache": ("#E9E0F0", "#59357F", "#C3AED8"),
        "error": ("#F8E6C2", "#7A3F08", "#E3BD73"),
        "context": ("#EFE5CB", "#4A3B27", "#D2C29A"),
        "history": ("#EFE5CB", "#4A3B27", "#D2C29A"),
    },
)

THEMES: Dict[str, Palette] = {ACADEMIC_LIGHT.name: ACADEMIC_LIGHT, STUDIO_DARK.name: STUDIO_DARK,
                              MIDNIGHT_GLASS.name: MIDNIGHT_GLASS, SEPIA_PAPER.name: SEPIA_PAPER}
THEME_LABELS: Dict[str, str] = {name: p.label for name, p in THEMES.items()}
THEME_LABELS[THEME_SYSTEM] = "System (follow Windows)"

# ----------------------------------------------------- live state: system light/dark + accent override
_SYSTEM_DARK = False
_ACCENT_OVERRIDE: Optional[str] = None


def set_system_dark(is_dark: bool) -> None:
    """Told by the app (registry value + change listener) whether Windows is in dark mode."""
    global _SYSTEM_DARK
    _SYSTEM_DARK = bool(is_dark)


def set_accent_override(hex_colour: Optional[str]) -> None:
    """``"#RRGGBB"`` re-derives the accent family of every palette; ``None`` restores the palette's own accent."""
    global _ACCENT_OVERRIDE
    _ACCENT_OVERRIDE = hex_colour if hex_colour and len(hex_colour) == 7 and hex_colour.startswith("#") else None


def resolve_theme(theme: str) -> str:
    """``"system"`` -> the concrete theme for the current Windows mode; anything else is returned unchanged."""
    if theme == THEME_SYSTEM:
        return THEME_STUDIO_DARK if _SYSTEM_DARK else THEME_ACADEMIC_LIGHT
    return theme


def theme_is_dark(theme: str) -> bool:
    return palette(theme).is_dark


def palette(theme: str = DEFAULT_THEME) -> Palette:
    """The palette for ``theme`` (``system`` resolved, accent override applied); unknown -> the default theme."""
    base = THEMES.get(resolve_theme(theme), THEMES[DEFAULT_THEME])
    return derive_accent(base, _ACCENT_OVERRIDE) if _ACCENT_OVERRIDE else base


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
    # v3 components
    ("chip_text", "chip_bg"), ("banner_text", "banner_bg"), ("toast_text", "toast_bg"),
    ("highlight_text", "highlight_bg"), ("grade_again_text", "grade_again_bg"),
    ("grade_good_text", "grade_good_bg"), ("text_hint", "card_bg"), ("text_hint", "input_bg"),
    ("text_translation", "container_bg"), ("text_source", "container_bg"), ("text_meta", "container_bg"), ("text_meta", "input_bg"),
    ("btn_text", "container_bg"), ("btn_text", "card_bg"),
    ("danger_text", "container_bg"), ("danger_text", "card_bg"),
    ("text_pinyin", "container_bg"), ("input_text", "container_bg"),
)
# Non-text UI parts need 3:1 (WCAG 1.4.11): the keyboard focus ring against the surfaces it is drawn on
NON_TEXT_PAIRS: Tuple[Tuple[str, str], ...] = (("focus_ring", "container_bg"), ("focus_ring", "card_bg"),
                                               ("accent", "container_bg"), ("text_meta", "card_bg"))
WCAG_NON_TEXT = 3.0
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


def _rgb(color: str) -> Tuple[int, int, int]:
    value = color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _hex(rgb: Tuple[float, float, float]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(round(c)))) for c in rgb))


def mix(a: str, b: str, amount: float) -> str:
    """``a`` moved ``amount`` (0..1) towards ``b``."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * amount for x, y in zip(ra, rb)))      # type: ignore[arg-type]


def readable_text_on(background: str, minimum: float = WCAG_AA) -> str:
    """White or near-black, whichever reads better on ``background``."""
    white, dark = "#FFFFFF", "#0B0F1A"
    return white if contrast_ratio(white, background) >= contrast_ratio(dark, background) else dark


def with_alpha(color: str, alpha: int) -> str:
    """``#RRGGBB`` + 0..255 -> ``rgba(r, g, b, a)`` (the only place a style sheet gets a translucent colour)."""
    r, g, b = _rgb(color)
    return f"rgba({r}, {g}, {b}, {max(0, min(255, int(alpha)))})"


def derive_accent(base: "Palette", accent: str) -> "Palette":
    """Re-derive the accent family from ``accent`` (e.g. the Windows accent) keeping every pair AA.

    The colour is pushed towards black (light themes) or kept bright (dark themes) until readable text exists
    on it *and* on its hover shade; the hover shade is a step darker (light) / lighter (dark).
    """
    colour = accent
    toward = "#000000" if not base.is_dark else "#000000"
    for _ in range(40):                                   # darken until white-or-black text reaches AA on it
        text = readable_text_on(colour)
        hover = mix(colour, "#000000", 0.14) if not base.is_dark else mix(colour, "#FFFFFF", 0.12)
        if contrast_ratio(text, colour) >= WCAG_AA and contrast_ratio(readable_text_on(hover), hover) >= WCAG_AA \
                and contrast_ratio(text, hover) >= WCAG_AA:
            break
        colour = mix(colour, toward, 0.08)
    else:                                                  # pragma: no cover - cannot happen: black always works
        colour, text, hover = "#1E3A8A", "#FFFFFF", "#1D4ED8"
    focus = colour if not base.is_dark else mix(accent, "#FFFFFF", 0.35)
    target = "#000000" if not base.is_dark else "#FFFFFF"
    for _ in range(40):                                    # the focus ring must stay visible (3:1) on both surfaces
        if min(contrast_ratio(focus, base.container_bg), contrast_ratio(focus, base.card_bg)) >= WCAG_NON_TEXT:
            break
        focus = mix(focus, target, 0.12)
    return replace(base, accent=colour, accent_hover=hover, accent_text=text, input_focus=focus,
                   toast_bg=colour, toast_text=text, grade_good_bg=colour, grade_good_text=text,
                   focus_ring=focus, copy_trans_bg=colour if not base.is_dark else base.copy_trans_bg,
                   copy_trans_text=text if not base.is_dark else base.copy_trans_text,
                   copy_trans_border=colour if not base.is_dark else base.copy_trans_border,
                   copy_trans_hover_bg=hover if not base.is_dark else base.copy_trans_hover_bg,
                   copy_trans_hover_text=readable_text_on(hover) if not base.is_dark else base.copy_trans_hover_text)


# ----------------------------------------------------------------- style sheets
def _render(template: str, theme: str, glass: bool = False) -> str:
    pal = palette(theme)
    tokens = {**design_tokens(), **pal.tokens()}
    if glass and pal.glass_alpha < 255:                      # OS backdrop available: translucent container
        tokens["container_bg"] = with_alpha(pal.container_bg, pal.glass_alpha)
    return Template(template).substitute(tokens)


def badge_qss(kind: str, theme: str = DEFAULT_THEME) -> str:
    """Pill style for a source / context / history badge."""
    badges = palette(theme).badges
    bg, fg, border = badges.get(kind, badges["history"])
    return (f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 8px; padding: 1px 7px; font-family: 'Segoe UI'; font-size: 7.5pt; font-weight: 600;")


_OVERLAY = """
QWidget#MainContainer { background-color: $container_bg; border: 1px solid $container_border; border-radius: ${r_window}px; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel#HeaderTitle { color: $text_header; font-family: $font_ui; font-size: 8.5pt; font-weight: 600; }
QLabel#Hint { color: $text_hint; font-family: $font_ui; font-size: 9pt; padding: 8px 2px; }
QLabel#ErrorHint { color: $text_warn; font-family: $font_ui; font-size: 9pt; padding: 8px 2px; }
QComboBox { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; border-radius: 5px;
            padding: 3px 8px; font-family: $font_ui; font-size: 9pt; min-width: 160px; }
QComboBox:hover, QComboBox:focus { border-color: $input_focus; }
QComboBox#LangCombo { background-color: transparent; border: 1px solid transparent; font-weight: 600; min-width: 0;
                      padding: 3px 4px; }
QComboBox#LangCombo::drop-down { width: 0; }
QComboBox#LangCombo:hover, QComboBox#LangCombo:focus { background-color: $input_bg; border-color: $input_border; }
QComboBox QLineEdit { background: transparent; color: $input_text; border: none; selection-background-color: $accent;
                      selection-color: $accent_text; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border;
                              selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QLineEdit#HistorySearch { background-color: $input_bg; color: $input_text; border: 1px solid $input_border;
                          border-radius: 5px; padding: 5px 9px; font-family: $font_ui; font-size: 9pt; }
QLineEdit#HistorySearch:focus { border-color: $input_focus; }
QPushButton#HeaderBtn, QPushButton#PinBtn { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border;
                        border-radius: 5px; padding: 3px 9px; font-family: $font_ui_emoji; font-size: 8.5pt;
                        font-weight: 600; }
QPushButton#PinBtn, QPushButton#GhostBtn { background-color: transparent; border: 1px solid transparent; padding: 0; }
QPushButton#GhostBtn { color: $btn_text; border-radius: 5px; }
QPushButton#GhostBtn:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#FooterBtn, QPushButton#ContextBtn { background-color: transparent; color: $btn_text; border: 1px solid transparent;
                        border-radius: 5px; padding: 0 7px; font-family: $font_ui; font-size: 8.5pt; font-weight: 600; }
QPushButton#ContextBtn { color: $text_meta; font-weight: 400; text-align: left; padding: 0 4px; }
QPushButton#FooterBtn:hover, QPushButton#ContextBtn:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#FooterBtn:disabled { color: $text_hint; }
QFrame#Divider { background-color: $divider; border: none; min-height: 1px; max-height: 1px; }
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
QPushButton#SaveAllBtn { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border; border-radius: 5px;
                         padding: 0 10px; font-family: $font_ui; font-size: 8.5pt; font-weight: 600; }
QPushButton#SaveAllBtn:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#SaveAllBtn:disabled { background-color: transparent; color: $text_hint; border: 1px solid $btn_border; }
QLabel#StatusLine { color: $text_hint; font-family: $font_ui; font-size: 8pt; padding: 0 2px; }
QLabel#StatusLine[kind="error"] { color: $text_warn; }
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
QWidget#ResultCard { background-color: $card_bg; border: 1px solid $card_border; border-radius: ${r_card}px; }
QWidget#ResultCard:hover { border: 1px solid $card_hover_border; background-color: $card_hover_bg; }
QWidget#ResultCard QLabel { background: transparent; }
QPushButton#RowBtn { background-color: transparent; color: $text_meta; border: 1px solid transparent; border-radius: ${r_control}px;
                     padding: 0; }
QPushButton#RowBtn:hover { background-color: $copy_raw_hover_bg; color: $copy_raw_hover_text; }
QWidget#ResultCard[active="false"] { background-color: transparent; border-color: transparent; }
QWidget#ResultCard[selected="true"] { border: 1px solid $accent; }
QWidget#ResultCard QPushButton[idle="true"] { color: transparent; background-color: transparent; border-color: transparent; }
QLabel#MetaTag { color: $text_meta; font-family: $font_ui; font-size: 8pt; }
QLabel#SourceTag { color: $text_meta; font-family: $font_ui; font-size: 8pt; }
QLabel#SourceTag[kind="local"] { color: $text_pinyin; }
QLabel#SourceText { color: $text_source; font-family: $font_ui; font-size: 9pt; }
QLabel#PinyinText { color: $text_pinyin; font-family: $font_ui; font-size: 8.5pt; }
QLabel#TransText { color: $text_translation; font-family: $font_ui; font-size: ${fs_translation}pt; font-weight: 600; }
QLabel#ErrorText { color: $text_warn; font-family: $font_ui; font-size: 9pt; font-weight: 600; }
QPushButton#CopyTransBtn { background-color: $copy_trans_bg; color: $copy_trans_text; border: 1px solid $copy_trans_border;
                           border-radius: 5px; font-family: $font_ui; font-size: 8pt; font-weight: 600; padding: 0 7px; }
QPushButton#CopyTransBtn[iconOnly="true"] { padding: 0; }
QPushButton#CopyTransBtn:hover { background-color: $copy_trans_hover_bg; color: $copy_trans_hover_text; }
QPushButton#CopyTransBtn:disabled { background-color: $copy_trans_off_bg; color: $copy_trans_off_text;
                                    border-color: $copy_trans_off_border; }
QPushButton#SaveBtn { background-color: $teal_bg; color: $teal; border: 1px solid $teal_border; border-radius: 4px;
                      font-family: $font_ui; font-size: 8pt; font-weight: 600; padding: 0 8px; }
QPushButton#SaveBtn:hover { background-color: $teal_hover_bg; }
"""

_DIALOG = """
QDialog, QWidget#ManagerWindow { background-color: $container_bg; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel { color: $text_source; font-family: $font_ui; font-size: 9pt; }
QCheckBox { color: $text_source; font-family: $font_ui; font-size: 9pt; }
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
            padding: 4px 8px; font-family: $font_ui; font-size: 9pt; }
QComboBox:hover, QComboBox:focus { border-color: $input_focus; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border;
                              selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QCheckBox { color: $input_text; font-family: $font_ui; font-size: 9pt; spacing: 8px; }
QPushButton { background-color: $btn_bg; color: $btn_text; border: 1px solid $btn_border; border-radius: 5px;
              padding: 5px 14px; }
QPushButton:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton:default { background-color: $accent; border-color: $accent; color: $accent_text; }
QPushButton:default:hover { background-color: $accent_hover; border-color: $accent_hover; }
"""


_GLOSSARY = """
QDialog { background-color: $container_bg; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
QLabel { color: $text_source; font-family: $font_ui; font-size: 9pt; }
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
                       border-radius: 5px; padding: 5px 8px; font-family: $font_ui; font-size: 9pt; }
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


def overlay_qss(theme: str = DEFAULT_THEME, glass: bool = False) -> str:
    """Style sheet of the translation overlay window (container, header, controls).

    ``glass=True`` makes the container translucent for themes that define ``glass_alpha`` (used only when
    the OS backdrop was actually enabled; otherwise the solid token background is kept)."""
    return _render(_OVERLAY, theme, glass)


def card_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of one result card (bands, typography, copy / save buttons)."""
    return _render(_CARD, theme)


def dialog_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the settings dialog."""
    return _render(_DIALOG, theme)


def glossary_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the glossary manager dialog."""
    return _render(_GLOSSARY, theme)


_COMPONENTS = """
QLabel#LangChip { background-color: $chip_bg; color: $chip_text; border: 1px solid $chip_border; border-radius: 9px;
                  padding: 1px 8px; font-family: $font_ui; font-size: ${fs_caption}pt; font-weight: 600; }
QLabel#LangChip[unknown="true"] { background-color: $banner_bg; color: $banner_text; border-color: $banner_border; }
QLabel#Banner { background-color: $banner_bg; color: $banner_text; border: 1px solid $banner_border;
                border-radius: ${r_control}px; padding: 6px 10px; font-family: $font_ui; font-size: ${fs_caption}pt; }
QLabel#Toast { background-color: $toast_bg; color: $toast_text; border-radius: ${r_control}px; padding: 6px 12px;
               font-family: $font_ui; font-size: ${fs_caption}pt; font-weight: 600; }
QLabel#Toast[kind="error"] { background-color: $banner_bg; color: $banner_text; border: 1px solid $banner_border; }
QFrame#WatchCard, QFrame#GuideCard { background-color: $popup_bg; border: 1px solid $popup_border; border-radius: ${r_card}px; }
QLabel#WatchText, QLabel#GuideText { background-color: transparent; color: $popup_text; font-family: $font_ui; }
QLabel#WatchState, QLabel#GuideState { background-color: transparent; color: $text_meta; font-family: $font_ui; font-size: ${fs_caption}pt; }
QLabel#WatchText { font-weight: 600; }
QFrame#WatchLine { background-color: $divider; border: none; }
QLabel#StateDot { background-color: $teal; border-radius: 4px; }
QLabel#StateDot[kind="waiting"] { background-color: $text_warn; }
QPushButton#CardBtn { background-color: transparent; color: $btn_text; border: 1px solid transparent; border-radius: ${r_control}px;
                      padding: 0 7px; font-size: ${fs_caption}pt; font-weight: 600; }
QPushButton#CardBtn:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#CardBtn:checked { color: $teal; border-color: $teal; }
QPushButton#CardBtn:disabled { color: $text_meta; }
QPushButton#GuideNext { background-color: $accent; color: $accent_text; border: none; border-radius: ${r_control}px;
                        padding: 0 16px; font-size: ${fs_caption}pt; font-weight: 600; }
QPushButton#GuideNext:hover { background-color: $accent_hover; }
QPushButton#GuideNext:disabled { background-color: $divider; color: $text_meta; }
QLabel#GuideText { font-weight: 600; }
QLabel#StepDot { background-color: $divider; border-radius: 3px; }
QLabel#StepDot[done="true"] { background-color: $btn_text; }
QLabel#TermHighlight { background-color: $highlight_bg; color: $highlight_text; border-radius: 3px; }
QFrame#PaletteBox { background-color: $popup_bg; border: 1px solid $popup_border; border-radius: ${r_card}px; }
QLineEdit#PaletteInput { background-color: transparent; color: $popup_text; border: none; border-bottom: 1px solid $divider;
                         padding: 10px 12px; font-family: $font_ui; font-size: ${fs_title}pt; }
QListWidget#PaletteList { background-color: transparent; color: $popup_text; border: none; outline: none;
                          font-family: $font_ui; font-size: ${fs_body}pt; }
QListWidget#PaletteList::item { padding: 7px 12px; border-radius: ${r_control}px; }
QListWidget#PaletteList::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QLabel#PaletteHint { color: $text_hint; font-family: $font_ui; font-size: ${fs_caption}pt; padding: 6px 12px; }
QFrame#DetailPanel { background-color: $card_bg; border: 1px solid $card_border; border-radius: ${r_card}px; }
QLabel#DetailTitle { color: $text_translation; font-family: $font_ui; font-size: ${fs_title}pt; font-weight: 600; }
QLabel#DetailMeta { color: $text_meta; font-family: $font_ui; font-size: ${fs_caption}pt; }
QWidget#StudyCard { background-color: $card_bg; border: 1px solid $card_border; border-radius: ${r_window}px; }
QLabel#StudyPrompt { color: $text_translation; font-family: $font_ui; font-size: ${fs_prompt}pt; font-weight: 600; }
QLabel#StudyAnswer { color: $text_pinyin; font-family: $font_ui; font-size: ${fs_title}pt; }
QLabel#StudyHint { color: $text_hint; font-family: $font_ui; font-size: ${fs_body}pt; }
QPushButton#GradeAgain { background-color: $grade_again_bg; color: $grade_again_text; border: 1px solid $danger_border;
                         border-radius: ${r_control}px; padding: 8px 16px; font-weight: 600; }
QPushButton#GradeHard { background-color: $banner_bg; color: $banner_text; border: 1px solid $banner_border;
                        border-radius: ${r_control}px; padding: 8px 16px; font-weight: 600; }
QPushButton#GradeGood { background-color: $grade_good_bg; color: $grade_good_text; border: 1px solid $grade_good_bg;
                        border-radius: ${r_control}px; padding: 8px 16px; font-weight: 600; }
QPushButton#GradeEasy { background-color: $chip_bg; color: $chip_text; border: 1px solid $chip_border;
                        border-radius: ${r_control}px; padding: 8px 16px; font-weight: 600; }
QLineEdit#KeyCapture { background-color: $input_bg; color: $input_text; border: 1px solid $input_border;
                       border-radius: ${r_control}px; padding: 5px 8px; font-family: $font_ui; }
QLineEdit#KeyCapture[filled="true"] { border-bottom-width: 3px; padding-bottom: 3px; font-weight: 600; }
QLineEdit#KeyCapture[conflict="true"] { border-color: $danger_text; }
QLabel#ConflictText { color: $danger_text; font-family: $font_ui; font-size: ${fs_caption}pt; }
QListWidget#NavList { background-color: transparent; color: $text_source; border: none; outline: none;
                      font-family: $font_ui; font-size: ${fs_body}pt; }
QListWidget#NavList::item { padding: 8px 12px; border-radius: ${r_control}px; }
QListWidget#NavList::item:selected { background-color: $accent; color: $accent_text; }
QToolBar#ManagerToolbar { background-color: transparent; border: none; spacing: 6px; }
QPushButton:focus, QToolButton:focus, QComboBox:focus, QLineEdit:focus { border: 1px solid $focus_ring; }
/* A QPushButton with a menu: Qt draws its own ::menu-indicator at "bottom right" of the padding box, i.e. below the label and over
   the border. The arrow is part of the label instead (menu_label()), so it follows the button's text colour in every theme. */
QPushButton::menu-indicator { image: none; width: 0px; height: 0px; }
"""


def components_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the v3 components (chips, banner, toast, palette, study cards, key capture ...)."""
    return _render(_COMPONENTS, theme)


_CAPTURE_BAR = """
QFrame#CaptureBar { background-color: $popup_bg; border: 1px solid $popup_border; border-radius: ${r_window}px; }
QFrame#BarLine { background-color: $input_border; border: none; }
QToolButton#ModeBtn { background-color: transparent; color: $popup_text; border: 1px solid transparent; border-radius: 8px;
                      padding: 5px 10px; font-family: $font_ui; font-size: 8.5pt; font-weight: 600; }
QToolButton#ModeBtn:hover { background-color: $popup_select_bg; }
QToolButton#ModeBtn:checked { background-color: $popup_select_bg; border-color: $accent; }
QPushButton#BarBtn { background-color: transparent; color: $popup_text; border: 1px solid transparent; border-radius: 8px;
                     padding: 0 10px; font-family: $font_ui; font-size: 9pt; font-weight: 600; }
QPushButton#BarBtn[iconOnly="true"] { padding: 0; }
QPushButton#BarBtn:hover { background-color: $popup_select_bg; }
QFrame#CaptureHint { background-color: $toast_bg; border-radius: 8px; }
QFrame#CaptureHint QLabel { background-color: transparent; color: $toast_text; font-family: $font_ui; font-size: 9pt; }
QFrame#CaptureHint QLabel#KeyCap { border: 1px solid $toast_text; border-bottom-width: 2px; border-radius: 4px; padding: 0 5px;
                                   font-size: 8pt; font-weight: 600; }
QMenu { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px; }
QMenu::item { padding: 5px 22px; border-radius: 4px; }
QMenu::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QToolTip { background-color: $popup_bg; color: $popup_text; border: 1px solid $popup_border; padding: 3px 6px; }
"""


def capture_bar_qss(theme: str = DEFAULT_THEME) -> str:
    """Style sheet of the bar and the hint shown over the frozen screenshot."""
    return _render(_CAPTURE_BAR, theme)


# The windows (settings, history, glossary, welcome guide): the look of the capture bar and the result window. These rules
# come last in all_qss(), so they win over the older rules of the same widgets.
_WINDOWS = """
QScrollArea#Page, QWidget#PageBody, QWidget#Plain { background-color: transparent; border: none; }
QFrame#Line { background-color: $divider; border: none; }
QLabel#PageTitle { color: $text_translation; font-size: 14pt; font-weight: 600; }
QLabel#GroupTitle { color: $text_header; font-size: ${fs_body}pt; font-weight: 600; }
QFrame#Group { background-color: $card_bg; border: 1px solid $card_border; border-radius: ${r_card}px; }
QWidget#SettingRow { background-color: transparent; }
QFrame#RowLine { background-color: $divider; border: none; }
QLabel#RowTitle { color: $text_translation; font-size: ${fs_body}pt; }
QLabel#RowHint { color: $text_meta; font-size: ${fs_caption}pt; }
QLabel#RowTitle:disabled, QLabel#RowHint:disabled { color: $text_meta; }
QLabel#Empty { color: $text_hint; font-size: ${fs_body}pt; }
QLabel#Notice { background-color: $banner_bg; color: $banner_text; border: 1px solid $banner_border;
                border-radius: ${r_control}px; padding: 7px 10px; font-size: ${fs_caption}pt; }
QFrame#SearchBox { background-color: $input_bg; border: 1px solid $input_border; border-radius: ${r_control}px; }
QFrame#SearchBox[focused="true"] { border-color: $focus_ring; }
QFrame#SearchBox QLineEdit, QFrame#SearchBox QLineEdit:focus { background: transparent; border: none; padding: 5px 2px; }
QComboBox, QLineEdit, QSpinBox, QLineEdit#KeyCapture { border-radius: ${r_control}px; padding: 5px 9px; }
QComboBox { padding-right: 26px; }
QSpinBox { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; padding-right: 24px;
           font-family: $font_ui; font-size: 9pt; }
QSpinBox::up-button, QSpinBox::down-button { width: 22px; border: none; background: transparent; }
QSpinBox::up-arrow, QSpinBox::down-arrow { image: none; width: 0; height: 0; }
QSpinBox:focus, QPlainTextEdit:focus { border-color: $focus_ring; }
QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled { background-color: transparent; color: $text_hint; }
QPlainTextEdit { background-color: $input_bg; color: $input_text; border: 1px solid $input_border; border-radius: ${r_control}px;
                 padding: 4px 6px; font-family: $font_ui; font-size: 9pt; selection-background-color: $accent; selection-color: $accent_text; }
QPushButton { border-radius: ${r_control}px; }
QPushButton#Primary { background-color: $accent; border-color: $accent; color: $accent_text; font-weight: 600; }
QPushButton#Primary:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton#Primary:disabled { background-color: $divider; border-color: $divider; color: $text_meta; }
QPushButton#Flat { background-color: transparent; border: 1px solid transparent; padding: 5px 9px; font-weight: 600; }
QPushButton#Flat[quiet="true"] { color: $text_meta; font-weight: 400; }
QPushButton#Flat[iconOnly="true"], QPushButton#PinBtn[iconOnly="true"] { padding: 0; }
QPushButton#Flat:hover { background-color: $btn_hover_bg; color: $btn_hover_text; }
QPushButton#Flat:disabled { color: $text_meta; border-color: transparent; }
QPushButton#Flat[danger="true"] { color: $danger_text; }
QPushButton#Flat[danger="true"]:hover { background-color: $danger_hover_bg; }
QPushButton#Flat[danger="true"]:disabled { color: $text_meta; }
QPushButton#PinBtn { background-color: transparent; border: 1px solid transparent; }
QPushButton#PinBtn:hover { background-color: $btn_hover_bg; }
QPushButton#PinBtn[active="true"] { background-color: $accent; border-color: $accent; }
QPushButton#FilterChip { background-color: transparent; color: $btn_text; border: 1px solid $btn_border; border-radius: 11px;
                         padding: 4px 12px; font-size: ${fs_caption}pt; }
QPushButton#FilterChip:hover { background-color: $btn_hover_bg; }
QPushButton#FilterChip:checked { background-color: $popup_select_bg; color: $popup_text; border-color: $focus_ring; font-weight: 600; }
QPushButton#Flat:focus, QPushButton#PinBtn:focus, QPushButton#Primary:focus, QPushButton#FilterChip:focus { border: 1px solid $focus_ring; }
QListWidget { border-radius: ${r_control}px; font-family: $font_ui; font-size: 9pt; }
QListWidget::item { padding: 5px 6px; border: 1px solid transparent; border-radius: ${r_control}px; }
QListWidget::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QListWidget#NavList::item { padding: 8px 10px; border: 1px solid transparent; margin: 1px 0; }
QListWidget#NavList::item:hover { background-color: $btn_hover_bg; }
QListWidget#NavList::item:selected { background-color: $popup_select_bg; color: $popup_text; border: 1px solid $focus_ring; }
QListWidget#HistoryList { background-color: transparent; border: none; }
QTableWidget { border-radius: ${r_card}px; color: $text_translation; gridline-color: transparent; alternate-background-color: $card_bg;
               selection-background-color: $popup_select_bg; selection-color: $popup_text; outline: none; }
QTableWidget::item { padding: 4px 8px; border-bottom: 1px solid $divider; }
QTableWidget::item:selected { background-color: $popup_select_bg; color: $popup_text; }
QHeaderView { background-color: transparent; border: none; }
QHeaderView::section { background-color: transparent; font-family: $font_ui; font-size: ${fs_caption}pt; }
QTableCornerButton::section { background-color: $card_bg; border: none; }
QSplitter::handle { background-color: transparent; }
QWidget#StudyWindow { background-color: $container_bg; }
QTabWidget::pane { background-color: transparent; border: none; border-top: 1px solid $divider; }
QTabBar { background-color: transparent; }
QTabBar::tab { background-color: transparent; color: $text_meta; border: none; border-bottom: 2px solid transparent; padding: 7px 14px;
               font-family: $font_ui; font-size: 9pt; }
QTabBar::tab:hover { color: $text_translation; }
QTabBar::tab:selected { color: $text_translation; border-bottom: 2px solid $focus_ring; }
QSlider::groove:horizontal { background-color: $progress_bg; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background-color: $focus_ring; height: 4px; border-radius: 2px; }
QSlider::handle:horizontal { background-color: $card_bg; border: 2px solid $focus_ring; width: 12px; height: 12px; margin: -6px 0; border-radius: 8px; }
QSlider::handle:horizontal:focus { background-color: $focus_ring; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: $scrollbar; border-radius: 3px; min-height: 24px; min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolButton#ThemeTile { background-color: transparent; color: $text_translation; border: 1px solid transparent; border-radius: ${r_card}px;
                        padding: 6px; font-family: $font_ui; font-size: ${fs_caption}pt; }
QToolButton#ThemeTile:hover { background-color: $btn_hover_bg; }
QToolButton#ThemeTile:checked { background-color: $popup_select_bg; border: 1px solid $focus_ring; }
QToolButton#ThemeTile:focus { border: 1px solid $focus_ring; }
QCheckBox::indicator, QListWidget::indicator, QTableWidget::indicator { width: 14px; height: 14px; border: 1px solid $text_meta; border-radius: 4px;
                                                                        background-color: transparent; }
QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableWidget::indicator:checked { background-color: $accent; border-color: $focus_ring;
                                                                                                image: url("$check_picture"); }
QCheckBox::indicator:focus { border-color: $focus_ring; }
QCheckBox::indicator:disabled { border-color: $copy_trans_off_text; }
"""


def windows_qss(theme: str = DEFAULT_THEME) -> str:
    """Rules shared by the settings, history, glossary and welcome windows."""
    white = palette(theme).accent_text.upper() == "#FFFFFF"
    picture = (PICTURES_DIR / ("check_white.png" if white else "check_black.png")).as_posix()
    return _render(_WINDOWS.replace("$check_picture", picture.replace("$", "$$")), theme)


def all_qss(theme: str = DEFAULT_THEME) -> str:
    """Everything a top-level window needs: dialog + manager + component + window rules."""
    return dialog_qss(theme) + glossary_qss(theme) + components_qss(theme) + windows_qss(theme)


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


assert set(THEMES) | {THEME_SYSTEM} == set(THEME_NAMES), "ui.styles palettes and config.THEME_NAMES are out of sync"
