"""requirements.lock (when the owner has generated it with pip-compile --generate-hashes): every pin is exact and hashed."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_lock(text: str):
    """[(requirement line, [hashes])] from a pip-compile --generate-hashes file."""
    entries, current, hashes = [], None, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("--hash="):
            hashes.append(line.split()[0][len("--hash="):].rstrip("\\").strip())
        else:
            if current is not None:
                entries.append((current, hashes))
            current, hashes = line.rstrip("\\").strip(), []
            if current.startswith("--hash="):
                current = None
            for part in raw.split():
                if part.startswith("--hash="):
                    hashes.append(part[len("--hash="):])
    if current is not None:
        entries.append((current, hashes))
    return entries


class ParseTests(unittest.TestCase):
    SAMPLE = ("# generated\nfoo==1.2.3 \\\n    --hash=sha256:" + "a" * 64 + " \\\n    --hash=sha256:" + "b" * 64 +
              "\n    # via -r requirements.txt\nbar==0.1 \\\n    --hash=sha256:" + "c" * 64 + "\n")

    def test_parser_reads_pins_and_hashes(self):
        entries = parse_lock(self.SAMPLE)
        self.assertEqual([e[0].split(" ")[0] for e in entries], ["foo==1.2.3", "bar==0.1"])
        self.assertEqual([len(e[1]) for e in entries], [2, 1])


class LockFileTests(unittest.TestCase):
    def check(self, path: Path):
        entries = parse_lock(path.read_text(encoding="utf-8"))
        self.assertTrue(entries, f"{path.name} has no requirements")
        for line, hashes in entries:
            self.assertRegex(line, r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[^\]]+\])?==[^\s;]+", f"{path.name}: {line} is not pinned with ==")
            self.assertTrue(hashes, f"{path.name}: {line} has no hash")
            for h in hashes:
                self.assertRegex(h, r"^sha256:[0-9a-f]{64}$", f"{path.name}: {line}")

    def test_requirements_lock_when_present(self):
        path = ROOT / "requirements.lock"
        if not path.exists():
            self.skipTest("requirements.lock has not been generated yet (docs/REPRODUCIBILITY.md): UNVERIFIED")
        self.check(path)

    def test_every_direct_requirement_is_in_the_lock_when_present(self):
        path = ROOT / "requirements.lock"
        if not path.exists():
            self.skipTest("requirements.lock has not been generated yet")
        locked = {re.split(r"[=\[ ]", line, maxsplit=1)[0].lower().replace("_", "-") for line, _ in parse_lock(path.read_text(encoding="utf-8"))}
        for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
            name = re.split(r"[<>=!~ #]", raw.strip(), maxsplit=1)[0].lower().replace("_", "-")
            if name:
                self.assertIn(name, locked, f"{name} is in requirements.txt but not in requirements.lock")

    def test_the_docs_do_not_claim_a_lock_that_is_missing(self):
        text = (ROOT / "docs" / "REPRODUCIBILITY.md").read_text(encoding="utf-8")
        if (ROOT / "requirements.lock").exists():
            self.assertNotIn("does NOT exist yet", text)
        else:
            self.assertIn("does NOT exist yet", text)


if __name__ == "__main__":
    unittest.main()
