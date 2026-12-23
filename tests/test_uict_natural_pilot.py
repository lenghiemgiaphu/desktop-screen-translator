"""UICT-Natural pilot: PO parsing, normalisation and the counting rules, on small invented files (no real data)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("uict_natural_pilot", ROOT / "scripts" / "uict_natural_pilot.py")
pilot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pilot)


def po(*entries):
    return "\n\n".join(['msgid ""\nmsgstr "Language: vi\\n"'] + list(entries)) + "\n"


def entry(source, target, context=""):
    return (f'msgctxt "{context}"\n' if context else "") + f'msgid "{source}"\nmsgstr "{target}"'


class ParsingTests(unittest.TestCase):
    def test_only_translated_live_singular_entries_are_read(self):
        text = po(entry("Open", "Mở"), "#, fuzzy\n" + entry("Close", "sai"), '#~ msgid "Old"\n#~ msgstr "Cũ"', entry("Save", ""),
                  'msgid "%d file"\nmsgid_plural "%d files"\nmsgstr[0] "%d tệp"', 'msgid ""\n"Two "\n"parts"\nmsgstr ""\n"Hai "\n"phần"')
        self.assertEqual([(e.source, e.target) for e in pilot.parse_po(text)], [("Open", "Mở"), ("Two parts", "Hai phần")])

    def test_terms(self):
        for raw, term in (("_Open...", "open"), ("Save &As…", "save as"), ("Layer:", "layer"), ("one two three four", None),
                          ("%s files", None), ("3D view", None), ("Read-only", "read-only")):
            self.assertEqual(pilot.normalise_term(raw), term, raw)

    def test_answers(self):
        self.assertEqual(pilot.normalise_answer("文件(_F)...", "zh_CN"), "文件")
        self.assertEqual(pilot.normalise_answer("_Hoà", "vi"), pilot.normalise_answer("hòa", "vi"))
        self.assertNotEqual(pilot.normalise_answer("hóa", "vi"), pilot.normalise_answer("hòa", "vi"))


class CountingTests(unittest.TestCase):
    DOMAIN = {"a": "design", "b": "design", "c": "ide", "d": "ide"}

    def test_divergent_and_supported(self):
        f = frozenset
        agree = {"a": f({"x"}), "b": f({"x"}), "c": f({"y"}), "d": f({"y", "z"})}
        self.assertEqual(len(pilot.disagreeing_pairs(agree, self.DOMAIN)), 4)
        self.assertTrue(pilot.is_supported(agree, self.DOMAIN))
        noisy = {"a": f({"x"}), "b": f({"w"}), "c": f({"y"}), "d": f({"y"})}            # no agreement inside "design"
        self.assertFalse(pilot.is_supported(noisy, self.DOMAIN))
        self.assertEqual(pilot.disagreeing_pairs({"a": f({"x"}), "b": f({"y"})}, self.DOMAIN), [])       # same domain

    def test_whole_count_on_invented_files(self):
        with tempfile.TemporaryDirectory() as d:
            programs = []
            for name, dom in self.DOMAIN.items():
                word = "nhánh" if dom == "ide" else "cành"
                (Path(d) / name).mkdir()
                for lang in pilot.LANGS:
                    (Path(d) / name / f"{lang}.po").write_text(
                        po(entry("Branch", word), entry("Open", "mở"), entry("Clear", "xoá", "verb"), entry("Clear", "trong", "adjective")),
                        encoding="utf-8")
                programs.append({"name": name, "domain": dom, "files": {lang: {} for lang in pilot.LANGS}})
            counts, details = pilot.analyse(Path(d), programs)
        vi = counts["vi"]
        self.assertEqual((vi["terms"], vi["shared"], vi["divergent"], vi["supported"], vi["declared"]), (3, 3, 1, 1, 1))
        self.assertEqual((vi["style_baseline"]["within"], vi["style_baseline"]["terms"]), (0.0, 3))
        self.assertEqual((counts["doubly_divergent"], counts["declared_or_doubly_divergent"]), (1, 2))
        self.assertEqual(pilot.sample(details, "vi")[0]["term"], "branch")

    def test_a_changed_or_missing_file_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a").mkdir()
            (Path(d) / "a" / "vi.po").write_text("x", encoding="utf-8")
            programs = [{"name": "a", "domain": "ide", "files": {"vi": {"sha256": "0"}, "zh_CN": {"sha256": "0"}}}]
            self.assertEqual(len(pilot.check_files(Path(d), programs)), 2)


if __name__ == "__main__":
    unittest.main()
