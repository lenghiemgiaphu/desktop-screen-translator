"""Translation models that run on this computer: what can be downloaded, and how it is stored.

Every model is an OPUS-MT model (Helsinki-NLP, Apache-2.0) converted to the CTranslate2 format. The catalogue pins the
exact revision, size and SHA-256 of each file, so a file that was changed on the server is refused instead of loaded.
Nothing is downloaded until the user presses the button in Settings. Qt-free.
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import ssl
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

log = logging.getLogger(__name__)

HOST = "https://huggingface.co"
FOLDER = "offline_models"                # inside the data directory of the app
USER_AGENT = "ContextualUITranslator (+https://github.com/)"
CHUNK_BYTES = 256 * 1024
TIMEOUT_S = 30.0


class ModelError(RuntimeError):
    """A download failed. ``reason`` is "network", "damaged" or "disk"."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason


class DownloadCancelled(Exception):
    """The user stopped the download."""


@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class OfflineModel:
    source: str                          # language codes of the app, "zh" stands for both scripts
    target: str
    repo: str
    revision: str
    files: Tuple[ModelFile, ...]
    original: str                        # the model it was converted from
    prefix: str = ""                     # token in front of each sentence; without it a model for several languages talks nonsense
    weak_labels: bool = False            # learned mostly from film subtitles: poor on menus and buttons
    licence: str = "Apache-2.0"

    @property
    def id(self) -> str:
        return f"{self.source}-{self.target}"

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    def url(self, file: ModelFile) -> str:
        return f"{HOST}/{self.repo}/resolve/{self.revision}/{file.name}"


# The weights were compared with a conversion of the original made by hand (2027-01-01): zh-vi is the same file, en-vi has the
# same tensors and lacks one flag that newer converters write.
CATALOGUE: Tuple[OfflineModel, ...] = (
    OfflineModel("en", "vi", "dekthedev/opus-mt-en-vi-ct2-int8", "c22547827b876e8ee939d6a9363965e5c9f769e1", (
        ModelFile("model.bin", 73683276, "53a1d87fbcdfe1b95e51a8da90b673208895fc986507b68dcd4a8031ca54676c"),
        ModelFile("shared_vocabulary.json", 935068, "5f2a279e57b170f567fb605bd44fb40f8ed22f73a06648eefa9b877831e95a3e"),
        ModelFile("config.json", 189, "4244772990e30069563e3ddfb4ad6dc95bdfd2ac3de667ea8858c9b0a8433fa8"),
        ModelFile("source.spm", 808612, "fdd9ab486ca8ea060967105e30db7d8928729c78a67448711d2dd7c3153b37cd"),
        ModelFile("target.spm", 756198, "fb8ad63c818f073c246952c91b2cb1f16aa30728bf51b5c179b8481bc0e20bb5"),
    ), "Helsinki-NLP/opus-mt-en-vi", prefix=">>vie<<"),
    OfflineModel("zh", "vi", "ooeoeo/opus-mt-zh-vi-ct2-float16", "59a5c1aaba6e9ed3766d0e960ca85360c875e445", (
        ModelFile("model.bin", 155502615, "9f78b94fb5fa622a834cbeb3021b4f88055522af34edec6073ee0aa1719f5615"),
        ModelFile("shared_vocabulary.json", 1195902, "acd383a08ad1f6e9f21cb8d3e860f52de1df4ef882be1b043814d7b3c3457592"),
        ModelFile("config.json", 223, "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af"),
        ModelFile("source.spm", 750285, "d617117f90da08f471ef72c649401748a26e9ffb22289986379a9b44f7d8810e"),
        ModelFile("target.spm", 766197, "eb082ee05298800b89d0cfa7101ef9e468b2554459a8e7635cb56cc17d0f3f02"),
    ), "Helsinki-NLP/opus-mt-zh-vi", weak_labels=True),
)


def find(source: str, target: str) -> Optional[OfflineModel]:
    """The model of a language pair. ``zh-CN`` and ``zh-TW`` are both read by the Chinese model."""
    spoken = source.split("-")[0].lower()
    return next((m for m in CATALOGUE if m.source == spoken and m.target == target), None)


class ModelStore:
    """The downloaded models: one folder per language pair."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, model: OfflineModel) -> Path:
        return self.root / model.id

    def is_installed(self, model: OfflineModel) -> bool:
        """Sizes only: the hashes were checked before the folder got its name."""
        folder = self.path(model)
        try:
            return all((folder / f.name).stat().st_size == f.size for f in model.files)
        except OSError:
            return False

    def installed(self) -> List[OfflineModel]:
        return [m for m in CATALOGUE if self.is_installed(m)]

    def delete(self, model: OfflineModel) -> None:
        folder = self.path(model)
        if folder.exists():
            shutil.rmtree(folder)

    def download(self, model: OfflineModel, progress: Callable[[int, int], None] = lambda done, total: None,
                 cancelled: Callable[[], bool] = lambda: False, opener: Optional[Callable] = None) -> None:
        """Fetch and check every file, then give the folder its name. A failure leaves no half model behind."""
        part = self.root / f"{model.id}.{uuid.uuid4().hex[:8]}.part"
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            self._remove_leftovers(model)
            part.mkdir()
            done = 0
            for file in model.files:
                done = self._fetch(model, file, part / file.name, done, progress, cancelled, opener or _open)
            self.delete(model)
            part.rename(self.path(model))
        except OSError as exc:
            raise ModelError("disk", type(exc).__name__) from exc
        finally:
            shutil.rmtree(part, ignore_errors=True)
        log.info("offline model %s installed", model.id)

    def _remove_leftovers(self, model: OfflineModel) -> None:
        """Parts of a download that ended with the program."""
        for old in self.root.glob(f"{model.id}.*.part"):
            shutil.rmtree(old, ignore_errors=True)

    @staticmethod
    def _fetch(model: OfflineModel, file: ModelFile, path: Path, done: int, progress: Callable[[int, int], None],
               cancelled: Callable[[], bool], opener: Callable) -> int:
        digest, size = hashlib.sha256(), 0
        with path.open("wb") as out:
            for block in _blocks(opener, model.url(file)):
                if cancelled():
                    raise DownloadCancelled()
                size += len(block)
                if size > file.size:
                    break
                digest.update(block)
                out.write(block)
                progress(done + size, model.size)
        if size != file.size or digest.hexdigest() != file.sha256:
            raise ModelError("damaged", file.name)
        return done + size


def _open(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=TIMEOUT_S, context=ssl.create_default_context())  # nosec B310


def _blocks(opener: Callable, url: str):
    """The body of ``url``. Only network faults become ``ModelError("network")``; a full disk is reported by the caller."""
    if not url.startswith("https://"):
        raise ValueError("only https downloads are allowed")
    try:
        response = opener(url)
    except (urllib.error.URLError, OSError) as exc:
        raise ModelError("network", type(exc).__name__) from exc
    with response:
        while True:
            try:
                block = response.read(CHUNK_BYTES)
            except OSError as exc:
                raise ModelError("network", type(exc).__name__) from exc
            if not block:
                return
            yield block
