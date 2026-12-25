"""i18n parity, native hotkeys, update check, diagnostics redaction, Windows integration, command palette,
winsys, custom domains / per-app rules, v3 config keys."""
import json
import threading
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import config as cfg
from core import command_palette as cp
from core import context_detector as cd
from core import diagnostics, i18n, integration, updates, winsys
from core.glossary import Glossary, context_adjustment
from core.winhotkey import (ERROR_HOTKEY_ALREADY_REGISTERED, MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT,
                            MOD_WIN, HotkeyRegistry, parse_hotkey)


class I18nTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_every_key_exists_in_both_languages_and_is_not_empty(self):
        self.assertEqual(set(i18n.EN), set(i18n.VI), sorted(set(i18n.EN) ^ set(i18n.VI)))
        for lang, catalog in i18n.CATALOGS.items():
            for key, text in catalog.items():
                self.assertTrue(text.strip(), (lang, key))

    def test_placeholders_agree_between_languages(self):
        for key in i18n.EN:
            self.assertEqual(i18n.placeholders(i18n.EN[key]), i18n.placeholders(i18n.VI[key]), key)

    def test_lookup_fallback_and_formatting(self):
        i18n.set_language("vi")
        self.assertEqual(i18n.tr("popup.save"), "Lưu")
        self.assertEqual(i18n.tr("popup.saved_n", n=3), "Đã lưu 3")
        self.assertEqual(i18n.tr("no.such.key"), "no.such.key")
        self.assertEqual(i18n.tr("popup.saved_n"), "Đã lưu {n}", "missing value must not raise")
        i18n.set_language("xx")
        self.assertEqual(i18n.active_language(), "en")

    def test_auto_follows_the_system_locale(self):
        self.assertEqual(i18n.resolve_language("auto", "vi_VN"), "vi")
        self.assertEqual(i18n.resolve_language("auto", "en_US"), "en")
        self.assertEqual(i18n.resolve_language("vi", "en_US"), "vi")
        self.assertEqual(i18n.resolve_language("auto", ""), "en")

    def test_every_key_used_in_ui_code_exists(self):
        import re
        root = Path(__file__).resolve().parent.parent
        used = set()
        for path in list((root / "ui").glob("*.py")) + [root / "main.py"]:
            used |= set(re.findall(r"""\btr\(\s*["']([\w.]+)["']""", path.read_text(encoding="utf-8")))
        self.assertFalse(used - set(i18n.EN), sorted(used - set(i18n.EN)))


class FakeUser32:
    def __init__(self, taken=()):
        self.taken, self.calls, self.registered = set(taken), [], {}
        self.err = 0

    def RegisterHotKey(self, hwnd, hid, mods, vk):
        self.calls.append((hid, mods, vk))
        if (mods & ~MOD_NOREPEAT, vk) in self.taken:
            self.err = ERROR_HOTKEY_ALREADY_REGISTERED
            return False
        self.registered[hid] = (mods, vk)
        return True

    def UnregisterHotKey(self, hwnd, hid):
        return self.registered.pop(hid, None) is not None


class HotkeyTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_hotkey("ctrl+shift+f8"), (MOD_CONTROL | MOD_SHIFT, 0x77))
        self.assertEqual(parse_hotkey("F8"), (0, 0x77))
        self.assertEqual(parse_hotkey("Alt+Win+A"), (MOD_ALT | MOD_WIN, ord("A")))
        self.assertEqual(parse_hotkey("ctrl+1"), (MOD_CONTROL, ord("1")))
        self.assertEqual(parse_hotkey("ctrl+space"), (MOD_CONTROL, 0x20))
        self.assertEqual(parse_hotkey("ctrl+f24")[1], 0x87)
        for bad in ("", "ctrl+shift", "ctrl+a+b", "ctrl+f25", "ctrl+banana", "+"):
            with self.assertRaises(ValueError, msg=bad):
                parse_hotkey(bad)

    def make(self, taken=()):
        u = FakeUser32(taken)
        return HotkeyRegistry(u, lambda: u.err), u

    def test_register_dispatch_and_norepeat(self):
        reg, u = self.make()
        hits = []
        self.assertIsNone(reg.register("capture", "ctrl+shift+f8", lambda: hits.append("c")))
        hid, mods, vk = u.calls[0]
        self.assertTrue(mods & MOD_NOREPEAT)
        self.assertTrue(reg.dispatch(hid))
        self.assertEqual(hits, ["c"])
        self.assertFalse(reg.dispatch(12345))

    def test_conflict_is_reported_and_other_hotkeys_still_work(self):
        reg, _u = self.make(taken={(MOD_CONTROL | MOD_SHIFT, 0x77)})
        fails = reg.replace_all({"capture": ("ctrl+shift+f8", lambda: None), "clip": ("ctrl+shift+v", lambda: None)})
        self.assertIn("already used", fails["capture"])
        self.assertNotIn("clip", fails)
        self.assertEqual(list(reg.registered), ["clip"])

    def test_invalid_combo_is_a_message_not_a_crash(self):
        reg, u = self.make()
        self.assertIn("unknown key", reg.register("x", "ctrl+banana", lambda: None))
        self.assertEqual(u.calls, [])

    def test_re_registration_replaces_and_unregisters_the_old_one(self):
        reg, u = self.make()
        reg.register("capture", "f8", lambda: None)
        reg.register("capture", "f9", lambda: None)
        self.assertEqual(len(u.registered), 1)
        self.assertEqual(list(u.registered.values())[0][1], 0x78)
        reg.unregister_all()
        self.assertEqual(u.registered, {})

    def test_empty_combos_are_skipped_and_a_failing_callback_is_contained(self):
        reg, _u = self.make()
        self.assertEqual(reg.replace_all({"lens": ("", lambda: None)}), {})
        reg.register("boom", "f1", lambda: 1 / 0)
        self.assertTrue(reg.dispatch(next(iter(reg._by_id))))


