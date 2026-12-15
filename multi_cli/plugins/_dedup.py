"""_dedup.py — дедуп spill-выводов (C6.1, doc/plan/06-integration-metrics.md, doc/state/11-data-formats.md §6).

- sha256-индекс дня: <day>/_dedup.jsonl ({id, channel, sha, ts, lines?})
- повтор идентичного stdout → {dup_of, path: null} + hint (не перечитывать);
- range_refs: повтор идентичного read-среза → {dup_of, lines: [from, to]}
- TTL (dedup.ttl_hours, по умолчанию 0.5ч): запись старше TTL игнорируется —
  оригинал мог быть забыт агентом; тело читается из spill заново.
- секреты (redacts) и raw-bypass не индексируются.
"""
import datetime
import hashlib
import json
from pathlib import Path

from .. import store

INDEX_NAME = "_dedup.jsonl"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _index_path() -> Path:
    return store.day_dir() / INDEX_NAME


def record(id_: str, channel: str, sha: str, lines: list | None = None,
           skip: bool = False, context: str | None = None,
           verdict: str | None = None, counts: dict | None = None) -> None:
    """Добавить запись в индекс дня (молча при ошибке)."""
    if skip:
        return
    rec = {
        "id": id_,
        "channel": channel,
        "sha": sha,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if lines:
        rec["lines"] = lines
    if context is not None:
        rec["context"] = context
    if verdict is not None:
        rec["verdict"] = verdict
    if isinstance(counts, dict):
        rec["counts"] = counts
    try:
        view = store.day_dir() / f"{store.storage_id(id_)}.view"
        rec["view_sha256"] = (hashlib.sha256(view.read_bytes()).hexdigest()
                              if view.is_file() else None)
        store.append_private(_index_path(), json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _load() -> list[dict]:
    p = _index_path()
    if not p.is_file():
        return []
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    out.append(value)
            except json.JSONDecodeError:
                continue
    except (OSError, UnicodeDecodeError):
        return []
    return out


def _fresh(rec: dict, ttl_hours: float) -> bool:
    if ttl_hours <= 0:
        return True  # 0 = индекс-референсы бессрочно
    try:
        ts = datetime.datetime.fromisoformat(rec.get("ts", ""))
        age = datetime.datetime.now(datetime.timezone.utc) - ts
    except (ValueError, TypeError):
        return False
    return age.total_seconds() <= ttl_hours * 3600


def lookup(sha: str, channel: str = "stdout",
           ttl_hours: float = 0.5, current_id: str = "",
           range_refs: bool = True, context: str | None = None) -> dict | None:
    """Найти свежий дубль того же содержимого (последняя запись)."""
    for rec in reversed(_load()):
        if rec.get("sha") != sha or rec.get("channel") != channel:
            continue
        if context is not None and rec.get("context") != context:
            continue
        if rec.get("id") == current_id:
            continue  # перезапуск того же id — не дубль
        if channel == "read" and not range_refs:
            continue
        if not _fresh(rec, ttl_hours):
            continue
        # референс валиден только если тело ещё доступно
        prev = rec.get("id", "")
        if not isinstance(prev, str) or not prev:
            continue
        safe = store.storage_id(prev)
        path = store.day_dir() / f"{safe}.{channel}"
        try:
            # Индекс может указывать на id, перезаписанный позже.
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                continue
        except OSError:
            continue
        return rec
    return None


def candidate_view(rec: dict, sha: str, channel: str) -> tuple[bool, bytes | None]:
    """Snapshot a validated source view under the source ID lock.

    Legacy index records without a view fingerprint cannot safely be reused.
    A busy or changed source falls back to normal processing.
    """
    if "view_sha256" not in rec:
        return False, None
    try:
        prev = rec["id"]
        fd = store.acquire_id_lock(prev)
    except (KeyError, OSError, TypeError):
        return False, None
    if fd is None:
        return False, None
    try:
        stem = store.storage_id(prev)
        directory = store.day_dir()
        source = directory / f"{stem}.{channel}"
        if hashlib.sha256(source.read_bytes()).hexdigest() != sha:
            return False, None
        path = directory / f"{stem}.view"
        view = path.read_bytes() if path.is_file() else None
        actual = hashlib.sha256(view).hexdigest() if view is not None else None
        if actual != rec["view_sha256"]:
            return False, None
        return True, view
    except OSError:
        return False, None
    finally:
        store.release_id_lock(fd)


def ttl_from(cfg: dict) -> float:
    try:
        return float((cfg.get("dedup") or {}).get("ttl_hours", 0.5))
    except (TypeError, ValueError):
        return 0.5


def range_refs_enabled(cfg: dict) -> bool:
    return bool((cfg.get("dedup") or {}).get("range_refs", True))


def dedup_enabled(cfg: dict) -> bool:
    return bool((cfg.get("dedup") or {}).get("enabled", True))
