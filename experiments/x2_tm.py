"""X2 - translation memory replay (RQ2).

A stream of UI strings is replayed through three set-ups, with the SAME deterministic fake engine behind each:

  always_call   every line goes to the engine (the reference answers, "truth" for this experiment);
  cache_only    HybridTranslator with its normal LRU cache, no translation memory;
  cache_plus_tm HybridTranslator + core.tm.TranslationMemory (learned placeholder templates).

Measured: engine calls, reduction vs always_call and vs cache_only, agreement of the produced text with the
always_call text, the wrong-reuse rate (answered by the memory but different from the reference), and the local
overhead per answered line. Everything is synthetic and deterministic given --seed.

A fourth stream, ``adversarial``, holds cases that broke the memory up to 4.0.2 (see the amendment of 2026-12-24 in
docs/research/QUESTIONS.md). It was written together with the fix, so it is a regression check, not independent evidence.

LIMITS (written into the result file): the fake engine implements translation RULES WRITTEN BY THE EXPERIMENTER
(vi / ru / ja templates with number formatting, Russian plural categories and a Japanese word-order swap). The run checks
that the memory's mechanism reuses templates correctly *under those rules*; it says nothing about what Google, DeepL or
an LLM would answer, and the stream is generated, not captured from real use.
"""
from __future__ import annotations

import random
import re
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.engines.ratelimit import RateLimiter  # noqa: E402
from core.glossary import Glossary  # noqa: E402
from core.tm import TranslationMemory  # noqa: E402
from core.translator import HybridTranslator  # noqa: E402

from . import stats  # noqa: E402
from .common import provenance, write_result  # noqa: E402

BANNER = "SYNTHETIC STREAMS AND FAKE ENGINE - mechanism check, not evidence about real engines - NOT FOR REPORTING"
LANGS = {"vi": "Vietnamese", "ru": "Russian", "ja": "Japanese"}


def ru_plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def group(n: int, sep: str) -> str:
    return f"{n:,}".replace(",", sep)


# key -> (English format, {lang: function(values) -> text}); values are the captured strings of the English slots
TEMPLATES: Dict[str, Tuple[str, Dict[str, Callable[[Dict[str, str]], str]]]] = {
    "files": ("{n} files changed", {
        "vi": lambda v: f"{v['n']} tệp đã thay đổi",
        "ru": lambda v: f"{v['n']} {ru_plural(int(v['n']), 'файл изменён', 'файла изменено', 'файлов изменено')}",
        "ja": lambda v: f"{v['n']} 個のファイルが変更されました"}),
    "page": ("Page {a} of {b}", {
        "vi": lambda v: f"Trang {v['a']} trên {v['b']}",
        "ru": lambda v: f"Страница {v['a']} из {v['b']}",
        "ja": lambda v: f"{v['b']}ページ中{v['a']}ページ目"}),                  # word-order swap
    "saved": ("Saved {n} items", {
        "vi": lambda v: f"Đã lưu {v['n']} mục",
        "ru": lambda v: f"Сохранено {v['n']} {ru_plural(int(v['n']), 'элемент', 'элемента', 'элементов')}",
        "ja": lambda v: f"{v['n']} 件を保存しました"}),
    "results": ("{n} results found", {                                            # thousands separators differ by locale
        "vi": lambda v: f"Tìm thấy {group(int(v['n'].replace(',', '')), '.')} kết quả",
        "ru": lambda v: f"Найдено результатов: {group(int(v['n'].replace(',', '')), chr(160))}",
        "ja": lambda v: f"{v['n']} 件の結果が見つかりました"}),
    "open": ("Open {name}", {
        "vi": lambda v: f"Mở {v['name']}",
        "ru": lambda v: f"Открыть {v['name']}",
        "ja": lambda v: f"{v['name']} を開く"}),
    "linecol": ("Line {l}, Column {c}", {
        "vi": lambda v: f"Dòng {v['l']}, Cột {v['c']}",
        "ru": lambda v: f"Строка {v['l']}, столбец {v['c']}",
        "ja": lambda v: f"{v['l']} 行、{v['c']} 列"}),
    "ago": ("{n} minutes ago", {
        "vi": lambda v: f"{v['n']} phút trước",
        "ru": lambda v: f"{v['n']} {ru_plural(int(v['n']), 'минуту', 'минуты', 'минут')} назад",
        "ja": lambda v: f"{v['n']} 分前"}),
}
STATIC = {"Settings": ("Cài đặt", "Настройки", "設定"), "Save": ("Lưu", "Сохранить", "保存"),
          "Close": ("Đóng", "Закрыть", "閉じる"), "Undo": ("Hoàn tác", "Отменить", "元に戻す"),
          "Redo": ("Làm lại", "Повторить", "やり直し"), "Copy": ("Sao chép", "Копировать", "コピー"),
          "Paste": ("Dán", "Вставить", "貼り付け"), "Find": ("Tìm", "Найти", "検索"),
          "Replace": ("Thay thế", "Заменить", "置換"), "Help": ("Trợ giúp", "Справка", "ヘルプ"),
          "About": ("Giới thiệu", "О программе", "バージョン情報"), "Export": ("Xuất", "Экспорт", "エクスポート")}
