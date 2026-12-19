"""Fuzz every importer: whatever the bytes are, the ONLY acceptable failure is a ``ValueError`` with a message.

Covered: CSV, Anki text, TMX / TBX, JSON (app format and row lists), XLSX, starter packs, the legacy CSV/JSON importer of
``core.exporter`` and the full-backup reader. Inputs are seeded mutations (bit flips, deletions, insertions, truncation,
duplication, hostile bytes) of VALID samples plus a few hand-made nasty documents (deep nesting, huge fields, entity bombs).
"""
import io
import json
import logging
import random
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from core import exporter, exporter_extra
from core import glossary_tools as gt
from core.glossary import KIND_GLOSSARY, Glossary
from core.packs import PackError, parse_pack

ROOT = Path(__file__).resolve().parent.parent
CASES = 250
SECONDS = 5.0

CSV_OK = "source,target,context\nOpen,Mở,ide\nSave,Lưu,\n\"Save, as\",\"Lưu, thành\",office\n"
ANKI_OK = "#separator:tab\n#tags column:3\nOpen\tMở\tui\nSave\tLưu\tui\n"
TMX_OK = ('<?xml version="1.0" encoding="UTF-8"?><tmx version="1.4"><header/><body><tu><tuv xml:lang="en"><seg>Open</seg></tuv>'
          '<tuv xml:lang="vi"><seg>Mở</seg></tuv></tu></body></tmx>')
TBX_OK = ('<tbx><text><body><termEntry><langSet xml:lang="en"><tig><term>Open</term></tig></langSet>'
          '<langSet xml:lang="vi"><tig><term>Mở</term></tig></langSet></termEntry></body></text></tbx>')
JSON_ROWS = json.dumps([{"source": "Open", "target": "Mở", "source_lang": "en", "target_lang": "vi"}])
JSON_APP = json.dumps({"UI_1": {"en": "Open", "vi": "Mở", "context": "ide"}, "UI_2": {"en": "Save", "vi": "Lưu"}})
BACKUP = json.dumps({"format": exporter_extra.BACKUP_FORMAT, "version": 1,
                     "entries": {"UI_1": {"en": "Open", "vi": "Mở", "src_lang": "en"}}})


def mutate(rng: random.Random, data: bytes) -> bytes:
    b = bytearray(data)
    for _ in range(rng.randint(1, 6)):
        if not b:
            b = bytearray(b"x")
        op, p = rng.choice("fdiTDx"), rng.randrange(len(b))
        if op == "f":
            b[p] ^= 1 << rng.randrange(8)
        elif op == "d":
            del b[p:p + rng.randint(1, 20)]
        elif op == "i":
            b[p:p] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 8)))
        elif op == "T":
            del b[p:]
        elif op == "D":
            b[p:p] = b[p:p + rng.randint(1, 40)] * rng.randint(2, 30)
        else:
            b[p:p + 1] = rng.choice([b'"', b"\x00", b"<", b">", b"&", b"\xff\xfe", b"{", b"[", b"\n", b"\r", b",", b"\t"])
    return bytes(b)


def xlsx_bytes() -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["source", "target", "context"])
    ws.append(["Open", "Mở", "ide"])
    ws.append(["Save", "Lưu", ""])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def only_clear_value_errors(test: unittest.TestCase, label: str, fn, *args) -> None:
    started = time.perf_counter()
    try:
        result = fn(*args)
    except ValueError as exc:
        test.assertTrue(str(exc).strip(), f"{label}: ValueError without a message")
        result = None
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(f"{label}: {type(exc).__name__}: {str(exc)[:200]} (only ValueError is allowed)") from exc
    test.assertLess(time.perf_counter() - started, SECONDS, f"{label}: took too long")
    if result is not None:
        test.assertIsInstance(result, list, label)


class ParseFileFuzz(unittest.TestCase):
    def fuzz_suffix(self, sample: bytes, suffix: str, seed: int):
        rng = random.Random(seed)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / f"in{suffix}"
            for i in range(CASES):
                data = mutate(rng, sample)
                path.write_bytes(data)
                only_clear_value_errors(self, f"parse_file({suffix}) case {i} {data[:60]!r}", gt.parse_file, path)

    def test_csv(self):
        self.fuzz_suffix(CSV_OK.encode("utf-8"), ".csv", 1)

    def test_anki_text(self):
        self.fuzz_suffix(ANKI_OK.encode("utf-8"), ".txt", 2)

    def test_tmx(self):
        self.fuzz_suffix(TMX_OK.encode("utf-8"), ".tmx", 3)

    def test_tbx(self):
        self.fuzz_suffix(TBX_OK.encode("utf-8"), ".tbx", 4)

    def test_json_rows_and_app_format(self):
        self.fuzz_suffix(JSON_ROWS.encode("utf-8"), ".json", 5)
        self.fuzz_suffix(JSON_APP.encode("utf-8"), ".json", 6)

    def test_xlsx(self):
        try:
            sample = xlsx_bytes()
        except ImportError:
            self.skipTest("openpyxl not installed")
        self.fuzz_suffix(sample, ".xlsx", 7)

    def test_pure_noise_in_every_format(self):
        rng = random.Random(8)
        with tempfile.TemporaryDirectory() as d:
            for suffix in (".csv", ".txt", ".tsv", ".tmx", ".tbx", ".xml", ".json", ".xlsx"):
                path = Path(d) / f"noise{suffix}"
                for i in range(40):
                    path.write_bytes(bytes(rng.randrange(256) for _ in range(rng.randint(0, 400))))
                    only_clear_value_errors(self, f"noise{suffix} {i}", gt.parse_file, path)


