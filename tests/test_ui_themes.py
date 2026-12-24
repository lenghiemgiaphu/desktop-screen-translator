"""Theme engine (ui/styles.py is Qt-free) and the ``theme`` config key."""
import json
import tempfile
import re
import dataclasses
import unittest
from pathlib import Path

import config as cfg
from ui import styles
from ui.styles import (ACADEMIC_LIGHT, BADGE_KINDS, CONTRAST_PAIRS, STUDIO_DARK, THEMES, WCAG_AA, badge_qss,
                       card_qss, contrast_ratio, copied_qss, dialog_qss, glossary_qss, overlay_qss, palette,
                       saved_qss)

LIGHT, DARK = cfg.THEME_ACADEMIC_LIGHT, cfg.THEME_STUDIO_DARK


class ThemeConfigTests(unittest.TestCase):
    def test_default_is_academic_light(self):
        self.assertEqual(cfg.DEFAULTS["theme"], "academic_light")
        self.assertEqual(cfg.sanitize({})["theme"], "academic_light")

    def test_both_themes_are_accepted(self):
        for name in ("academic_light", "studio_dark"):
            self.assertEqual(cfg.sanitize({"theme": name})["theme"], name)

    def test_value_is_normalised(self):
        self.assertEqual(cfg.sanitize({"theme": " Studio-Dark "})["theme"], "studio_dark")
        self.assertEqual(cfg.sanitize({"theme": "ACADEMIC LIGHT"})["theme"], "academic_light")

    def test_invalid_values_fall_back_to_default(self):
        for bad in ("neon", "", None, 5, True, ["studio_dark"], {"a": 1}):
            self.assertEqual(cfg.sanitize({"theme": bad})["theme"], "academic_light", msg=repr(bad))

    def test_old_config_without_theme_loads_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"hotkey": "f9", "last_target_lang": "French"}), encoding="utf-8")
            config = cfg.Config(path)
        self.assertEqual(config.get("theme"), "academic_light")
        self.assertEqual(config.get("hotkey"), "f9")
        self.assertEqual(config.get("last_target_lang"), "French")

    def test_theme_choice_survives_a_save_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config = cfg.Config(path)
            config.update(theme="studio_dark")
            self.assertEqual(cfg.Config(path).get("theme"), "studio_dark")

    def test_unhashable_language_value_no_longer_crashes_sanitize(self):
        self.assertEqual(cfg.sanitize({"last_target_lang": ["x"]})["last_target_lang"],
                         cfg.DEFAULTS["last_target_lang"])

    def test_config_and_palettes_list_the_same_themes(self):
        self.assertEqual(set(THEMES) | {"system"}, set(cfg.THEME_NAMES))
        self.assertEqual(cfg.DEFAULT_THEME, "academic_light")