ADV_LANGS = {"vi": "Vietnamese", "fr": "French", "ru": "Russian", "ja": "Japanese", "ko": "Korean"}
_EXIT = {"vi": ("Mã thoát {n}", " (thành công)", " (lỗi)"), "fr": ("Code de sortie {n}", " (succès)", " (erreur)"),
         "ru": ("Код выхода {n}", " (успешно)", " (ошибка)"), "ja": ("終了コード{n}", "（成功）", "（エラー）"),
         "ko": ("종료 코드 {n}", " (성공)", " (오류)")}
_HTTP = {"404": {"vi": "không tìm thấy", "fr": "introuvable", "ru": "не найдено", "ja": "見つかりません", "ko": "찾을 수 없음"},
         "500": {"vi": "lỗi máy chủ", "fr": "erreur du serveur", "ru": "ошибка сервера", "ja": "サーバーエラー", "ko": "서버 오류"},
         "403": {"vi": "bị cấm", "fr": "interdit", "ru": "запрещено", "ja": "禁止", "ko": "금지됨"}}


def _exit_code(lang: str) -> Callable[[Dict[str, str]], str]:
    fmt, zero, one = _EXIT[lang]
    return lambda v: fmt.format(n=v["n"]) + {"0": zero, "1": one}.get(v["n"], "")


def _http_error(lang: str) -> Callable[[Dict[str, str]], str]:
    return lambda v: f"HTTP {v['n']} ({_HTTP[v['n']][lang]})"


# Same shape as TEMPLATES, only used by the "adversarial" stream (its random draws do not change the other streams).
ADVERSARIAL: Dict[str, Tuple[str, Dict[str, Callable[[Dict[str, str]], str]]]] = {
    "selected": ("{n} selected", {
        "vi": lambda v: f"Đã chọn {v['n']}",
        "fr": lambda v: f"{v['n']} " + ("fichier sélectionné" if int(v["n"]) < 2 else "fichiers sélectionnés"),
        "ru": lambda v: f"{ru_plural(int(v['n']), 'Выбран', 'Выбрано', 'Выбрано')} {v['n']} "
                        f"{ru_plural(int(v['n']), 'файл', 'файла', 'файлов')}",
        "ja": lambda v: f"{v['n']}個を選択中",
        "ko": lambda v: f"{v['n']}개 선택됨"}),
    "found": ("Matches: {n}", {
        "vi": lambda v: "Không có kết quả nào (0)" if v["n"] == "0" else f"Có {v['n']} kết quả",
        "fr": lambda v: "Aucun résultat (0)" if v["n"] == "0" else f"Résultats : {v['n']}",
        "ru": lambda v: "Ничего не найдено (0)" if v["n"] == "0" else f"Совпадений: {v['n']}",
        "ja": lambda v: "一致なし（0件）" if v["n"] == "0" else f"{v['n']}件一致",
        "ko": lambda v: "결과 없음 (0)" if v["n"] == "0" else f"결과 {v['n']}개"}),
    "exit_code": ("Exit code {n}", {lang: _exit_code(lang) for lang in ADV_LANGS}),
    "delete_file": ("Delete {name}", {
        "vi": lambda v: f"Xóa {v['name']}",
        "fr": lambda v: f"Supprimer {v['name']}",
        "ru": lambda v: f"Удалить {v['name']}",
        "ja": lambda v: f"{v['name']}を削除",
        "ko": lambda v: f"{v['name']}{'를' if v['name'].endswith(('.pdf', '.exe')) else '을'} 삭제"}),
    "http_error": ("HTTP error {n}", {lang: _http_error(lang) for lang in ADV_LANGS}),      # unsolved: any value may matter
}
LANG_INDEX = {"vi": 0, "ru": 1, "ja": 2}
NAMES = ["report.docx", "notes.txt", "main.py", "budget.xlsx", "photo.png", "setup.exe", "readme.md", "data.csv"]


def _regex_of(fmt: str) -> "re.Pattern[str]":
    out, last = "", 0
    for m in re.finditer(r"\{(\w+)\}", fmt):
        out += re.escape(fmt[last:m.start()])
        pattern = r"[\w.\-]+" if m.group(1) == "name" else r"[\d,]+"
        out += f"(?P<{m.group(1)}>{pattern})"
        last = m.end()
    return re.compile("^" + out + re.escape(fmt[last:]) + "$")


