#!/usr/bin/env python3
"""Micro-measurements of the Qt-free v3 code paths (what can be timed without a desktop). Prints Markdown.

GUI budgets (popup first paint, animation frame rate, idle CPU, startup to tray) need a real Windows desktop:
see docs/PERFORMANCE.md and docs/MANUAL_QA.md.
"""
from __future__ import annotations

import platform
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def best_ms(fn, repeat=7, inner=1) -> float:
    runs = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        for _ in range(inner):
            fn()
        runs.append((time.perf_counter() - t0) * 1000.0 / inner)
    return statistics.median(runs)


def import_time_ms() -> float:
    code = "import time; t=time.perf_counter(); import config, core.translator, core.glossary, core.engines.registry, core.srs, core.sync; print((time.perf_counter()-t)*1000)"
    out = [float(subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True).stdout or 0) for _ in range(5)]
    return statistics.median(out)


def main() -> int:
    from PIL import Image
    from core import lens_layout as L
    from core.command_palette import Command, rank
    from core.engines.base import TranslationEngine
    from core.engines.chain import EngineChain
    from core.glossary import Glossary
    from core.glossary_tools import find_duplicates
    from core.sync import merge_snapshots

    rng = random.Random(1)
    words = [f"term{n}" for n in range(6000)]
    data = {f"GL_{i:05d}": {"en": f"{words[i]} item", "vi": f"muc {i}", "src_lang": "en", "context": rng.choice(["ide", "office", "global"])}
            for i in range(5000)}
    g = Glossary(data=dict(data), kind="glossary")
    texts = [f"Open the {words[i]} item now" for i in range(30)]

    class Instant(TranslationEngine):
        id, label, rate = "x", "X", 0.0

        def translate_batch(self, texts, source, target, context=None):
            return ["t"] * len(texts)
    chain = EngineChain([Instant()], use_timeout_thread=False)
    measure = lambda s, size: len(s) * size * 0.55  # noqa: E731
    img = Image.new("RGB", (900, 600), (30, 30, 30))
    blocks = [((20, 15 * i + 5, 300, 18), "Một dòng văn bản đã dịch để vẽ lên màn hình") for i in range(30)]
    cmds = [Command(str(i), t) for i, t in enumerate(["Re-scan", "Save results", "Export Anki CSV", "Toggle pin", "Switch theme",
                                                       "Open Settings", "Open Glossary", "Start studying"] * 2)]
    rows = [("Import of config + core + engines + srs + sync (cold, median of 5 processes)", import_time_ms(), "ms"),
            ("EngineChain.translate_batch overhead, 30 lines, instant fake engine", best_ms(lambda: chain.translate_batch(texts, "auto", "vi"), inner=200), "ms"),
            ("Glossary.term_hints, 30 lines against 5 000 entries", best_ms(lambda: g.term_hints(texts, "vi", "ide"), repeat=5), "ms"),
            ("fit_font_size, one 300x18 box", best_ms(lambda: L.fit_font_size("Một dòng văn bản đã dịch để vẽ", 300, 18, measure), inner=50), "ms"),
            ("build_lens_items, 30 regions on 900x600", best_ms(lambda: L.build_lens_items(blocks, img, (0, 0), 1.25, measure), repeat=5), "ms"),
            ("Command palette rank, 16 commands", best_ms(lambda: rank(cmds, "setings"), inner=100), "ms"),
            ("find_duplicates, 5 000 entries", best_ms(lambda: find_duplicates(data), repeat=3), "ms"),
            ("merge_snapshots (3-way), 5 000 + 5 000 entries", best_ms(lambda: merge_snapshots(data, data, data), repeat=3), "ms")]
    print(f"Platform: {platform.system()} {platform.release()}, Python {platform.python_version()}\n")
    print("| Measurement | Median |\n| :-- | --: |")
    for name, value, unit in rows:
        print(f"| {name} | {value:.3f} {unit} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
