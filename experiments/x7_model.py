"""X7 - the parts that need a neural network: encoder, its training, offline translation (RQ6). Needs ``torch`` and ``transformers``.

    pip install "torch==2.16.0" "transformers==5.27.1" sentencepiece          # versions of the reported runs; not needed by the app
    python -m experiments.x7_model fetch --models <models>                      # about 3.5 GB, checked against pinned hashes
    python -m experiments.x7_model train --po-dir <po> --models <models> --seed 1

``<models>`` lies outside the repository and holds the pinned downloads ``e5``, ``opus-mt-en-vi``, ``opus-mt-en-zh``, ``nllb`` (repository, revision and
SHA-256 in ``configs/x7_guide.json``) and receives ``tuned-<seed>.pt``.

Training pulls the vector of an English label towards the vector of its translation and away from the translations of the labels around it in the
same program (symmetric InfoNCE). Neighbours are the hard and the useful negatives: they are what else is on the screen.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
import transformers
from transformers import AutoModel, AutoModelForSeq2SeqLM, AutoTokenizer

from experiments import x7_guide as x7

PREFIX = "query: "                                   # the model card asks for it on both sides of a symmetric task
BATCH = 128
MIN_BATCH = 16
MAX_TOKENS = 32
# translator -> language -> (folder, language code of the model); Opus-MT for Chinese writes several forms and is told which by a first word
TRANSLATORS = {"opus": {"vi": ("opus-mt-en-vi", ""), "zh_CN": ("opus-mt-en-zh", ">>cmn_Hans<< ")},
               "nllb": {lang: ("nllb", code) for lang, code in (
                   ("vi", "vie_Latn"), ("zh_CN", "zho_Hans"),
                   ("ja", "jpn_Jpan"), ("ko", "kor_Hang"), ("fr", "fra_Latn"), ("de", "deu_Latn"), ("es", "spa_Latn"), ("ru", "rus_Cyrl"))}}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(folder: Path, config: dict) -> None:
    for name, info in config["downloads"].items():
        for file, expected in info["sha256"].items():
            path = folder / name / file
            if path.is_file() and _sha256(path) == expected:
                continue
            revision = info.get("weights_revision", info["revision"]) if file == "model.safetensors" else info["revision"]
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://huggingface.co/{info['repository']}/resolve/{revision}/{file}"
            # a fixed https host, and the content is checked against a pinned SHA-256 below
            with urllib.request.urlopen(url, timeout=90) as reply, path.open("wb") as fh:  # nosec B310
                shutil.copyfileobj(reply, fh)
            if _sha256(path) != expected:
                path.unlink()
                raise ValueError(f"{name}/{file}: the download does not match the pinned SHA-256")


class Encoder:
    def __init__(self, folder: Path, weights: Optional[Path] = None):
        # B615 asks for a pinned revision; these folders are local and Models has checked their SHA-256
        self.tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)  # nosec B615
        self.model = AutoModel.from_pretrained(folder, local_files_only=True)  # nosec B615
        if weights is not None:
            missing = self.model.load_state_dict(torch.load(weights, weights_only=True), strict=False).missing_keys
            if any(not k.startswith("embeddings.") for k in missing):
                raise ValueError("the trained weights do not fit the model")
        self.model.eval()

    def forward(self, texts: Sequence[str]) -> torch.Tensor:
        """Unit vectors: the mean of the token vectors, as on the model card."""
        batch = self.tokenizer([PREFIX + t for t in texts], return_tensors="pt", padding=True, truncation=True, max_length=MAX_TOKENS)
        with torch.autocast("cpu", torch.bfloat16):
            hidden = self.model(**batch).last_hidden_state
        mask = batch["attention_mask"][:, :, None].float()
        return torch.nn.functional.normalize((hidden.float() * mask).sum(1) / mask.sum(1), dim=1)

    def forward_in_parts(self, texts: Sequence[str], size: int = 64) -> torch.Tensor:
        """The same vectors as :meth:`forward`, with texts of similar length together: about a quarter less time, because less padding is computed."""
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        vectors = torch.cat([self.forward([texts[i] for i in order[a:a + size]]) for a in range(0, len(order), size)])
        return vectors[torch.argsort(torch.tensor(order))]

    @torch.no_grad()
    def encode(self, texts: Sequence[str]) -> Dict[str, np.ndarray]:
        self.model.eval()
        ordered = sorted(set(texts), key=lambda t: (len(t), t))              # equal lengths together: little padding
        out: Dict[str, np.ndarray] = {}
        for i in range(0, len(ordered), 256):
            part = ordered[i:i + 256]
            out.update(zip(part, self.forward(part).numpy()))
        return out

    def arm(self, labels: Sequence[x7.Label], translation: Optional[Dict[str, str]] = None) -> x7.Arm:
        """Cosine between the English label (or its ``translation``) and the labels on the screen."""
        def wanted(label: x7.Label) -> str:
            return translation[label.term] if translation else label.english
        vectors = self.encode([t for label in labels for t in (wanted(label), label.local)])

        def arm(block: x7.Block) -> np.ndarray:
            return np.stack([vectors[wanted(b)] for b in block[:-1]]) @ np.stack([vectors[b.local] for b in block]).T
        return arm


class Models:
    def __init__(self, folder: Path, config: dict):
        self.folder, self.config = folder, config
        self._encoders: Dict[Optional[int], Encoder] = {}
        for name, info in config["downloads"].items():
            for file, expected in info["sha256"].items():
                if _sha256(folder / name / file) != expected:
                    raise ValueError(f"{name}/{file} differs from the pinned SHA-256")

    def versions(self) -> dict:
        return {"torch": torch.__version__, "transformers": transformers.__version__}

    def encoder(self, seed: Optional[int]) -> Encoder:
        """The published encoder, or with a ``seed`` the trained one, whose weights are pinned like the downloads."""
        if seed not in self._encoders:
            weights = None if seed is None else self.folder / f"tuned-{seed}.pt"
            if weights is not None and _sha256(weights) != self.config["tuned_sha256"].get(str(seed)):
                raise ValueError(f"{weights.name} differs from the pinned SHA-256")
            self._encoders[seed] = Encoder(self.folder / "e5", weights)
        return self._encoders[seed]

    @torch.no_grad()
    def translate(self, texts: Sequence[str], lang: str, translator: str) -> Dict[str, str]:
        """Beam search with 4 beams. Answers are kept in the models folder, because translating all labels takes minutes."""
        kept = self.folder / f"translated-{translator}-{lang}.json"
        out: Dict[str, str] = json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else {}
        ordered = sorted(set(texts) - set(out), key=lambda t: (len(t), t))
        if ordered:
            name, code = TRANSLATORS[translator][lang]
            tokenizer = AutoTokenizer.from_pretrained(self.folder / name, local_files_only=True)  # nosec B615
            model = AutoModelForSeq2SeqLM.from_pretrained(self.folder / name, local_files_only=True).eval()  # nosec B615
            first = {"forced_bos_token_id": tokenizer.convert_tokens_to_ids(code)} if translator == "nllb" else {}
            for i in range(0, len(ordered), 64):
                part = ordered[i:i + 64]
                batch = tokenizer(part if first else [code + t for t in part], return_tensors="pt", padding=True)
                with torch.autocast("cpu", torch.bfloat16):
                    made = model.generate(**batch, num_beams=4, max_length=MAX_TOKENS, **first)
                out.update(zip(part, (x7.pilot.strip_marks(t) for t in tokenizer.batch_decode(made, skip_special_tokens=True))))
            kept.write_text(json.dumps(out, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
        return {t: out[t] for t in texts}

    def time_per_screen(self, seed: int, repeats: int = 50) -> float:
        """Median seconds to encode one instruction and 30 labels, all new, on this CPU."""
        encoder, taken = self.encoder(seed), []
        for i in range(repeats):
            started = time.perf_counter()
            encoder.encode([f"Label number {i} {j}" for j in range(x7.SCREEN + 1)])
            taken.append(time.perf_counter() - started)
        return round(sorted(taken)[repeats // 2], 4)


# ---------------------------------------------------------------------------------------------------- training
def make_batches(files: Sequence[Sequence[x7.Label]], rng: random.Random) -> List[List[Tuple[str, str]]]:
    """Runs of neighbours of one program and language, cut at a new random offset in every epoch, in random order."""
    batches = []
    for labels in files:
        pairs = [(label.english, label.local) for label in labels]
        cuts = [0, *range(rng.randrange(1, BATCH + 1), len(pairs), BATCH), len(pairs)]
        batches += [pairs[a:b] for a, b in zip(cuts, cuts[1:]) if b - a >= MIN_BATCH]
    rng.shuffle(batches)
    return batches


def contrastive_loss(english: torch.Tensor, local: torch.Tensor, temperature: float) -> torch.Tensor:
    logits = english @ local.T / temperature
    own = torch.arange(len(logits))
    return (torch.nn.functional.cross_entropy(logits, own) + torch.nn.functional.cross_entropy(logits.T, own)) / 2


def train(encoder: Encoder, files: Sequence[Sequence[x7.Label]], seed: int, rate: float, planned_epochs: int, stop_after: int, temperature: float,
          after_epoch=lambda epoch: None) -> None:
    """The learning rate rises for the first tenth of ``planned_epochs`` and then falls to zero; ``stop_after`` ends the run earlier."""
    torch.manual_seed(seed)
    rng = random.Random(seed)
    model = encoder.model
    for p in model.embeddings.parameters():                                  # 96 of 118 million weights; most words never occur in the training data
        p.requires_grad = False
    weights = [p for p in model.parameters() if p.requires_grad]
    optimiser = torch.optim.AdamW(weights, lr=rate, weight_decay=0.01, fused=True)
    epochs = [make_batches(files, rng) for _ in range(planned_epochs)]
    total, step = sum(map(len, epochs)), 0
    warm = max(1, total // 10)
    for epoch, batches in enumerate(epochs[:stop_after], start=1):
        model.train()
        started, losses = time.perf_counter(), []
        for batch in batches:
            step += 1
            for group in optimiser.param_groups:
                group["lr"] = rate * min(step / warm, (total - step + 1) / max(1, total - warm))
            vectors = encoder.forward_in_parts([t for side in zip(*batch) for t in side])
            loss = contrastive_loss(vectors[:len(batch)], vectors[len(batch):], temperature)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(weights, 1.0)
            optimiser.step()
            optimiser.zero_grad()
            losses.append(loss.item())
        print(f"seed {seed} rate {rate} epoch {epoch}: loss {sum(losses) / len(losses):.4f}, {len(batches)} steps, {time.perf_counter() - started:.0f} s", flush=True)
        model.eval()
        after_epoch(epoch)


def training_files(po_dir: Path, split: x7.Split) -> List[List[x7.Label]]:
    return [x7.load_labels(po_dir, p, f.stem) for p in split.training for f in sorted((po_dir / p).glob("*.po"))]


def save(encoder: Encoder, path: Path) -> None:
    torch.save({k: v for k, v in encoder.model.state_dict().items() if not k.startswith("embeddings.")}, path)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("fetch", "train", "tune"))
    ap.add_argument("--po-dir", type=Path)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rate", type=float, help="tune: the learning rate to try")
    args = ap.parse_args(argv)
    config = json.loads(x7.CONFIG.read_text(encoding="utf-8"))
    if args.command == "fetch":
        fetch(args.models, config)
        return 0
    if args.po_dir is None:
        ap.error("--po-dir is needed")
    split = x7.split_programs(x7.load_programs())
    files = training_files(args.po_dir, split)
    encoder = Encoder(args.models / "e5")
    if args.command == "train":
        train(encoder, files, args.seed, config["rate"], config["planned_epochs"], config["stop_after"], config["temperature"])
        path = args.models / f"tuned-{args.seed}.pt"
        save(encoder, path)
        print(path.name, _sha256(path))                                      # goes into the configuration
        return 0
    world = x7.World(args.po_dir, split)

    def report(epoch: int) -> None:
        rates = {}
        for lang in x7.LANGS:
            blocks = world.blocks(split.development, lang)
            cases = world.unseen(x7.score(encoder.arm(x7._flat([blocks])), blocks))
            rates[lang] = round(float(cases.right[cases.present].mean()), 4)
        print(json.dumps({"rate": args.rate, "epoch": epoch, "development": rates, "mean": round(sum(rates.values()) / len(rates), 4)}), flush=True)
    report(0)
    train(encoder, files, args.seed, args.rate, config["planned_epochs"], config["planned_epochs"], config["temperature"], report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