_PATTERNS = {k: (_regex_of(fmt), fns) for k, (fmt, fns) in {**TEMPLATES, **ADVERSARIAL}.items()}


class FakeEngine:
    """Deterministic rule-based 'engine'. Counts calls. Unknown text -> '<lang>:<text>' (still deterministic)."""

    def __init__(self):
        self.calls = 0
        self.log: List[str] = []

    def __call__(self, text: str, source: str, target: str) -> str:
        self.calls += 1
        self.log.append(text)
        return self.translate(text, target)

    @staticmethod
    def translate(text: str, lang: str) -> str:
        lines = []
        for line in text.split("\n"):
            lines.append(FakeEngine._one(line, lang))
        return "\n".join(lines)

    @staticmethod
    def _one(text: str, lang: str) -> str:
        if text in STATIC:
            return STATIC[text][LANG_INDEX[lang]]
        for rx, fns in _PATTERNS.values():
            m = rx.match(text)
            if m:
                return fns[lang](m.groupdict())
        return f"{lang}:{text}"


def family_of(text: str) -> str:
    if text in STATIC:
        return "static"
    for key, (rx, _fns) in _PATTERNS.items():
        if rx.match(text):
            return key
    return "other"


def make_stream(kind: str, n: int, seed: int) -> List[str]:
    rng = random.Random(seed)
    keys = list(TEMPLATES)
    statics = list(STATIC)
    weights_t = [1 / (i + 1) for i in range(len(keys))]          # Zipf-like: a few templates dominate
    weights_s = [1 / (i + 1) for i in range(len(statics))]

    def templated() -> str:
        key = rng.choices(keys, weights_t)[0]
        fmt = TEMPLATES[key][0]
        vals = {}
        for slot in re.findall(r"\{(\w+)\}", fmt):
            if slot == "name":
                vals[slot] = rng.choice(NAMES)
            elif key == "results":
                vals[slot] = f"{rng.choice([3, 12, 87, 450, 1234, 9876, 12345, 250000]):,}"
            elif key in ("files", "saved", "ago"):
                vals[slot] = str(rng.choice([1, 2, 3, 4, 5, 11, 12, 21, 22, 25, 101, 112]))
            else:
                vals[slot] = str(rng.randint(1, 120))
        return fmt.format(**vals)

    out = []
    for _ in range(n):
        if kind == "static":
            out.append(rng.choices(statics, weights_s)[0])
        elif kind == "templated":
            out.append(templated())
        elif kind == "mixed":
            out.append(templated() if rng.random() < 0.6 else rng.choices(statics, weights_s)[0])
        else:
            raise ValueError(kind)
    return out


def make_adversarial_stream(n: int, seed: int) -> List[str]:
    rng = random.Random(seed)
    names = NAMES + ["invoice.pdf", "manual.pdf"]
    out = []
    for _ in range(n):
        key = rng.choice(list(ADVERSARIAL))
        value = rng.choice(list(_HTTP)) if key == "http_error" else str(rng.choice([0, 1, 2, 3, 5, 11, 12, 21, 22, 25, 101]))
        out.append(ADVERSARIAL[key][0].format(n=value, name=rng.choice(names)))
    return out


