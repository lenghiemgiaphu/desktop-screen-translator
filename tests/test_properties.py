"""Property tests: placeholder round-trip, translation-memory key stability, glossary index == full scan.

Run with a seeded stdlib generator always, and under hypothesis too when it is installed (see tests/proptools.py).
"""
import random
import unittest

from core import glossary as g
from core import placeholders as ph
from core.glossary import KIND_DATABASE, Glossary
from core.text_utils import normalize_for_match, numeric_tokens
from core.tm import make_key

from tests import proptools as pt

WORDS = ["Open", "file", "files", "changed", "Save", "as", "Page", "of", "Step", "Version", "Item", "items", "selected",
         "Update", "Installing", "Win32", "x64", "H2O", "Cài", "đặt", "tệp", "设置", "文件", "已选择", "Merge", "Branch",
         "Settings", "Cell", "of", "to", "in", "{", "-"]
SAFE_WORDS = [w for w in WORDS if w not in ("{", "-")]
NUMBERS = ["0", "1", "2", "3", "7", "10", "42", "100", "1234", "3.14", "2,5", "50%", "12 %", "1.2.3", "10.0.19045", "００７", "１２"]
LANGS = ["vi", "zh-CN", "ja", "en", "ru", "uk"]
DOMAINS = ["general", "ide", "office", "browser", "design", "gaming", "academic"]


def gen_line(rng: random.Random) -> str:
    parts = []
    for _ in range(rng.randint(1, 7)):
        parts.append(rng.choice(NUMBERS) if rng.random() < 0.4 else rng.choice(SAFE_WORDS))
    sep = rng.choice([" ", " ", " ", "  ", "\u00a0"])
    text = sep.join(parts)
    if rng.random() < 0.2:
        text = "  " + text + "\t"
    return text


# --------------------------------------------------------------------------------------- placeholders
def check_roundtrip(text: str) -> None:
    parsed = ph.parse(text)
    assert len(parsed.values) == len(parsed.kinds), (parsed,)
    assert ph.restore(parsed.template, parsed.values) == ph.nfkc(text).strip(), (parsed,)
    assert parsed.has_slots == bool(parsed.values)
    if parsed.has_slots:
        assert all("{%d}" % i in parsed.template for i in range(len(parsed.values))), parsed
    import re
    assert [int(n) for n in re.findall(r"\{(\d+)\}", parsed.template)] == list(range(len(parsed.values))), parsed   # in order


def check_restore_needs_every_slot(text: str) -> None:
    parsed = ph.parse(text)
    if parsed.values:
        assert ph.restore(parsed.template, parsed.values[:-1]) is None


class PlaceholderProperties(unittest.TestCase):
    def test_parse_then_restore_is_the_identity_on_normalised_text(self):
        pt.run_cases(self, gen_line, check_roundtrip)

    def test_restore_refuses_when_a_value_is_missing(self):
        pt.run_cases(self, gen_line, check_restore_needs_every_slot)

    def test_parse_never_raises_on_arbitrary_text(self):
        def gen(rng):
            alphabet = "abc XYZ 019 .,%:;()-_/\\\"'\u00e0\u1ea1\u4e2d\u6587\uff11\u200b\n\t{}"
            return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        pt.run_cases(self, gen, lambda t: ph.parse(t))

    prop = pt.hypothesis_property(gen_line, check_roundtrip)
    if prop is not None:
        test_hypothesis_roundtrip = lambda self: type(self).prop()    # noqa: E731


# ------------------------------------------------------------------------------------- translation memory keys
def gen_key_case(rng: random.Random):
    n_slots = rng.randint(0, 3)
    words = [rng.choice(SAFE_WORDS[:8]) for _ in range(rng.randint(1, 3))]
    fmt = " ".join(words[:1] + ["{}"] * n_slots + words[1:])
    kinds_pool = ["{}"] * n_slots

    def fill():
        return fmt.format(*[str(rng.randint(0, 999)) for _ in kinds_pool])
    return {"a": fill(), "b": fill(), "lang": rng.choice(LANGS), "domain": rng.choice(DOMAINS), "other_domain": rng.choice(DOMAINS),
            "other_word": rng.choice(SAFE_WORDS[8:])}


def check_key_stability(case) -> None:
    a, b, lang, domain = case["a"], case["b"], case["lang"], case["domain"]
    pa, pb = ph.parse(a), ph.parse(b)
    assert pa.template == pb.template and pa.kinds == pb.kinds, (pa, pb)
    key_a, key_b = make_key(pa, lang, domain), make_key(pb, lang, domain)
    same_plural = ph.plural_key(lang, pa) == ph.plural_key(lang, pb)
    assert (key_a == key_b) == same_plural, (a, b, lang)                 # only the plural category may separate two numbers
    assert make_key(ph.parse("  " + a + "\t"), lang, domain) == key_a    # surrounding whitespace is irrelevant
    assert make_key(pa, lang, domain) == key_a                           # deterministic
    assert len(key_a) == 40
    other_template = ph.parse(a + " " + case["other_word"])
    assert make_key(other_template, lang, domain) != key_a               # another template never shares a key
    if case["other_domain"] != domain:
        assert make_key(pa, lang, case["other_domain"]) != key_a
    assert make_key(pa, lang, domain) == make_key(pa, lang.upper(), domain)   # the language is case-insensitive


