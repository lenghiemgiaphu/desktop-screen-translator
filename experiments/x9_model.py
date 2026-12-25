"""X9 - the neural part: a verifier that reads the English label and a label of the screen together (RQ8). Needs ``torch`` and ``transformers``.

    python -m experiments.x9_model train --po-dir <po> --models <models> --seed 1

The encoder of X7 turns each label into one vector, and in one vector "Minimum GOP size" and "Maximum GOP size" are almost the same. A model that sees
both texts at once can compare them word by word. It starts from the encoder of X7 with the same seed and learns from the nine training programs:
a label with its own translation is right, the same label with the most similar *other* labels around it is wrong. Those are the mistakes of X7.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch

from experiments import x7_guide as x7
from experiments import x7_model
from experiments.x9_verify import CONFIG, Pair

MAX_TOKENS = 48
LABELS_PER_STEP = 32
PART = 24                                            # pairs computed together; similar lengths, so little padding


class Verifier:
    def __init__(self, folder: Path, start: Path, weights: Optional[Path] = None):
        """``start``: weights of the X7 encoder; ``weights``: those of a trained verifier."""
        encoder = x7_model.Encoder(folder, start)
        self.tokenizer, self.model = encoder.tokenizer, encoder.model
        self.head = torch.nn.Linear(self.model.config.hidden_size, 1)
        torch.nn.init.normal_(self.head.weight, 0, 0.02)
        torch.nn.init.zeros_(self.head.bias)
        if weights is not None:
            saved = torch.load(weights, weights_only=True)
            self.head.load_state_dict(saved["head"])
            missing = self.model.load_state_dict(saved["model"], strict=False).missing_keys
            if any(not k.startswith("embeddings.") for k in missing):
                raise ValueError("the trained weights do not fit the model")
        self.model.eval()

    def forward(self, pairs: Sequence[Pair]) -> torch.Tensor:
        """Log-odds that both labels name the same control."""
        batch = self.tokenizer([p[0] for p in pairs], [p[1] for p in pairs], return_tensors="pt", padding=True, truncation=True, max_length=MAX_TOKENS)
        with torch.autocast("cpu", torch.bfloat16):
            hidden = self.model(**batch).last_hidden_state.float()
        mask = batch["attention_mask"][:, :, None].float()
        return self.head((hidden * mask).sum(1) / mask.sum(1))[:, 0]

    @torch.no_grad()
    def __call__(self, pairs: Sequence[Pair]) -> Dict[Pair, float]:
        self.model.eval()
        ordered = sorted(set(pairs), key=lambda p: (len(p[0]) + len(p[1]), p))
        out: Dict[Pair, float] = {}
        for i in range(0, len(ordered), 256):
            out.update(zip(ordered[i:i + 256], self.forward(ordered[i:i + 256]).tolist()))
        return out

    def save(self, path: Path) -> None:
        torch.save({"model": {k: v for k, v in self.model.state_dict().items() if not k.startswith("embeddings.")}, "head": self.head.state_dict()}, path)


class Models(x7_model.Models):
    """The encoders of X7 and the verifiers, all checked against pinned hashes. The translation models are not needed."""

    def __init__(self, folder: Path, encoder_config: dict, config: dict):
        super().__init__(folder, {**encoder_config, "downloads": {"e5": encoder_config["downloads"]["e5"]}})
        self.pinned = config["verifier_sha256"]
        self._verifiers: Dict[int, Verifier] = {}

    def verifier(self, seed: int) -> Verifier:
        if seed not in self._verifiers:
            path = self.folder / f"verifier-{seed}.pt"
            if x7_model._sha256(path) != self.pinned.get(str(seed)):
                raise ValueError(f"{path.name} differs from the pinned SHA-256")
            self._verifiers[seed] = Verifier(self.folder / "e5", self.folder / f"tuned-{seed}.pt", path)
        return self._verifiers[seed]

    def time_per_answer(self, seed: int, repeats: int = 50) -> float:
        """Median seconds that the verifier adds to one instruction, on this CPU."""
        verifier, taken = self.verifier(seed), []
        for i in range(repeats):
            started = time.perf_counter()
            verifier([(f"Label number {i}", f"Label {i}")])
            taken.append(time.perf_counter() - started)
        return round(sorted(taken)[repeats // 2], 4)


# ---------------------------------------------------------------------------------------------------- training
def make_groups(files: Sequence[Sequence[x7.Label]], vectors: Dict[str, np.ndarray], rng: random.Random, wrong: int) -> List[List[Pair]]:
    """For every label its own translation, then the ``wrong`` most similar others of a screen placed at random around it."""
    groups = []
    for labels in files:
        english = np.stack([vectors[label.english] for label in labels])
        local = np.stack([vectors[label.local] for label in labels])
        for i, label in enumerate(labels):
            first = max(0, min(len(labels) - x7.SCREEN - 1, i - rng.randrange(x7.SCREEN + 1)))
            others = np.array([j for j in range(first, min(len(labels), first + x7.SCREEN + 1)) if j != i])
            nearest = others[np.argsort(-(local[others] @ english[i]))[:wrong]]
            groups.append([(label.english, label.local), *((label.english, labels[j].local) for j in nearest)])
    rng.shuffle(groups)
    return groups


def train(verifier: Verifier, files: Sequence[Sequence[x7.Label]], vectors: Dict[str, np.ndarray], seed: int, config: dict) -> None:
    """The learning rate rises for the first tenth of the steps and then falls to zero; the new last layer learns ten times faster."""
    rng = random.Random(seed)
    for p in verifier.model.embeddings.parameters():
        p.requires_grad = False
    weights = [p for p in verifier.model.parameters() if p.requires_grad]
    optimiser = torch.optim.AdamW([{"params": weights, "times": 1.0}, {"params": verifier.head.parameters(), "times": 10.0}], lr=config["rate"], weight_decay=0.01)
    steps: List[List[List[Pair]]] = []
    for _ in range(config["epochs"]):
        groups = make_groups(files, vectors, rng, config["wrong_per_label"])
        steps += [groups[i:i + LABELS_PER_STEP] for i in range(0, len(groups), LABELS_PER_STEP)]
    warm, started, losses = max(1, len(steps) // 10), time.perf_counter(), []
    verifier.model.train()
    for step, part in enumerate(steps, start=1):
        for group in optimiser.param_groups:
            group["lr"] = config["rate"] * group["times"] * min(step / warm, (len(steps) - step + 1) / max(1, len(steps) - warm))
        pairs: List[Tuple[Pair, float]] = [(pair, float(k == 0)) for one in part for k, pair in enumerate(one)]
        pairs.sort(key=lambda x: len(x[0][0]) + len(x[0][1]))
        logits = torch.cat([verifier.forward([p for p, _ in pairs[i:i + PART]]) for i in range(0, len(pairs), PART)])
        loss = torch.nn.functional.binary_cross_entropy_with_logits(logits, torch.tensor([right for _, right in pairs]))
        loss.backward()
        torch.nn.utils.clip_grad_norm_(weights, 1.0)
        optimiser.step()
        optimiser.zero_grad()
        losses.append(loss.item())
        if step % 200 == 0:
            print(f"seed {seed} step {step} of {len(steps)}: loss {sum(losses[-200:]) / 200:.4f}, {time.perf_counter() - started:.0f} s", flush=True)
    verifier.model.eval()


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("train",))
    ap.add_argument("--po-dir", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    files = x7_model.training_files(args.po_dir, x7.split_programs(x7.load_programs()))
    start = args.models / f"tuned-{args.seed}.pt"
    torch.manual_seed(args.seed)                                             # for the last layer, which starts at random, and for dropout
    verifier = Verifier(args.models / "e5", start)
    vectors = x7_model.Encoder(args.models / "e5", start).encode([t for labels in files for label in labels for t in (label.english, label.local)])
    train(verifier, files, vectors, args.seed, config)
    path = args.models / f"verifier-{args.seed}.pt"
    verifier.save(path)
    print(path.name, x7_model._sha256(path))                                 # goes into the configuration
    return 0


if __name__ == "__main__":
    sys.exit(main())
