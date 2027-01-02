#!/usr/bin/env python3
"""Make the browser version of the models that find a control (RQ6, RQ8, RQ10), for ``site/finder.html``. Needs torch, transformers, onnx, onnxscript.

    python scripts/export_finder.py --models <models> --scores <cache> --runtime <onnxruntime-web> --out <new folder>

``<models>`` is the folder of ``experiments/x7_model.py`` with the pinned encoder ``e5``, ``tuned-1.pt`` and ``verifier-1.pt``; ``<cache>`` is the cache of
``experiments/x12_offers.py``, from which the confidence and the limit are fitted exactly as in RQ10; ``<onnxruntime-web>`` is the unpacked npm package.

Two things make the models smaller, and both are checked by ``scripts/check_finder.mjs``:
* Weights are stored in 8 bits, one scale per row. With 4 bits about one screen in eight got other marks, so that was not used.
* Of the 250,000 word pieces only those stay that the seven languages can use: a piece with a letter that never occurs in them cannot occur in their
  labels either, so their labels are cut into the same pieces as before. The rest is split by script, and a visitor loads the scripts that are needed.

The output is not committed (about 115 MB). It is published as ``finder.zip`` in a release of its own; ``scripts/build_site.py`` pins its SHA-256.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
import onnx
import torch
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from experiments import x7_guide as x7  # noqa: E402
from experiments import x9_model  # noqa: E402
from experiments import x9_verify as x9  # noqa: E402
from experiments import x11_unsure as x11  # noqa: E402
from experiments import x12_offers as x12  # noqa: E402

CHECKED = 6                                          # made-up screens per language for the check
SEED = 1                                             # one of the three trained runs of RQ10
LANGS = ("zh_CN", "ja", "ko", "fr", "de", "es", "ru")  # H10b was refuted in Vietnamese, so it is left out
LATIN = set("abcdefghijklmnopqrstuvwxyzàâæçéèêëîïôœùûüÿäößáíñóúªº")          # English, French, German, Spanish
CYRILLIC = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")                          # Russian
MIT = """MIT License

Copyright (c) Microsoft Corporation

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
RUNTIME = ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm")


def script_of(piece: str) -> Optional[str]:
    """The file that holds a word piece, or ``None`` if no label of the seven languages can contain it."""
    found = set()
    for ch in piece:
        if not (ch.isalpha() or unicodedata.category(ch).startswith("M")):
            continue
        name = unicodedata.name(ch, "")
        if ch.lower() in LATIN:
            found.add("latin")
        elif ch.lower() in CYRILLIC:
            found.add("cyrillic")
        elif name.startswith(("CJK", "IDEOGRAPHIC")):
            found.add("han")
        elif name.startswith(("HIRAGANA", "KATAKANA")):
            found.add("kana")
        elif name.startswith("HANGUL"):
            found.add("hangul")
        else:
            return None
    if found == {"han", "kana"}:
        return "kana"                                # Japanese loads both files
    return None if len(found) > 1 else next(iter(found), "latin")            # digits and signs go with the file that is always loaded


def in_8_bits(weights: np.ndarray, axis: int) -> tuple:
    """``(integers, scales)`` with one scale for each index of ``axis``."""
    scale = np.maximum(np.abs(weights).max(axis=1 - axis), 1e-9).astype(np.float32) / 127
    shape = (-1, 1) if axis == 0 else (1, -1)
    return np.clip(np.rint(weights / scale.reshape(shape)), -127, 127).astype(np.int8), scale