def _percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def replay(stream: Sequence[str], lang: str) -> Tuple[Dict[str, object], list]:
    name = ADV_LANGS.get(lang) or LANGS[lang]
    truth_engine = FakeEngine()
    truth = [truth_engine(t, "auto", lang) for t in stream]

    def run(with_tm: bool):
        eng = FakeEngine()
        tm = TranslationMemory(None) if with_tm else None
        tr = HybridTranslator(Glossary(data={}), backend=eng, tm=tm, limiter=RateLimiter(rate=1e9))
        outputs, from_tm, times = [], [], []
        for text in stream:
            t0 = time.perf_counter()
            r = tr.translate_one(text, name)
            dt = (time.perf_counter() - t0) * 1e6
            outputs.append(r.translated)
            was_tm = getattr(r, "engine_label", "") == "Memory"
            from_tm.append(was_tm)
            if was_tm or r.source.name.lower() == "cache":
                times.append(dt)
        return eng.calls, outputs, from_tm, times, eng.log

    calls_cache, out_cache, _, t_cache, log_cache = run(False)
    calls_tm, out_tm, from_tm, t_tm, log_tm = run(True)
    n = len(stream)
    agree_cache = sum(1 for a, b in zip(out_cache, truth) if a == b)
    agree_tm = sum(1 for a, b in zip(out_tm, truth) if a == b)
    tm_answered = sum(from_tm)
    wrong = [(s, o, t) for s, o, t, f in zip(stream, out_tm, truth, from_tm) if f and o != t]
    lo, hi = stats.wilson(len(wrong), tm_answered)
    fam: Dict[str, Dict[str, int]] = {}
    for text in stream:
        fam.setdefault(family_of(text), {"lines": 0, "calls_cache_only": 0, "calls_cache_plus_tm": 0, "wrong_reuse": 0})["lines"] += 1
    for text in log_cache:
        fam[family_of(text)]["calls_cache_only"] += 1
    for text in log_tm:
        fam[family_of(text)]["calls_cache_plus_tm"] += 1
    for src, _o, _t in wrong:
        fam[family_of(src)]["wrong_reuse"] += 1
    return {
        "families": fam,
        "lang": lang, "lines": n, "unique_lines": len(set(stream)),
        "calls_always": n, "calls_cache_only": calls_cache, "calls_cache_plus_tm": calls_tm,
        "reduction_vs_always": round(1 - calls_tm / n, 4),
        "reduction_vs_cache_only": round(1 - calls_tm / calls_cache, 4) if calls_cache else None,
        "agreement_cache_only": round(agree_cache / n, 4), "agreement_cache_plus_tm": round(agree_tm / n, 4),
        "tm_answered": tm_answered, "wrong_reuse": len(wrong),
        "wrong_reuse_rate": round(len(wrong) / tm_answered, 4) if tm_answered else None,
        "wrong_reuse_ci95_lo": None if lo is None else round(lo, 4), "wrong_reuse_ci95_hi": None if hi is None else round(hi, 4),
        "overhead_us_p50_cache_only": None if not t_cache else round(_percentile(t_cache, 0.5), 1),
        "overhead_us_p50_cache_plus_tm": None if not t_tm else round(_percentile(t_tm, 0.5), 1),
        "overhead_us_p95_cache_plus_tm": None if not t_tm else round(_percentile(t_tm, 0.95), 1),
    }, wrong


def classify_wrong(source: str, lang: str) -> str:
    """Failure taxonomy of a wrong reuse (X6): which template family and which mechanism is the likely cause."""
    for key, (rx, _fns) in _PATTERNS.items():
        if rx.match(source):
            if key == "results":
                return "number_format"
            if key == "page" and lang == "ja":
                return "word_order"
            if key in ADVERSARIAL:
                return f"adversarial:{key}"
            if key in ("files", "saved", "ago") and lang == "ru":
                return "plural_category"
            return f"other:{key}"
    return "other:untemplated"


def execute(seed: int, quick: bool, out_dir: Optional[Path] = None, stream_path: Optional[Path] = None) -> Path:
    n = 300 if quick else 2000
    rows, taxonomy, examples, fam_rows = [], {}, [], []
    streams = {kind: make_stream(kind, n, seed) for kind in ("static", "templated", "mixed")}
    streams["adversarial"] = make_adversarial_stream(n, seed)
    if stream_path is not None:
        lines = [ln.strip() for ln in Path(stream_path).read_text(encoding="utf-8").splitlines() if ln.strip()]
        streams = {"owner_stream": lines}
    for kind, stream in streams.items():
        for lang in (ADV_LANGS if kind == "adversarial" else LANGS):
            row, wrong = replay(stream, lang)
            for family, c in sorted(row.pop("families").items()):
                fam_rows.append({"stream": kind, "lang": lang, "family": family, **c,
                                 "calls_saved_by_tm": c["calls_cache_only"] - c["calls_cache_plus_tm"]})
            rows.append({"stream": kind, **row})
            for src, got, ref in wrong:
                cat = classify_wrong(src, lang)
                key = f"{kind}/{lang}/{cat}"
                taxonomy[key] = taxonomy.get(key, 0) + 1
                if len(examples) < 40 and not any(e["category"] == cat and e["lang"] == lang for e in examples):
                    examples.append({"stream": kind, "lang": lang, "category": cat, "source": src, "memory": got, "reference": ref})
    meta = provenance()
    meta.update({"seed": seed, "quick": quick, "lines_per_stream": n})
    payload = {
        "limits": ("The fake engine implements rules written by the experimenter; this measures the memory's mechanism under "
                   "those rules, not any real engine. Streams are generated (Zipf-weighted templates), not captured from use. The adversarial stream was written "
                   "together with the fix it checks; its http_error family is a known unsolved case."),
        "wrong_reuse_taxonomy": dict(sorted(taxonomy.items())), "wrong_reuse_examples": examples,
    }
    return write_result("x2_translation_memory", meta, payload, {"replay": rows, "by_family": fam_rows}, BANNER, out_dir)