class NastyDocuments(unittest.TestCase):
    def check_file(self, name: str, data: bytes):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / name
            path.write_bytes(data)
            only_clear_value_errors(self, name, gt.parse_file, path)

    def test_deeply_nested_json_is_a_value_error_not_a_recursion_error(self):
        self.check_file("deep.json", b"[" * 100000)
        self.check_file("deep_obj.json", b'{"a":' * 100000)

    def test_deeply_nested_xml_and_entity_bombs(self):
        self.check_file("deep.tmx", b"<a>" * 100000)
        bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
                '<tmx><body><tu><tuv xml:lang="en"><seg>&b;</seg></tuv></tu></body></tmx>')
        self.check_file("bomb.tmx", bomb.encode("utf-8"))
        with self.assertRaises(ValueError):
            gt.parse_tmx_or_tbx(bomb)

    def test_huge_csv_field_and_stray_carriage_returns(self):
        self.check_file("big.csv", b"a,b\n" + b"x" * 200000 + b",y\n")
        self.check_file("cr.csv", b"source,target\nOpen,M\rx\n\rOpen2,Y\n")

    def test_empty_bom_and_nul_files(self):
        for suffix in (".csv", ".json", ".tmx", ".xlsx", ".txt"):
            self.check_file("empty" + suffix, b"")
            self.check_file("bom" + suffix, b"\xef\xbb\xbf")
            self.check_file("nul" + suffix, b"\x00" * 64)

    def test_not_an_xlsx_but_named_like_one(self):
        self.check_file("fake.xlsx", b"PK\x03\x04" + b"\x00" * 100)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("hello.txt", "not a workbook")
        self.check_file("zip.xlsx", buf.getvalue())

    def test_a_missing_file_is_the_one_other_documented_error(self):
        with self.assertRaises(FileNotFoundError):
            gt.parse_file(Path(tempfile.gettempdir()) / "definitely-not-here.csv")


class PackFuzz(unittest.TestCase):
    def test_mutated_starter_packs_raise_only_pack_errors(self):
        rng = random.Random(9)
        packs = sorted((ROOT / "starter_packs").glob("*.cutpack.json"))
        for i in range(CASES):
            data = mutate(rng, packs[i % len(packs)].read_bytes())
            only_clear_value_errors(self, f"parse_pack case {i} {data[:50]!r}", lambda b: [parse_pack(b)], data)

    def test_hostile_pack_documents(self):
        for label, raw in {"deep": b"[" * 100000, "deep_obj": b'{"manifest":' * 50000, "empty": b"", "nul": b"\x00" * 10,
                           "huge_string": b'{"manifest": {"id": "' + b"a" * 6_000_000 + b'"}, "entries": {}}',
                           "bad_utf8": b'{"manifest": "\xff\xfe"}'}.items():
            with self.assertRaises(PackError, msg=label):
                parse_pack(raw)

    def test_pack_error_is_a_value_error(self):
        self.assertTrue(issubclass(PackError, ValueError))


class LegacyAndBackupFuzz(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.WARNING)                 # thousands of "CSV row skipped" warnings are expected here
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_legacy_import_glossary_file(self):
        rng = random.Random(10)
        with tempfile.TemporaryDirectory() as d:
            for suffix, sample in ((".csv", CSV_OK), (".json", JSON_ROWS), (".json", JSON_APP)):
                path = Path(d) / f"legacy{suffix}"
                for i in range(120):
                    path.write_bytes(mutate(rng, sample.encode("utf-8")))
                    glossary = Glossary(Path(d) / "g.json", kind=KIND_GLOSSARY)
                    only_clear_value_errors(self, f"import_glossary_file {suffix} {i}",
                                            lambda p: [exporter.import_glossary_file(glossary, p)], path)

    def test_backup_reader(self):
        rng = random.Random(11)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "backup.json"
            for i in range(CASES):
                path.write_bytes(mutate(rng, BACKUP.encode("utf-8")))
                only_clear_value_errors(self, f"load_full_json case {i}", lambda p: [exporter_extra.load_full_json(p)], path)
            path.write_bytes(b"[" * 100000)
            only_clear_value_errors(self, "load_full_json deep", lambda p: [exporter_extra.load_full_json(p)], path)


if __name__ == "__main__":
    unittest.main()