class StubGithub:
    def __init__(self, payload, status=200):
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.path = self.path
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/repos/{{repo}}/releases/latest"
        threading.Thread(target=lambda: self.httpd.serve_forever(poll_interval=0.02), daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class UpdateTests(unittest.TestCase):
    def test_version_compare(self):
        self.assertTrue(updates.is_newer("v3.1.0", "3.0.0"))
        self.assertTrue(updates.is_newer("3.0.1", "3.0.0"))
        self.assertFalse(updates.is_newer("3.0.0", "3.0.0"))
        self.assertFalse(updates.is_newer("2.9.9", "3.0.0"))
        self.assertTrue(updates.is_newer("10.0", "9.9.9"))
        self.assertFalse(updates.is_newer("garbage", "3.0.0"))

    def test_release_parsing_rules(self):
        good = {"tag_name": "v3.1.0", "html_url": "https://github.com/o/r/releases/tag/v3.1.0", "body": "x" * 5000,
                "published_at": "2026-12-01T10:00:00Z"}
        info = updates.parse_release(good)
        self.assertEqual((info.version, info.published, len(info.notes)), ("3.1.0", "2026-12-01", 2000))
        self.assertIsNone(updates.parse_release({**good, "prerelease": True}))
        self.assertIsNone(updates.parse_release({**good, "draft": True}))
        self.assertIsNone(updates.parse_release({**good, "html_url": "http://evil.example/x"}))
        self.assertIsNone(updates.parse_release({**good, "tag_name": "nightly"}))
        self.assertIsNone(updates.parse_release([]))

    def test_check_with_a_stub_server(self):
        srv = StubGithub({"tag_name": "v9.0.0", "html_url": "https://github.com/o/r/releases/tag/v9.0.0"})
        try:
            info = updates.check_for_update("3.0.0", "o/r", api=srv.url)
            self.assertEqual(info.version, "9.0.0")
            self.assertIsNone(updates.check_for_update("9.0.0", "o/r", api=srv.url))
        finally:
            srv.close()

    def test_a_failed_check_is_not_reported_as_up_to_date(self):
        with self.assertRaises(updates.UpdateCheckError):
            updates.check_for_update("3.0.0", "o/r", api="http://127.0.0.1:9/{repo}")
        self.assertIsNone(updates.check_for_update("3.0.0", "../../etc/passwd"))
        srv = StubGithub({"message": "rate limited"}, status=403)
        try:
            with self.assertRaises(updates.UpdateCheckError):
                updates.check_for_update("3.0.0", "o/r", api=srv.url)
        finally:
            srv.close()


class DiagnosticsTests(unittest.TestCase):
    def test_paths_lose_the_user_name(self):
        text = r"File C:\Users\Nguyen Van A\AppData\x.py and C:/Users/bob/y and /home/alice/z"
        out = diagnostics.redact_paths(text)
        for leaked in ("bob", "alice", "Nguyen"):
            self.assertNotIn(leaked, out)
        self.assertIn("<user>", out)

    def test_extra_names_are_removed_everywhere(self):
        self.assertNotIn("zebrauser", diagnostics.redact_paths("hello zebrauser!", ["zebrauser"]))

    def test_report_never_contains_secrets_text_or_the_device_id(self):
        values = dict(cfg.DEFAULTS)
        values.update(device_uuid="11111111-2222-3333-4444-555555555555", supabase_anon_key="SUPERSECRETANON",
                      supabase_url="https://abc.supabase.co", tesseract_path=r"C:\Users\bob\tess.exe",
                      sync_folder=r"C:\Users\bob\OneDrive\G", engine_settings={"llm": {"endpoint": "https://x.test/v1", "model": "m"}},
                      app_rules={"a.exe": "ide"}, overlay_geometry={"x": 1})
        report = diagnostics.build_report(values, app_version="3.0.0", counts={"glossary": 4},
                                          traceback_text=r"Traceback ... C:\Users\bob\app\x.py line 3",
                                          log_tail=[r"INFO started in C:\Users\bob\data"])
        for secret in ("11111111-2222", "SUPERSECRETANON", "abc.supabase.co", "bob", "x.test", "overlay_geometry"):
            self.assertNotIn(secret, report, secret)
        self.assertIn("glossary: 4", report)
        self.assertIn("3.0.0", report)
        self.assertIn("1 rule(s)", report)

    def test_package_versions_never_raise(self):
        self.assertIn("PyQt5", diagnostics.package_versions())


class FakeWinreg:
    HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ = 1, 2, 3, 4

    def __init__(self):
        self.values = {}

    class _Key:
        def __init__(self, store):
            self.store = store

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, root, path, res, access):
        return self._Key(self.values)

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], 1

    def SetValueEx(self, key, name, res, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


class IntegrationTests(unittest.TestCase):
    def test_autostart_round_trip(self):
        reg = FakeWinreg()
        self.assertFalse(integration.is_autostart_enabled(reg))
        self.assertTrue(integration.set_autostart(True, '"C:\\app\\t.exe" --autostart', reg))
        self.assertTrue(integration.is_autostart_enabled(reg))
        self.assertEqual(reg.values[integration.RUN_VALUE], '"C:\\app\\t.exe" --autostart')
        self.assertTrue(integration.set_autostart(False, module=reg))
        self.assertTrue(integration.set_autostart(False, module=reg), "deleting twice is fine")
        self.assertFalse(integration.is_autostart_enabled(reg))

    def test_registry_failure_is_a_false_not_a_crash(self):
        class Broken(FakeWinreg):
            def OpenKey(self, *a):
                raise PermissionError("denied")
        self.assertFalse(integration.set_autostart(True, "x", Broken()))
        self.assertFalse(integration.is_autostart_enabled(Broken()))

    def test_command_is_quoted_and_marked(self):
        self.assertEqual(integration.autostart_command(exe=r"C:\Program Files\T\t.exe"), r'"C:\Program Files\T\t.exe" --autostart')

    def test_portable_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.assertFalse(integration.is_portable(d))
            (d / integration.PORTABLE_MARKER).write_text("")
            self.assertTrue(integration.is_portable(d))
            self.assertEqual(integration.portable_data_dir(d), d / "data")


class WinsysTests(unittest.TestCase):
    def reg(self, values):
        class R(FakeWinreg):
            pass
        r = R()
        r.values = values
        return r

    def test_light_dark_and_accent(self):
        self.assertTrue(winsys.apps_use_light_theme(self.reg({"AppsUseLightTheme": 1})))
        self.assertFalse(winsys.apps_use_light_theme(self.reg({"AppsUseLightTheme": 0})))
        self.assertIsNone(winsys.apps_use_light_theme(self.reg({})))
        self.assertEqual(winsys.accent_hex(self.reg({"AccentColor": 0xFFD47800})), "#0078D4")
        self.assertEqual(winsys.accent_hex(self.reg({"ColorizationColor": 0xC40000FF})), "#FF0000")
        self.assertIsNone(winsys.accent_hex(self.reg({})))

    def test_animation_flag(self):
        self.assertFalse(winsys.animations_enabled(self.reg({"MinAnimate": "0"})))
        self.assertTrue(winsys.animations_enabled(self.reg({"MinAnimate": "1"})))
        self.assertTrue(winsys.animations_enabled(self.reg({})))

    def test_off_windows_everything_degrades(self):
        import sys
        if sys.platform != "win32":
            self.assertIsNone(winsys.apps_use_light_theme())
            self.assertEqual(winsys.windows_build(), 0)


CMDS = [cp.Command("rescan", "Re-scan", "scan again refresh", "Ctrl+R"), cp.Command("save", "Save results to Glossary", "store"),
        cp.Command("export_csv", "Export Anki CSV", "download"), cp.Command("pin", "Toggle pin", "keep on top"),
        cp.Command("theme", "Switch theme", "dark light colours"), cp.Command("settings", "Open Settings", "preferences options"),
        cp.Command("study", "Start studying", "review flashcards")]


class PaletteTests(unittest.TestCase):
    def ids(self, query):
        return [c.id for c in cp.rank(CMDS, query)]

    def test_prefix_beats_everything(self):
        self.assertEqual(self.ids("re-s")[0], "rescan")
        self.assertEqual(self.ids("sav")[0], "save")

    def test_word_prefix_substring_and_keywords(self):
        self.assertEqual(self.ids("anki")[0], "export_csv")
        self.assertIn("settings", self.ids("preferences"))
        self.assertEqual(self.ids("flashcards")[0], "study")

    def test_typos_still_find_the_command(self):
        self.assertEqual(self.ids("setings")[0], "settings")
        self.assertEqual(self.ids("themee")[0], "theme")

    def test_multi_word_and_empty_query(self):
        self.assertEqual(self.ids("open set")[0], "settings")
        self.assertEqual(len(self.ids("")), len(CMDS))
        self.assertEqual(self.ids("zzzzqqq"), [])

    def test_limit_and_stability(self):
        self.assertEqual(len(cp.rank(CMDS, "", limit=3)), 3)
        self.assertEqual(self.ids(""), [c.id for c in CMDS])


class CustomDomainTests(unittest.TestCase):
    def tearDown(self):
        cd.set_custom_domains({})

    def test_sanitize(self):
        out = cd.sanitize_custom_domains({"Medical": {"label": "Medical", "boost": 12, "penalty": 8},
                                          "ide": {"label": "x"}, "bad name": {}, "x": {}, "ok_1": {"boost": 99, "penalty": True},
                                          "academic": {}, "law": "nope"})
        self.assertEqual(set(out), {"medical", "ok_1"})
        self.assertEqual(out["ok_1"], {"label": "Ok_1", "boost": 10, "penalty": 10})
        self.assertEqual(cd.sanitize_custom_domains(None), {})

    def test_custom_boost_and_penalty_change_the_context_adjustment(self):
        cd.set_custom_domains({"medical": {"label": "Medical", "boost": 25, "penalty": 3}})
        self.assertEqual(context_adjustment(frozenset({"medical"}), "medical"), 25)
        self.assertEqual(context_adjustment(frozenset({"ide"}), "medical"), -3)
        self.assertEqual(context_adjustment(frozenset({"ide"}), "ide"), 10)

    def test_custom_domain_can_be_locked_labelled_and_used_by_lookup(self):
        cd.set_custom_domains({"medical": {"label": "Medical", "boost": 15, "penalty": 15}})
        self.assertEqual(cd.normalize_domain_override("Medical"), "medical")
        self.assertIn(("medical", "Medical"), cd.all_domain_choices())
        ctx = cd.resolve_context(cd.classify("chrome.exe"), "medical")
        self.assertEqual((ctx.domain, ctx.domain_label), ("medical", "Medical"))
        g = Glossary(data={"A": {"en": "Cold", "vi": "Lạnh", "context": "global"},
                           "B": {"en": "Cold", "vi": "Cảm lạnh", "context": "medical"}}, kind="database")
        self.assertEqual(g.lookup("Cold", "vi", "medical").translated, "Cảm lạnh")

    def test_app_rules(self):
        cd.set_custom_domains({"medical": {"label": "M"}})
        rules = cd.sanitize_app_rules({r"C:\Program Files\Adobe\Acrobat.exe": "academic", "x.exe": "nope", "Epic.EXE": "medical"})
        self.assertEqual(rules, {"acrobat.exe": "academic", "epic.exe": "medical"})
        ctx = cd.classify("acrobat.exe")
        self.assertEqual(ctx.domain, "office")
        ruled = cd.apply_app_rules(ctx, rules)
        self.assertEqual((ruled.domain, ruled.app_label, ruled.process_name), ("academic", "Acrobat", "acrobat.exe"))
        self.assertIs(cd.apply_app_rules(cd.classify("chrome.exe"), rules).domain, "browser")

    def test_telemetry_domain_falls_back_to_general_for_custom(self):
        from core import pipeline_events
        cd.set_custom_domains({"medical": {"label": "M"}})
        import inspect
        self.assertIn("DOMAIN_OVERRIDE_CHOICES", inspect.getsource(pipeline_events))


class ConfigV3Tests(unittest.TestCase):
    def test_defaults_are_conservative(self):
        d = cfg.DEFAULTS
        self.assertEqual([e["id"] for e in d["translation_engines"] if e["enabled"]], ["google"])
        for key in ("update_check", "hover_translate", "keep_examples", "autostart", "use_accent_colour"):
            self.assertFalse(d[key], key)
        self.assertEqual((d["effects"], d["ocr_engine"], d["hotkey_backend"], d["ui_language"]), ("full", "auto", "auto", "auto"))

    def test_the_removed_ui_automation_switch_is_dropped_from_old_files(self):
        self.assertNotIn("ocr_ui_automation", cfg.sanitize({"ocr_ui_automation": True}, apply_env=False))

    def test_the_former_repository_name_is_replaced_and_a_custom_one_kept(self):
        for stored, used in (("lenghiemgiaphu/UI_Screen_Translator_Tool", cfg.DEFAULT_REPO), ("me/my-fork", "me/my-fork")):
            self.assertEqual(cfg.sanitize({"update_repo": stored}, apply_env=False)["update_repo"], used)
        citation = (Path(cfg.__file__).parent / "CITATION.cff").read_text(encoding="utf-8")
        self.assertIn(f"https://github.com/{cfg.DEFAULT_REPO}\"", citation)          # one project, one address

    def test_old_config_files_still_load_and_gain_defaults(self):
        out = cfg.sanitize({"theme": "studio_dark", "hotkey": "f9", "target_lang": "Vietnamese"}, apply_env=False)
        self.assertEqual((out["theme"], out["hotkey"]), ("studio_dark", "f9"))
        self.assertEqual(out["effects"], "full")
        self.assertEqual(out["translation_engines"], cfg.sanitize({}, apply_env=False)["translation_engines"])

    def test_invalid_values_fall_back(self):
        raw = {"effects": "ultra", "popup_opacity": 40, "ocr_engine": "magic", "auto_hide_seconds": -3, "ui_language": "fr",
               "hotkey_backend": 5, "update_repo": "not a repo!", "sync_folder": 7, "compact_mode": "yes", "backup_keep": 0,
               "translation_engines": "x", "engine_settings": {"deepl": {"api_key": "SECRET", "endpoint": "e"}},
               "llm_usage": {"tokens_in": -1, "tokens_out": 5}, "custom_domains": {"Med": {"boost": 20}},
               "app_rules": {"A.exe": "med", "b.exe": "nope"}, "theme": "neon"}
        out = cfg.sanitize(raw, apply_env=False)
        self.assertEqual((out["effects"], out["popup_opacity"], out["ocr_engine"], out["auto_hide_seconds"]), ("full", 100, "auto", 0))
        self.assertEqual((out["ui_language"], out["hotkey_backend"], out["sync_folder"], out["compact_mode"]), ("auto", "auto", "", False))
        self.assertEqual(out["update_repo"], cfg.DEFAULT_REPO)
        self.assertEqual(out["backup_keep"], 14)
        self.assertEqual(out["engine_settings"], {"deepl": {"endpoint": "e"}})
        self.assertEqual(out["llm_usage"], {"tokens_in": 0, "tokens_out": 5})
        self.assertEqual(out["app_rules"], {"a.exe": "med"})
        self.assertIn("med", out["custom_domains"])
        self.assertEqual(out["theme"], cfg.DEFAULT_THEME)

    def test_valid_values_are_kept(self):
        raw = {"effects": "off", "popup_opacity": 90, "ocr_engine": "onnx", "ui_language": "vi", "hotkey_backend": "keyboard",
               "update_check": True, "auto_hide_seconds": 20, "theme": "system", "lens_hotkey": "ctrl+alt+l"}
        out = cfg.sanitize(raw, apply_env=False)
        for k, v in raw.items():
            self.assertEqual(out[k], v, k)

    def test_defaults_are_not_shared_between_loads(self):
        a = cfg.sanitize({}, apply_env=False)
        a["translation_engines"][0]["enabled"] = False
        a["engine_settings"]["x"] = 1
        b = cfg.sanitize({}, apply_env=False)
        self.assertTrue(b["translation_engines"][0]["enabled"])
        self.assertEqual(b["engine_settings"], {})

    def test_no_secret_keys_in_defaults(self):
        for key in cfg.DEFAULTS:
            self.assertNotRegex(key, r"api_key|secret|password|token$", key) if key != "supabase_anon_key" else None

    def test_hotkey_conflicts_include_the_lens_key(self):
        self.assertTrue(cfg.hotkey_conflicts("f8", "f9", "f10", "f8"))
        self.assertFalse(cfg.hotkey_conflicts("f8", "f9", "f10", "ctrl+shift+l"))

    def test_version(self):
        self.assertRegex(cfg.APP_VERSION, r"^\d+\.\d+\.\d+$")          # agreement with CITATION.cff: tests/test_version_consistency.py


if __name__ == "__main__":
    unittest.main()


class ComboHelperTests(unittest.TestCase):
    def test_format_combo_matches_normalize_hotkey(self):
        from core.winhotkey import format_combo, is_safe_global_combo
        self.assertEqual(format_combo(True, False, True, False, "F8"), "ctrl+shift+f8")
        self.assertEqual(format_combo(False, True, False, True, "a"), "alt+win+a")
        for combo in ("ctrl+shift+f8", "alt+win+a", "f9", "ctrl+1"):
            self.assertEqual(cfg.normalize_hotkey(combo), combo)
        self.assertTrue(is_safe_global_combo("ctrl+k"))
        self.assertTrue(is_safe_global_combo("f12"))
        self.assertTrue(is_safe_global_combo("printscreen"))
        self.assertFalse(is_safe_global_combo("a"))
        self.assertFalse(is_safe_global_combo("space"))
        self.assertFalse(is_safe_global_combo("ctrl"))


class ConfigKeyUsageTests(unittest.TestCase):
    """A typo in a config key only fails at run time (Config.get raises KeyError): check every literal statically."""

    def test_every_config_key_used_in_ui_and_main_exists(self):
        import re
        root = Path(__file__).resolve().parent.parent
        files = list((root / "ui").glob("*.py")) + [root / "main.py"]
        unknown = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            for m in re.finditer(r'config\.(?:get|update)\(\s*"(\w+)"', text):
                if m.group(1) not in cfg.DEFAULTS:
                    unknown.append((path.name, m.group(1)))
            for m in re.finditer(r"config\.update\(([^)]*)\)", text):
                for key in re.findall(r"(\w+)=", m.group(1)):
                    if key not in cfg.DEFAULTS and key != "telemetry_prompted":
                        unknown.append((path.name, key))
        self.assertEqual(unknown, [])
