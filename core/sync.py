"""Optional sync-folder support (OneDrive / Dropbox / a network share) and rolling backups. Qt-free.

The working copy stays in the data folder. A *remote copy* ``glossary.json`` lives in the folder the user
chose; the two are merged by entry id + ``updated`` time against the last synced state (the *base*), so a
change made on another computer is never silently overwritten and a deletion only propagates when the other
side did not edit the entry. A side that is missing or empty never deletes anything: an unplugged drive or a cloud
folder that is not mounted yet looks exactly like "everything was deleted". Losing versions of a real conflict are kept in a ``glossary.conflicts-*.json`` file
next to the remote copy. Every write is atomic and keeps ``.bak`` copies; an unreadable remote file aborts
the sync instead of being replaced.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import jsonsafe
from .glossary import Glossary, entry_pair, parse_contexts
from .text_utils import normalize_for_match

Snapshot = Dict[str, dict]


class SyncError(RuntimeError):
    pass


def _parse_time(value) -> datetime:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return datetime.min


def _stamp(entry: dict) -> datetime:
    return max(_parse_time(entry.get("updated")), _parse_time(entry.get("created")))


def _identity(entry: dict) -> Tuple[str, frozenset]:
    _s, text, _t, _tt = entry_pair(entry)
    return normalize_for_match(text), parse_contexts(entry.get("context"))


@dataclass
class MergeResult:
    merged: Snapshot
    conflicts: List[Tuple[str, dict]] = field(default_factory=list)    # (id, losing version)
    added_from_remote: int = 0
    updated_from_remote: int = 0
    deleted_by_remote: int = 0
    reassigned: Dict[str, str] = field(default_factory=dict)           # remote id -> new id (id clash)


def _next_id(existing: Sequence[str], prefix: str = "GL_", width: int = 4) -> str:
    nums = [int(m.group(1)) for k in existing if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", str(k)))]
    return f"{prefix}{(max(nums) if nums else 0) + 1:0{width}d}"


def merge_snapshots(local: Snapshot, remote: Snapshot, base: Optional[Snapshot] = None) -> MergeResult:
    """Three-way merge by entry id. ``base`` is the snapshot both sides had at the last successful sync."""
    base = base or {}
    res = MergeResult(copy.deepcopy(local))
    merged = res.merged
    for rid, rentry in remote.items():
        if not isinstance(rentry, dict):
            continue
        lentry = local.get(rid)
        bentry = base.get(rid)
        if lentry is None:
            if bentry is not None and bentry == rentry:
                continue                                  # we deleted it, remote did not touch it: stays deleted
            if bentry is not None and bentry != rentry:
                merged[rid] = copy.deepcopy(rentry)       # we deleted, remote edited it: the edit wins
                res.updated_from_remote += 1
                continue
            merged[rid] = copy.deepcopy(rentry)
            res.added_from_remote += 1
            continue
        if lentry == rentry:
            continue
        if bentry is None and _identity(lentry) != _identity(rentry):
            new_id = _next_id(list(merged) + list(remote))        # two computers created the same id independently
            merged[new_id] = copy.deepcopy(rentry)
            res.reassigned[rid] = new_id
            res.added_from_remote += 1
            continue
        local_changed = bentry is None or lentry != bentry
        remote_changed = bentry is None or rentry != bentry
        if remote_changed and not local_changed:
            merged[rid] = copy.deepcopy(rentry)
            res.updated_from_remote += 1
        elif local_changed and not remote_changed:
            continue
        else:                                              # both edited: newer wins, the other is kept as a conflict copy
            if _stamp(rentry) > _stamp(lentry):
                res.conflicts.append((rid, copy.deepcopy(lentry)))
                merged[rid] = copy.deepcopy(rentry)
                res.updated_from_remote += 1
            else:
                res.conflicts.append((rid, copy.deepcopy(rentry)))
    for lid in list(merged):
        if lid in remote or lid not in base:
            continue
        # present locally and in base, gone remotely: deleted on the other computer
        if lid in local and local[lid] == base[lid]:
            del merged[lid]
            res.deleted_by_remote += 1
    return res


def _atomic_write_json(path: Path, data, backup: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        if backup and path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak1"))
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_json_object(path: Path) -> Optional[Snapshot]:
    if not path.exists():
        return None
    try:
        data = jsonsafe.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncError(f"{path.name} cannot be read ({type(exc).__name__}); not touching it")
    if not isinstance(data, dict):
        raise SyncError(f"{path.name} is not a glossary file; not touching it")
    return data


@dataclass
class SyncReport:
    changed_local: bool = False
    changed_remote: bool = False
    added: int = 0
    updated: int = 0
    deleted: int = 0
    conflicts: int = 0
    conflict_file: str = ""
    merged: Snapshot = field(default_factory=dict, repr=False)         # what both sides hold after the sync


def external_change(remote_path: Path, last_seen: Optional[Tuple[float, int]]) -> Tuple[bool, Tuple[float, int]]:
    """``(changed since last_seen, (mtime, size))`` - cheap polling for the timer."""
    try:
        st = remote_path.stat()
        sig = (st.st_mtime, st.st_size)
    except OSError:
        sig = (0.0, -1)
    return sig != last_seen, sig


MAX_MERGE_TRIES = 5                          # the user keeps saving while we merge: leave it to the next sync


def base_path_for(data_dir: Path, folder) -> Path:
    """The last synced state belongs to one folder. With the state of another folder, its entries would look deleted here."""
    key = hashlib.sha256(os.path.normcase(os.path.abspath(str(folder))).encode("utf-8")).hexdigest()[:12]
    return Path(data_dir) / f"glossary.sync-base-{key}.json"


def sync_once(glossary: Glossary, remote_path, base_path, now: Callable[[], datetime] = datetime.now) -> SyncReport:
    """Merge the Glossary with the remote copy and write both. Raises :class:`SyncError` (nothing changed) on trouble."""
    remote_path, base_path = Path(remote_path), Path(base_path)
    remote = _read_json_object(remote_path)
    try:
        base = _read_json_object(base_path)
    except SyncError:
        base = None                                        # a damaged base only makes the merge more conservative
    for _ in range(MAX_MERGE_TRIES):
        local = glossary.snapshot()
        # Without a base nothing counts as deleted: the two sides are united.
        res = merge_snapshots(local, remote or {}, base if remote and local else None)
        report = SyncReport(added=res.added_from_remote, updated=res.updated_from_remote, deleted=res.deleted_by_remote,
                            conflicts=len(res.conflicts), merged=res.merged)
        if res.conflicts:
            cf = remote_path.with_name(f"glossary.conflicts-{now().strftime('%Y%m%d-%H%M%S')}.json")
            _atomic_write_json(cf, {rid: entry for rid, entry in res.conflicts}, backup=False)
            report.conflict_file = cf.name
        if res.merged == local:
            break
        if glossary.restore(res.merged, expected=local):   # atomic + rolled back on failure
            report.changed_local = True
            break
    else:
        raise SyncError("the Glossary is being edited; trying again soon")
    if remote != res.merged:
        _atomic_write_json(remote_path, res.merged)
        report.changed_remote = True
    _atomic_write_json(base_path, res.merged, backup=False)
    return report


class SyncWatcher:
    """Decides when to sync. ``run`` belongs on a worker thread: asking for the state of a file on an unreachable network
    share can block for many seconds. A failed sync, or an edit made during one, is synced again at the next call."""

    def __init__(self) -> None:
        self._folder: Optional[Path] = None
        self._local: Optional[Tuple[float, int]] = None
        self._remote: Optional[Tuple[float, int]] = None

    def run(self, glossary: Glossary, folder, data_dir: Path) -> Optional[SyncReport]:
        """``None`` = neither side changed since the last successful sync."""
        folder = Path(folder)
        remote = folder / "glossary.json"
        if folder != self._folder:
            self._folder, self._local, self._remote = folder, None, None
        local_path = glossary.path
        if local_path is None:
            return None
        if not folder.is_dir():                            # writing would create it, e.g. where a drive is not mounted yet
            self._local = self._remote = None
            raise SyncError("the sync folder is not available")
        changed_remote, _ = external_change(remote, self._remote)
        changed_local, _ = external_change(local_path, self._local)
        if not (changed_remote or changed_local):
            return None
        self._local = self._remote = None
        report = sync_once(glossary, remote, base_path_for(data_dir, folder))
        _, remote_sig = external_change(remote, None)
        _, local_sig = external_change(local_path, None)
        if glossary.snapshot() == report.merged:
            self._local, self._remote = local_sig, remote_sig
        return report


# ------------------------------------------------------------------------- backups
BACKUP_PATTERN = re.compile(r"^backup-(\d{8}-\d{6})\.zip$")


def backup_due(last: Optional[datetime], interval_hours: float, now: datetime) -> bool:
    if interval_hours <= 0:
        return False
    return last is None or now - last >= timedelta(hours=interval_hours)


def list_backups(folder: Path) -> List[Path]:
    if not folder.exists():
        return []
    return sorted((p for p in folder.iterdir() if BACKUP_PATTERN.match(p.name)), key=lambda p: p.name)


def last_backup_time(folder: Path) -> Optional[datetime]:
    found = list_backups(folder)
    if not found:
        return None
    m = BACKUP_PATTERN.match(found[-1].name)
    if m is None:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def make_backup(files: Sequence[Path], folder: Path, keep: int = 14, now: Optional[datetime] = None) -> Optional[Path]:
    """Zip the existing ``files`` (glossary, database, study log - never config.json: it holds the device id)."""
    existing = [Path(f) for f in files if Path(f).exists()]
    if not existing:
        return None
    now = now or datetime.now()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"backup-{now.strftime('%Y%m%d-%H%M%S')}.zip"
    fd, tmp = tempfile.mkstemp(dir=str(folder), suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in existing:
                zf.write(f, arcname=f.name)
        os.replace(tmp, target)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    for old in list_backups(folder)[:-max(1, keep)]:
        try:
            old.unlink()
        except OSError:
            pass
    return target


MAX_RESTORE_MEMBERS = 50                    # a backup holds a handful of JSON files
MAX_RESTORE_MEMBER_BYTES = 64 * 1024 * 1024   # per member, measured while decompressing (header sizes can lie)
MAX_RESTORE_TOTAL_BYTES = 256 * 1024 * 1024
MAX_COMPRESSION_RATIO = 1000                # a legitimate JSON backup is nowhere near this; a zip bomb is


def _read_member_capped(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Read a member but stop at ``limit`` bytes: ``info.file_size`` comes from the (forgeable) header."""
    if info.file_size > limit:
        raise SyncError(f"backup member {info.filename!r} is too large ({info.file_size} bytes; limit {limit})")
    if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_COMPRESSION_RATIO:
        raise SyncError(f"backup member {info.filename!r} has a suspicious compression ratio (possible zip bomb)")
    with zf.open(info) as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise SyncError(f"backup member {info.filename!r} is larger than its header claims (possible zip bomb)")
    return data


