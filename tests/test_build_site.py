"""scripts/build_site.py: the website says what the repository says, and nothing that would spoil the user study."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site as site  # noqa: E402

REPOSITORY = "https://github.com/lenghiemgiaphu/desktop-screen-translator"


class Page(HTMLParser):
    def __init__(self, text: str):
        super().__init__()
        self.words, self.loads, self.links, self.ids = [], [], [], set()
        self.feed(text)
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        self.ids.add(found.get("id"))
        self.words.append(found.get("alt") or "")
        if tag == "a":
            self.links.append(found["href"])
        elif tag == "link" or "src" in found:
            self.loads.append(found.get("href") or found["src"])

    def handle_data(self, data):
        self.words.append(data)


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.out = Path(folder.name)
        cls.html = site.build(cls.out).read_text(encoding="utf-8")
        cls.page = Page(cls.html)
        cls.finder = Page((cls.out / "finder.html").read_text(encoding="utf-8"))

    def test_no_label_of_the_user_study_is_on_the_page(self):
        """People who will take part can find this page. Pictures cannot be read here: see PICTURES in the script."""
        cards = re.findall(r"^\| T\d+ \| \d \| [^|]+ \| ([^|]+) \|", (ROOT / "study" / "task_cards.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(len(cards), 12)
        for label in cards:
            for text in (self.page.text, self.finder.text, (site.SITE / "finder-screens.json").read_text(encoding="utf-8")):
                self.assertNotRegex(text, rf"\b{re.escape(label)}\b")

    def test_nothing_is_loaded_from_another_site(self):
        style = (self.out / "site.css").read_text(encoding="utf-8")
        for target in self.page.loads + self.finder.loads + re.findall(r"url\(([^)]+)\)", style):
            self.assertNotIn("//", target)
            self.assertTrue((self.out / target).is_file(), target)

    def test_links_lead_somewhere(self):
        pages = {"index.html": self.page, "finder.html": self.finder}
        for name, link in ((name, link) for name, page in pages.items() for link in page.links):
            target, _, part = link.partition("#")
            if part and "//" not in link:
                self.assertIn(part, pages[target or name].ids)
            for kind in ("/blob/main/", "/tree/main/"):
                if link.startswith(REPOSITORY + kind):
                    self.assertTrue((ROOT / link.split(kind)[1]).exists(), link)

    def test_numbers_and_verdicts_come_from_the_results(self):
        """Spot values from docs/research/QUESTIONS.md, so a wrong row or column would show."""
        for text in ("-0.9 [-3.3, 1.5]", "+0.4 [-0.5, 1.2]", "70.7 % 79.4 %", "by 3.9 to 9.5 points", "65.3 % 6.0 % too many wrong",
                     f"Install version {site.APP_VERSION}"):
            self.assertIn(text, self.page.text)

    def test_the_demo_shows_entries_of_the_database(self):
        self.assertIn("Nhánh mã nguồn", site.demo_rows("ide"))
        self.assertIn("Chi nhánh", site.demo_rows("office"))

    def test_untested_things_are_named(self):
        for text in ("No study with users has been run", "no gain was shown", "neither model is part of the app", "no native speaker has reviewed"):
            self.assertIn(text, self.page.text)

    def test_the_finder_offers_only_what_was_supported(self):
        screens = site.finder_screens()
        self.assertNotIn("vi", screens["languages"])
        for text in ("35 to 54 %", "88.1 % 22.7 % missed", "85.5 % 49.2 % reached", "not real screens", "The models are not part of the app"):
            self.assertIn(text, self.finder.text)

    def test_the_stored_answers_fit_the_screens(self):
        """After a change of finder-screens.json, scripts/check_finder.mjs has to write the answers again."""
        screens = site.finder_screens()
        answers = json.loads((site.SITE / "finder-answers.json").read_text(encoding="utf-8"))["answers"]
        self.assertEqual(list(answers), list(screens["languages"]))
        for lang, own in answers.items():
            labels = screens["languages"][lang]["labels"]
            self.assertEqual(len(set(labels)), len(screens["english"]))
            self.assertEqual(len(own), len(labels))
            for i, answer in enumerate(own):
                self.assertNotIn(i, answer["gone"])
                for marks in answer.values():
                    self.assertLessEqual(len(marks), 3)
                    self.assertTrue(set(marks) <= set(range(len(labels))))

    def test_without_the_models_the_page_says_so(self):
        self.assertIn('data-models="no"', (self.out / "finder.html").read_text(encoding="utf-8"))
        missing = urllib.error.HTTPError(site.MODELS_URL, 404, "Not Found", None, None)
        with mock.patch.object(site.urllib.request, "urlopen", side_effect=missing), mock.patch("sys.stderr"):
            self.assertFalse(site.add_models("release", self.out))

    def test_other_models_than_the_pinned_ones_stop_the_build(self):
        wrong = self.out / "wrong.zip"
        wrong.write_bytes(b"something else")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            site.add_models(str(wrong), self.out)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_browser_cuts_words_like_the_tokenizer(self):
        """The best total score wins, unknown signs in a row are one piece, and wide letters and spaces are made plain."""
        code = f"""import {{ Pieces }} from {json.dumps((site.SITE / "finder-model.js").as_uri())};
            const pieces = new Pieces();
            pieces.add("latin", [["<s>", 0], ["<pad>", 0], ["</s>", 0], ["<unk>", 0], ["▁", -3], ["▁Zoom", -5], ["▁In", -4], ["s", -3], ["ert", -4], ["▁Insert", -9], ["Zoom", -1]]);
            console.log(JSON.stringify([" Ｚｏｏｍ  In", "Insert", "☃☃s", ""].map((text) => pieces.cut(text).map(([, row]) => row))));"""
        made = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(made.stdout), [[4, 10, 6], [9], [4, 3, 7], []])

    def test_an_unknown_placeholder_stops_the_build(self):
        with self.assertRaises(ValueError):
            site.render("{{nothing}}", {})


if __name__ == "__main__":
    unittest.main()