class TmKeyProperties(unittest.TestCase):
    def test_keys_depend_on_template_kinds_plural_language_and_domain_only(self):
        pt.run_cases(self, gen_key_case, check_key_stability)

    prop = pt.hypothesis_property(gen_key_case, check_key_stability)
    if prop is not None:
        test_hypothesis_keys = lambda self: type(self).prop()    # noqa: E731


# -------------------------------------------------------------------------------- glossary index == full scan
STEMS = ["Step", "Page", "Item", "Open file", "Save as", "Merge cells", "Branch", "Settings", "Version", "Install", "Update", "Copy"]


def gen_glossary_case(rng: random.Random):
    terms = []
    for _ in range(rng.randint(4, 40)):
        stem = rng.choice(STEMS)
        t = stem + ("" if rng.random() < 0.4 else " " + rng.choice(NUMBERS[:9]))
        if rng.random() < 0.3:
            t += rng.choice(["s", "ed", " all", " now"])
        terms.append(t)
    contexts = ["global", "ide", "office", ["browser", "ide"], "design"]
    data = {}
    for i, t in enumerate(dict.fromkeys(terms)):
        entry = {"en": t, "vi": f"vi-{i}", "context": rng.choice(contexts)}
        if rng.random() < 0.7:
            entry["zh"] = f"zh-{i}"
        data[f"E{i:03d}"] = entry
    queries = []
    for _ in range(12):
        base = rng.choice(list(data.values()))["en"]
        q = list(base)
        for _ in range(rng.randint(0, 3)):
            op = rng.choice("dir")
            pos = rng.randrange(len(q) + 1)
            if op == "d" and q:
                del q[min(pos, len(q) - 1)]
            elif op == "i":
                q.insert(pos, rng.choice("abcxyz 5"))
            elif q:
                q[min(pos, len(q) - 1)] = rng.choice("abcxyz")
        queries.append("".join(q) if rng.random() < 0.8 else rng.choice(STEMS) + " " + str(rng.randint(0, 20)))
    return {"data": data, "threshold": rng.choice([60, 70, 80, 85, 90, 100]), "queries": queries,
            "domain": rng.choice(DOMAINS), "code": rng.choice(["vi", "zh"])}


def reference_lookup(gl: Glossary, text: str, code: str, domain: str):
    """What lookup() promises, with NO candidate pre-filter: score every term, keep the best (same tie-break key)."""
    query = normalize_for_match(text)
    if not query:
        return None
    terms, _index, _template_positions = gl._snap
    qnums = numeric_tokens(query)
    best, best_key = None, (-1, -1, -1)
    for term in terms:
        if code not in term.translations:
            continue
        if not term.template and term.nums != qnums:
            continue
        base = g.ratio(query, term.norm)
        if base < gl.threshold:
            continue
        adjusted = max(0, min(100, base + g.context_adjustment(term.contexts, domain)))
        if adjusted < gl.threshold:
            continue
        matched = bool(term.contexts) and domain in term.contexts
        key = (adjusted, base, int(matched))
        if key > best_key:
            best_key, best = key, (term.translations[code], adjusted, base, term.entry_id)
    return best


def check_index_equals_scan(case) -> None:
    gl = Glossary(data=case["data"], kind=KIND_DATABASE, threshold=case["threshold"])
    for q in case["queries"]:
        got = gl.lookup(q, case["code"], case["domain"])
        want = reference_lookup(gl, q, case["code"], case["domain"])
        got_t = None if got is None else (got.translated, got.score, got.base_score, got.entry_id)
        assert got_t == want, f"query {q!r} threshold {case['threshold']} domain {case['domain']}: index={got_t} scan={want}"


class GlossaryIndexProperties(unittest.TestCase):
    def test_indexed_lookup_returns_exactly_what_a_scan_of_every_term_returns(self):
        pt.run_cases(self, gen_glossary_case, check_index_equals_scan, cases=120)

    def test_the_reference_is_not_vacuous(self):
        hits = 0
        for i in range(60):
            case = gen_glossary_case(random.Random(500 + i))
            gl = Glossary(data=case["data"], kind=KIND_DATABASE, threshold=case["threshold"])
            hits += sum(1 for q in case["queries"] if reference_lookup(gl, q, case["code"], case["domain"]) is not None)
        self.assertGreater(hits, 50)

    prop = pt.hypothesis_property(gen_glossary_case, check_index_equals_scan, max_examples=100)
    if prop is not None:
        test_hypothesis_index = lambda self: type(self).prop()    # noqa: E731


if __name__ == "__main__":
    unittest.main()