class AcademicDaylightSpecTests(unittest.TestCase):
    """The exact palette / typography requested for the default theme."""

    def test_main_container(self):
        qss = overlay_qss(LIGHT)
        self.assertIn("QWidget#MainContainer { background-color: #F8FAFC; border: 1px solid #CBD5E1; "
                      "border-radius: 14px; }", qss)

    def test_result_card_surface_and_hover(self):
        qss = card_qss(LIGHT)
        self.assertIn("QWidget#ResultCard { background-color: #FFFFFF; border: 1px solid #E2E8F0;", qss)
        self.assertIn("QWidget#ResultCard:hover { border: 1px solid #94A3B8; background-color: #F1F5F9; }", qss)

    def test_primary_accent_is_academic_navy(self):
        self.assertEqual((ACADEMIC_LIGHT.accent, ACADEMIC_LIGHT.accent_hover), ("#1E3A8A", "#1D4ED8"))
        overlay = overlay_qss(LIGHT)
        self.assertIn("QProgressBar::chunk { background-color: #1E3A8A;", overlay)
        self.assertIn('QPushButton#HeaderBtn[active="true"], QPushButton#PinBtn[active="true"] '
                      "{ background-color: #1E3A8A;", overlay)
        card = card_qss(LIGHT)
        self.assertIn("QPushButton#CopyTransBtn { background-color: #1E3A8A;", card)
        self.assertIn("QPushButton#CopyTransBtn:hover { background-color: #1D4ED8;", card)
        self.assertIn("QPushButton:default { background-color: #1E3A8A;", dialog_qss(LIGHT))

    def test_secondary_accent_is_scholarly_teal(self):
        card = card_qss(LIGHT)
        self.assertIn("QLabel#PinyinText { color: #0F766E;", card)
        self.assertRegex(card, r"QPushButton#SaveBtn \{[^}]*color: #0F766E;")

    def test_typography(self):
        card = card_qss(LIGHT)
        ui = '"Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI", "Yu Gothic UI", "Malgun Gothic"'
        self.assertIn('QLabel#SourceText { color: #475569; font-family: %s; font-size: 9pt; }' % ui, card)
        self.assertIn('QLabel#PinyinText { color: #0F766E; font-family: %s; font-size: 8.5pt; }' % ui, card)
        self.assertIn('QLabel#TransText { color: #0F172A; font-family: %s; font-size: 11.0pt; '
                      "font-weight: 600; }" % ui, card)

    def test_semantic_pastel_badges(self):
        expected = {
            "local": ("#DCFCE7", "#166534", "#86EFAC"),
            "google": ("#DBEAFE", "#1E40AF", "#93C5FD"),
            "cache": ("#EDE9FE", "#5B21B6", "#C4B5FD"),
            "error": ("#FEF3C7", "#92400E", "#FCD34D"),
            "context": ("#F1F5F9", "#334155", "#CBD5E1"),
            "history": ("#F1F5F9", "#334155", "#CBD5E1"),
        }
        for kind, (bg, fg, border) in expected.items():
            qss = badge_qss(kind, LIGHT)
            self.assertIn(f"background-color: {bg}", qss, kind)
            self.assertIn(f"color: {fg}", qss, kind)
            self.assertIn(f"border: 1px solid {border}", qss, kind)

    def test_old_dark_surface_colours_are_gone_from_the_light_theme(self):
        everything = "\n".join(f(LIGHT) for f in (overlay_qss, card_qss, dialog_qss, copied_qss, saved_qss))
        everything += "".join(badge_qss(k, LIGHT) for k in BADGE_KINDS)
        for old in ("#1D1E23", "#272930", "#353842"):
            self.assertNotIn(old, everything.upper())

    def test_structural_elements_exist(self):
        card = card_qss(LIGHT)
        for selector in ("QFrame#CardDivider", "QLabel#MetaTag", "QLabel#ErrorText", "QPushButton#CopyRawBtn"):
            self.assertIn(selector, card)
        overlay = overlay_qss(LIGHT)
        for selector in ("QPushButton#PinBtn", "QComboBox#DomainCombo", "QToolTip"):
            self.assertIn(selector, overlay)


class StylesheetGenerationTests(unittest.TestCase):
    def test_every_function_renders_for_every_theme_without_leftover_placeholders(self):
        for theme in THEMES:
            for fn in (overlay_qss, card_qss, dialog_qss, glossary_qss, copied_qss, saved_qss):
                out = fn(theme)
                self.assertTrue(out.strip(), (fn.__name__, theme))
                self.assertNotIn("$", out, (fn.__name__, theme))
            for kind in BADGE_KINDS:
                self.assertNotIn("$", badge_qss(kind, theme))

    def test_themes_produce_different_output(self):
        for fn in (overlay_qss, card_qss, dialog_qss, glossary_qss, copied_qss, saved_qss):
            self.assertNotEqual(fn(LIGHT), fn(DARK), fn.__name__)
        self.assertNotEqual(badge_qss("google", LIGHT), badge_qss("google", DARK))

    def test_glossary_qss_unknown_theme_falls_back_to_the_default(self):
        self.assertEqual(glossary_qss("nope"), glossary_qss(cfg.DEFAULT_THEME))
        self.assertEqual(glossary_qss(), glossary_qss(cfg.DEFAULT_THEME))

    def test_studio_dark_keeps_the_original_look(self):
        self.assertIn("QWidget#MainContainer { background-color: #1D1E23; border: 1px solid #3A3D47;", overlay_qss(DARK))
        self.assertIn("QWidget#ResultCard { background-color: #272930; border: 1px solid #353842;", card_qss(DARK))
        self.assertIn("background-color: #16301F; color: #4ADE80; border: 1px solid #2E5A44", badge_qss("local", DARK))

    def test_unknown_theme_falls_back_to_the_default(self):
        self.assertEqual(overlay_qss("nope"), overlay_qss(cfg.DEFAULT_THEME))
        self.assertIs(palette("nope"), THEMES[cfg.DEFAULT_THEME])
        self.assertEqual(badge_qss("google", "nope"), badge_qss("google", cfg.DEFAULT_THEME))

    def test_default_argument_is_the_default_theme(self):
        self.assertEqual(overlay_qss(), overlay_qss(cfg.DEFAULT_THEME))
        self.assertEqual(card_qss(), card_qss(cfg.DEFAULT_THEME))
        self.assertEqual(dialog_qss(), dialog_qss(cfg.DEFAULT_THEME))

    def test_unknown_badge_kind_uses_the_history_style(self):
        self.assertEqual(badge_qss("mystery", LIGHT), badge_qss("history", LIGHT))

    def test_copied_and_saved_feedback_use_the_green_badge_colours(self):
        for theme, p in THEMES.items():
            bg, fg, border = p.badges["local"]
            for fn in (copied_qss, saved_qss):
                for value in (bg, fg, border):
                    self.assertIn(value, fn(theme))

    def test_palettes_are_complete_and_immutable(self):
        for p in THEMES.values():
            tokens = p.tokens()
            self.assertTrue(all(v.startswith("#") and len(v) == 7 for k, v in tokens.items()
                                if k not in ("name", "label")), p.name)
            self.assertEqual(set(p.badges), set(BADGE_KINDS))
            with self.assertRaises(dataclasses.FrozenInstanceError):
                p.accent = "#000000"

    def test_labels_for_the_settings_dropdown(self):
        self.assertEqual(styles.THEME_LABELS, {"academic_light": "Academic Light", "studio_dark": "Studio Dark",
                                               "midnight_glass": "Midnight Glass", "sepia_paper": "Sepia Paper",
                                               "system": "System (follow Windows)"})