class Network(torch.nn.Module):
    """From word vectors to the unit vector of a label, or with ``head`` to the log-odds of a pair of labels."""

    def __init__(self, model: torch.nn.Module, head: Optional[torch.nn.Module]):
        super().__init__()
        self.model, self.head = model, head

    def forward(self, vectors: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        hidden = self.model(inputs_embeds=vectors, attention_mask=mask).last_hidden_state
        weight = mask[:, :, None].to(hidden.dtype)
        mean = (hidden * weight).sum(1) / weight.sum(1)
        return torch.nn.functional.normalize(mean, dim=1) if self.head is None else self.head(mean)[:, 0]


def write_network(network: Network, path: Path) -> None:
    size = network.model.config.hidden_size
    network.eval()
    batch, length = torch.export.Dim("batch", min=1, max=512), torch.export.Dim("length", min=2, max=64)
    made = torch.onnx.export(network, (torch.randn(3, 9, size), torch.ones(3, 9, dtype=torch.int64)), dynamo=True, input_names=["vectors", "mask"],
                             output_names=["out"], dynamic_shapes={"vectors": {0: batch, 1: length}, "mask": {0: batch, 1: length}})
    model = made.model_proto
    used = {name for node in model.graph.node if node.op_type in ("MatMul", "Gemm") for name in node.input}
    kept = []
    for tensor in model.graph.initializer:
        values = numpy_helper.to_array(tensor)
        if tensor.name not in used or values.ndim != 2 or values.size < 10_000:
            kept.append(tensor)
            continue
        axis = int(values.shape[1] != size and values.shape[0] == size)
        whole, scale = in_8_bits(values, axis)
        kept += [numpy_helper.from_array(whole, tensor.name + ".int8"), numpy_helper.from_array(scale, tensor.name + ".scale")]
        model.graph.node.insert(0, helper.make_node("DequantizeLinear", [tensor.name + ".int8", tensor.name + ".scale"], [tensor.name], axis=axis))
    del model.graph.initializer[:]
    model.graph.initializer.extend(kept)
    words = [t for t in model.graph.initializer if t.data_type == TensorProto.FLOAT and np.prod(t.dims) > 1_000_000]
    if words:
        raise ValueError(f"{path.name}: large weights stayed in 32 bits: {[t.name for t in words]}")
    del model.graph.value_info[:]
    for part in (model, model.graph, *model.graph.node, *model.graph.initializer, *model.graph.input, *model.graph.output):
        del part.metadata_props[:]                   # notes of the exporter, with paths of this computer
        part.doc_string = ""
    onnx.checker.check_model(model)
    onnx.save(model, str(path))


def write_pieces(tokenizer_file: Path, vectors: np.ndarray, out: Path) -> Dict[str, int]:
    """``pieces-<script>.json`` (piece, score) and ``vectors-<script>.bin`` (a scale per row as float32, then the rows as int8), in the same order."""
    vocabulary = json.loads(tokenizer_file.read_text(encoding="utf-8"))["model"]["vocab"]
    rows: Dict[str, List[int]] = {}
    for i, (piece, _) in enumerate(vocabulary):
        script = "latin" if i < 4 else script_of(piece)                      # <s>, <pad>, </s> and <unk> come first
        if script:
            rows.setdefault(script, []).append(i)
    whole, scale = in_8_bits(vectors[:len(vocabulary)], 0)
    for script, own in rows.items():
        (out / f"pieces-{script}.json").write_text(json.dumps([vocabulary[i] for i in own], ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
        (out / f"vectors-{script}.bin").write_bytes(scale[own].astype("<f4").tobytes() + whole[own].tobytes())
    return {script: len(own) for script, own in sorted(rows.items())}


def rule(cache: Path, lang: str) -> dict:
    """The confidence of a place as one formula over (similarity, lead, opinion), and its limit: the arm ``verified`` of RQ10."""
    fit, limits, _ = (x11.load(cache, lang, SEED)[g] for g in x11.GROUPS)
    place = x7.fit_confidence(fit.features(3).reshape(-1, 3), fit.hit.reshape(-1).astype(float))
    limit = x11.offer_limit(place(limits.features(3).reshape(-1, 3)).reshape(-1, x11.PLACES), limits, x12.MISS)
    slope = place.weights[:3] / place.scale
    return {"weights": [float(w) for w in slope], "bias": float(place.weights[3] - slope @ place.mean), "limit": limit}


def reference(models: x9_model.Models, folder: Path) -> Dict[str, List[dict]]:
    """Scores of the unchanged models on made-up screens, to measure what the 8 bits change. The labels are the machine translations that X7 keeps in
    ``<models>`` (``translated-nllb-<language>.json``), 31 in alphabetical order at a time, so neighbours are alike. They are no measure of quality."""
    out: Dict[str, List[dict]] = {}
    for lang in LANGS:
        unique = {local.strip().lower(): (english, local.strip()) for english, local in sorted(json.loads(
            (folder / f"translated-nllb-{lang}.json").read_text(encoding="utf-8")).items()) if 0 < len(local.strip()) < 60}
        labels = [x7.Label(english, local, english, local) for english, local in unique.values()]
        blocks = [labels[i * len(labels) // CHECKED:][:x7.SCREEN + 1] for i in range(CHECKED)]
        arm = models.encoder(SEED).arm([label for block in blocks for label in block])
        cases = x11.score(arm, models.verifier(SEED), {str(i): [block] for i, block in enumerate(blocks)})
        out[lang] = [{"labels": [[label.english, label.local] for label in block], "cases": []} for block in blocks]
        for i in range(len(cases.term)):
            out[lang][int(cases.program[i])]["cases"].append({
                "wanted": str(cases.asked[i]), "present": bool(cases.present[i]), "found": cases.found[i].tolist(),
                "features": np.column_stack([cases.similarity[i], cases.lead[i], cases.opinion[i]]).round(5).tolist()})
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("models", "scores", "runtime", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    args = ap.parse_args(argv)
    out = args.out / "finder"
    out.mkdir(parents=True)
    models = x9_model.Models(args.models, json.loads(x7.CONFIG.read_text(encoding="utf-8")), json.loads(x9.CONFIG.read_text(encoding="utf-8")))
    encoder, verifier = models.encoder(SEED), models.verifier(SEED)
    write_network(Network(encoder.model, None), out / "encoder.onnx")
    write_network(Network(verifier.model, verifier.head), out / "verifier.onnx")
    counts = write_pieces(args.models / "e5" / "tokenizer.json", encoder.model.embeddings.word_embeddings.weight.detach().numpy(), out)
    for name in RUNTIME:
        shutil.copyfile(args.runtime / "dist" / name, out / name)
    version = json.loads((args.runtime / "package.json").read_text(encoding="utf-8"))["version"]
    (out / "model.json").write_text(json.dumps({
        "seed": SEED, "size": encoder.model.config.hidden_size, "pieces": counts, "runtime": f"onnxruntime-web {version}",
        "rules": {lang: rule(args.scores, lang) for lang in LANGS}}, indent=1) + "\n", encoding="utf-8", newline="\n")
    (out / "NOTICE.txt").write_text(
        "encoder.onnx, verifier.onnx and vectors-*.bin are derived from intfloat/multilingual-e5-small (MIT licence, Microsoft) and were trained further\n"
        "on public translations of open-source programs: see docs/research/QUESTIONS.md, RQ6 and RQ8.\n"
        f"ort*.mjs and ort*.wasm are onnxruntime-web {version} (MIT licence, Microsoft), unchanged.\n\n" + MIT, encoding="utf-8", newline="\n")
    (args.out / "reference.json").write_text(json.dumps(reference(models, args.models), ensure_ascii=False), encoding="utf-8")       # for the check only
    with zipfile.ZipFile(args.out / "finder.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(out.iterdir()):
            archive.writestr(zipfile.ZipInfo(path.name, (2027, 1, 2, 0, 0, 0)), path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
    print(json.dumps({p.name: p.stat().st_size for p in [*sorted(out.iterdir()), args.out / "finder.zip"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
