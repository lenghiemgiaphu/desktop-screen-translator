"""scripts/build_site.py: the website says what the repository says, and nothing that would spoil the user study."""
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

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

    def test_no_label_of_the_user_study_is_on_the_page(self):
        """People who will take part can find this page. Pictures cannot be read here: see PICTURES in the script."""
        cards = re.findall(r"^\| T\d+ \| \d \| [^|]+ \| ([^|]+) \|", (ROOT / "study" / "task_cards.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(len(cards), 12)
        for label in cards:
            self.assertNotRegex(self.page.text, rf"\b{re.escape(label)}\b")

    def test_nothing_is_loaded_from_another_site(self):
        style = (self.out / "site.css").read_text(encoding="utf-8")
        for target in self.page.loads + re.findall(r"url\(([^)]+)\)", style):
            self.assertNotIn("//", target)
            self.assertTrue((self.out / target).is_file(), target)

    def test_links_lead_somewhere(self):
        for link in self.page.links:
            if link.startswith("#"):
                self.assertIn(link[1:], self.page.ids)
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

    def test_an_unknown_placeholder_stops_the_build(self):
        with self.assertRaises(ValueError):
            site.render("{{nothing}}", {})


if __name__ == "__main__":
    unittest.main()