class WcagContrastTests(unittest.TestCase):
    def test_contrast_ratio_reference_values(self):
        self.assertAlmostEqual(contrast_ratio("#000000", "#FFFFFF"), 21.0, places=2)
        self.assertAlmostEqual(contrast_ratio("#FFFFFF", "#FFFFFF"), 1.0, places=2)
        self.assertAlmostEqual(contrast_ratio("#777777", "#FFFFFF"), 4.48, places=2)   # the classic AA boundary
        self.assertEqual(contrast_ratio("#123456", "#FEDCBA"), contrast_ratio("#FEDCBA", "#123456"))

    def test_every_text_pair_meets_wcag_aa_in_both_themes(self):
        for theme, p in THEMES.items():
            tokens = p.tokens()
            for fg, bg in CONTRAST_PAIRS:
                ratio = contrast_ratio(tokens[fg], tokens[bg])
                self.assertGreaterEqual(ratio, WCAG_AA, f"{theme}: {fg} on {bg} = {ratio:.2f}")

    def test_every_badge_meets_wcag_aa_in_both_themes(self):
        for theme, p in THEMES.items():
            for kind, (bg, fg, _border) in p.badges.items():
                ratio = contrast_ratio(fg, bg)
                self.assertGreaterEqual(ratio, WCAG_AA, f"{theme}: badge {kind} = {ratio:.2f}")

    def test_academic_light_body_text_is_comfortably_above_aa(self):
        self.assertGreaterEqual(contrast_ratio(ACADEMIC_LIGHT.text_translation, ACADEMIC_LIGHT.card_bg), 7.0)
        self.assertGreaterEqual(contrast_ratio(ACADEMIC_LIGHT.text_source, ACADEMIC_LIGHT.card_bg), 7.0)

    def test_contrast_pairs_reference_real_tokens(self):
        tokens = STUDIO_DARK.tokens()
        for fg, bg in CONTRAST_PAIRS:
            self.assertIn(fg, tokens)
            self.assertIn(bg, tokens)