def restore_backup(archive: Path, dest_folder: Path, names: Optional[Sequence[str]] = None) -> List[str]:
    """Extract (selected) files of a backup into ``dest_folder``; existing files are kept as ``.before-restore``.

    Hardened against zip bombs: member count, per-member and total decompressed size and the compression
    ratio are capped, and the whole archive is validated *before* anything is written, so a refused archive
    changes nothing. Raises :class:`SyncError` (a ``RuntimeError``) for an unsafe or unreadable archive.
    """
    restored: List[str] = []
    try:
        zf_cm = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError) as exc:
        raise SyncError(f"not a readable backup archive: {exc}") from exc
    with zf_cm as zf:
        infos = zf.infolist()
        if len(infos) > MAX_RESTORE_MEMBERS:
            raise SyncError(f"backup has too many entries ({len(infos)}; limit {MAX_RESTORE_MEMBERS})")
        wanted = []
        for info in infos:
            name = info.filename
            if "/" in name or "\\" in name or name.startswith(".") or (names and name not in names) or info.is_dir():
                continue                                     # flat archives only: no path traversal
            wanted.append(info)
        if sum(i.file_size for i in wanted) > MAX_RESTORE_TOTAL_BYTES:
            raise SyncError("backup is too large when decompressed")
        payloads = []
        used = 0
        for info in wanted:                                  # phase 1: read + validate everything in memory
            data = _read_member_capped(zf, info, min(MAX_RESTORE_MEMBER_BYTES, MAX_RESTORE_TOTAL_BYTES - used))
            used += len(data)
            payloads.append((info.filename, data))
        for name, data in payloads:                          # phase 2: write atomically
            target = dest_folder / name
            if target.exists():
                shutil.copy2(target, target.with_name(target.name + ".before-restore"))
            fd, tmp = tempfile.mkstemp(dir=str(dest_folder), suffix=".tmp")
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            restored.append(name)
    return restored