class SpeakButtonStyleTests(unittest.TestCase):
    """The 🔊 buttons are styled only through the Copy-button tokens, so both themes keep their audit."""

    RULE = r"QPushButton#%s(?::hover|:disabled)? \{[^}]*\}"

    def rules(self, theme, name):
        return re.findall(self.RULE % name, card_qss(theme))

    def test_selectors_exist_for_every_state_in_both_themes(self):
        for theme in THEMES:
            for name in ("SpeakRawBtn", "SpeakTransBtn"):
                self.assertEqual(len(self.rules(theme, name)), 3, (theme, name))      # normal, hover, disabled

    def test_colours_come_only_from_palette_tokens(self):
        for theme, palette_ in THEMES.items():
            allowed = {v.upper() for v in palette_.tokens().values() if isinstance(v, str) and v.startswith("#")}
            for name in ("SpeakRawBtn", "SpeakTransBtn"):
                for rule in self.rules(theme, name):
                    for colour in re.findall(r"#[0-9A-Fa-f]{6}\b", rule):
                        self.assertIn(colour.upper(), allowed, f"{theme} {name}: {colour}")

    def test_speak_buttons_match_the_copy_buttons(self):
        for theme, palette_ in THEMES.items():
            t = palette_.tokens()
            raw = " ".join(self.rules(theme, "SpeakRawBtn"))
            trans = " ".join(self.rules(theme, "SpeakTransBtn"))
            for token in ("copy_raw_bg", "copy_raw_text", "copy_raw_border", "copy_raw_hover_bg", "copy_raw_hover_text"):
                self.assertIn(t[token], raw, (theme, token))
            for token in ("copy_trans_bg", "copy_trans_text", "copy_trans_hover_bg", "copy_trans_hover_text"):
                self.assertIn(t[token], trans, (theme, token))

    def test_every_speak_state_meets_wcag_aa_in_both_themes(self):
        pairs = (("copy_raw_text", "copy_raw_bg"), ("copy_raw_hover_text", "copy_raw_hover_bg"),
                 ("copy_trans_text", "copy_trans_bg"), ("copy_trans_hover_text", "copy_trans_hover_bg"))
        for theme, palette_ in THEMES.items():
            t = palette_.tokens()
            for fg, bg in pairs:
                self.assertGreaterEqual(contrast_ratio(t[fg], t[bg]), WCAG_AA, f"{theme}: {fg} on {bg}")

    def test_overlay_module_still_has_no_hard_coded_hex(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parent.parent / "ui" / "overlay.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"#[0-9a-fA-F]{6}\b")


if __name__ == "__main__":
    unittest.main()


class MenuButtonStyleTests(unittest.TestCase):
    """Export / Re-scan: Qt's own ::menu-indicator sat below the label (bottom right of the padding box)."""

    def test_native_menu_indicator_is_switched_off_in_every_theme(self):
        for theme in THEMES:
            qss = styles.components_qss(theme)
            self.assertRegex(qss, r"QPushButton::menu-indicator \{ image: none; width: 0px; height: 0px; \}", theme)

    def test_menu_label_keeps_the_arrow_on_the_same_line(self):
        label = styles.menu_label("Export")
        self.assertEqual(label, "Export \u25be")
        self.assertNotIn("\n", label)
        self.assertTrue(label.startswith("Export"))

    def test_arrow_glyph_has_no_hard_coded_colour(self):
        self.assertNotRegex(Path(styles.__file__).read_text(encoding="utf-8").split("MENU_ARROW")[1][:200], r"#[0-9a-fA-F]{6}")


class V3ThemeTests(unittest.TestCase):
    """Midnight Glass, Sepia Paper, System, accent derivation, design tokens and component styles."""

    def tearDown(self):
        styles.set_system_dark(False)
        styles.set_accent_override(None)

    def test_new_themes_exist_and_are_dark_or_light_as_declared(self):
        self.assertTrue(styles.MIDNIGHT_GLASS.is_dark)
        self.assertFalse(styles.SEPIA_PAPER.is_dark)
        self.assertLess(styles.MIDNIGHT_GLASS.glass_alpha, 255)

    def test_every_theme_meets_aa_for_text_pairs_badges_and_3_to_1_for_non_text(self):
        for theme, pal in THEMES.items():
            t = pal.tokens()
            for fg, bg in styles.CONTRAST_PAIRS:
                self.assertGreaterEqual(contrast_ratio(t[fg], t[bg]), WCAG_AA, f"{theme}: {fg} on {bg}")
            for fg, bg in styles.NON_TEXT_PAIRS:
                self.assertGreaterEqual(contrast_ratio(t[fg], t[bg]), styles.WCAG_NON_TEXT, f"{theme}: {fg} vs {bg}")
            for kind, (bg, fg, _border) in pal.badges.items():
                self.assertGreaterEqual(contrast_ratio(fg, bg), WCAG_AA, f"{theme}: badge {kind}")

    def test_system_theme_follows_windows_live(self):
        styles.set_system_dark(False)
        self.assertEqual(styles.resolve_theme("system"), "academic_light")
        self.assertFalse(styles.palette("system").is_dark)
        styles.set_system_dark(True)
        self.assertEqual(styles.resolve_theme("system"), "studio_dark")
        self.assertTrue(styles.theme_is_dark("system"))
        self.assertIn(styles.STUDIO_DARK.container_bg, styles.overlay_qss("system"))
        self.assertEqual(styles.resolve_theme("midnight_glass"), "midnight_glass")

    def test_accent_override_is_clamped_to_aa_for_any_colour_in_every_theme(self):
        import itertools
        candidates = ["#FFFF00", "#FFFFFF", "#000000", "#00FF00", "#FF69B4", "#0078D4", "#E81123", "#767676", "#808000"]
        for hexcol, (theme, pal) in itertools.product(candidates, THEMES.items()):
            derived = styles.derive_accent(pal, hexcol)
            t = derived.tokens()
            self.assertGreaterEqual(contrast_ratio(t["accent_text"], t["accent"]), WCAG_AA, (hexcol, theme))
            self.assertGreaterEqual(contrast_ratio(t["accent_text"], t["accent_hover"]), WCAG_AA, (hexcol, theme))
            self.assertGreaterEqual(contrast_ratio(t["toast_text"], t["toast_bg"]), WCAG_AA, (hexcol, theme))
            self.assertGreaterEqual(contrast_ratio(t["focus_ring"], t["container_bg"]), styles.WCAG_NON_TEXT, (hexcol, theme))
            self.assertGreaterEqual(contrast_ratio(t["focus_ring"], t["card_bg"]), styles.WCAG_NON_TEXT, (hexcol, theme))

    def test_accent_override_changes_the_rendered_sheets_and_can_be_cleared(self):
        before = styles.card_qss(LIGHT)
        styles.set_accent_override("#0F766E")
        self.assertNotEqual(before, styles.card_qss(LIGHT))
        self.assertNotEqual(styles.palette(LIGHT).accent, "#1E3A8A")
        styles.set_accent_override(None)
        self.assertEqual(before, styles.card_qss(LIGHT))
        styles.set_accent_override("not a colour")
        self.assertEqual(before, styles.card_qss(LIGHT))

    def test_design_token_scales(self):
        self.assertEqual(styles.SPACING, (4, 8, 12, 16, 24))
        self.assertEqual(styles.RADIUS, {"control": 6, "card": 10, "window": 14})
        self.assertEqual(sorted({styles.MOTION_MS[k] for k in ("fast", "base", "slow")}), [90, 160, 240])
        self.assertEqual(styles.MOTION_EASING["success"], "OutBack")
        self.assertEqual(styles.TYPE_PT["translation"], 11.0)
        self.assertEqual(styles.FONT_UI[0], "Segoe UI Variable")
        for cjk in ("Microsoft YaHei UI", "Yu Gothic UI", "Malgun Gothic"):
            self.assertIn(cjk, styles.design_tokens()["font_ui"])

    def test_components_and_all_qss_render_for_every_theme_and_theme_ids_without_placeholders(self):
        for theme in list(THEMES) + ["system"]:
            for fn in (styles.components_qss, styles.all_qss):
                out = fn(theme)
                self.assertNotIn("$", out, (fn.__name__, theme))
            for selector in ("LangChip", "Banner", "Toast", "PaletteBox", "StudyPrompt", "GradeGood", "KeyCapture"):
                self.assertIn(selector, styles.components_qss(theme))

    def test_components_only_use_palette_colours(self):
        for theme, pal in THEMES.items():
            allowed = {v.upper() for v in pal.tokens().values() if isinstance(v, str) and v.startswith("#")}
            for colour in re.findall(r"#[0-9A-Fa-f]{6}\b", styles.components_qss(theme)):
                self.assertIn(colour.upper(), allowed, f"{theme}: {colour}")

    def test_glass_makes_the_container_translucent_only_where_defined(self):
        self.assertIn("rgba(", styles.overlay_qss("midnight_glass", glass=True))
        self.assertNotIn("rgba(", styles.overlay_qss("midnight_glass", glass=False))
        self.assertNotIn("rgba(", styles.overlay_qss(LIGHT, glass=True))

    def test_no_widget_module_contains_a_hex_colour(self):
        from pathlib import Path
        ui_dir = Path(__file__).resolve().parent.parent / "ui"
        for path in ui_dir.glob("*.py"):
            if path.name == "styles.py":
                continue
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"[\"']#[0-9a-fA-F]{6}\b", path.name)

    def test_helpers(self):
        self.assertEqual(styles.mix("#000000", "#FFFFFF", 0.5), "#808080")
        self.assertEqual(styles.with_alpha("#102030", 128), "rgba(16, 32, 48, 128)")
        self.assertEqual(styles.readable_text_on("#000000"), "#FFFFFF")
        self.assertEqual(styles.readable_text_on("#FFFFFF"), "#0B0F1A")
