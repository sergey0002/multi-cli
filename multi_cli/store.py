"""store.py — spill-хранилище вывода в cli-results/YYYY-MM-DD/.

Контракт:
- корень: MULTI_CLI_RESULTS env или ./cli-results/ (в папке проекта)
- структура: YYYY-MM-DD/<id>.<channel>
- ВСЕ выводы пишутся в файлы, inline в JSON только метаданные
- cleanup удаляет каталоги дней старше max_age_days (по имени YYYY-MM-DD)
  и лок-файлы, которые никто не держит
"""
import datetime
import errno
import fcntl
import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path


_ID_RE = re.compile(r"[^A-Za-z0-9_\-]")

_LOCK_ATTEMPTS = 5
_HELD_LOCKS: dict[int, str] = {}


def _root() -> Path:
    """Корень spill-хранилища."""
    env = os.environ.get("MULTI_CLI_RESULTS")
    if env:
        return Path(env)
    return Path.cwd() / "cli-results"


def _sanitize_id(id_: str) -> str:
    """Безопасное имя для файла из id."""
    s = _ID_RE.sub("_", id_)
    return s[:64] if s else "anon"



def storage_id(id_: str) -> str:
    """Сохранить привычные безопасные имена; остальные — в отдельном namespace.

    Символ ~ не допускается в обычных id, поэтому имена разных классов не
    пересекаются. SHA-256 также учитывает всю длину исходного id.
    """
    if id_ and len(id_) <= 64 and not _ID_RE.search(id_):
        return id_
    return "~" + hashlib.sha256(id_.encode("utf-8")).hexdigest()


def _lock_path(id_: str) -> Path:
    """Путь лок-файла id: <root>/.locks/<sha256(id)>.lock."""
    name = hashlib.sha256(id_.encode("utf-8")).hexdigest() + ".lock"
    return _root() / ".locks" / name


def _same_inode(fd: int, path: Path) -> bool:
    """True, если path всё ещё ссылается на inode открытого fd."""
    try:
        return os.fstat(fd).st_ino == os.lstat(path).st_ino
    except OSError:
        return False


def acquire_id_lock(id_: str) -> int | None:
    """Nonblocking cross-process lock for one ID.

    Kept outside the dated spill directory so a run spanning midnight cannot
    race a second run. All cooperating processes must share the same root.

    The lock file is unlinked by release_id_lock while the flock is still held,
    so the directory holds only locks of live runs. A process that opened the
    file before another process unlinked it detects the inode mismatch after
    flock and retries on the current path, so an orphan fd never counts as a
    held lock.
    """
    path = _lock_path(id_)
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(_LOCK_ATTEMPTS):
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return None
            raise
        if _same_inode(fd, path):
            _HELD_LOCKS[fd] = str(path)
            return fd
        # Файл успели удалить, пока мы его открывали: наш fd — сирота.
        os.close(fd)
    raise OSError(errno.EAGAIN, "cannot stabilize id lock", str(path))


def release_id_lock(fd: int) -> None:
    """Unlink the lock file while the flock is held, then close the fd.

    Unlinking under the lock keeps mutual exclusion intact: any concurrent
    opener either still sees this inode or detects that it was replaced.
    """
    path = _HELD_LOCKS.pop(fd, None)
    if path is not None:
        try:
            if _same_inode(fd, Path(path)):
                os.unlink(path)
        except OSError:
            pass
    os.close(fd)


def _sweep_locks(root: Path) -> None:
    """Удалить лок-файлы, которые никто не держит.

    flock снимается ядром при гибели процесса, поэтому возраст не нужен:
    занятый лок пропускается, свободный удаляется под удерживаемым flock.
    """
    try:
        entries = list((root / ".locks").iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.suffix != ".lock" or entry.is_symlink():
            continue
        try:
            fd = os.open(entry, os.O_RDWR | os.O_NOFOLLOW)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            continue
        try:
            if _same_inode(fd, entry):
                os.unlink(entry)
        except OSError:
            pass
        finally:
            os.close(fd)


def clear_spills(id_: str) -> None:
    """Удалить устаревшие каналы при повторном использовании id текущего дня."""
    d = day_dir()
    for channel in ("stdout", "stderr", "read", "binary", "view", "errors",
                    "groups", "ref"):
        (d / f"{storage_id(id_)}.{channel}").unlink(missing_ok=True)


def _day_dir(root: Path | None = None) -> Path:
    """Каталог текущего дня YYYY-MM-DD."""
    root = root or _root()
    day = datetime.date.today().isoformat()
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    return d


def day_dir(root: Path | None = None) -> Path:
    """Публичный доступ к каталогу текущего дня (для метрик и т.п.)."""
    return _day_dir(root)


def metrics_dir(root: Path | None = None) -> Path:
    """Каталог метрик: переживает очистку spill-каталогов дней."""
    d = (root or _root()) / "_metrics"
    d.mkdir(parents=True, exist_ok=True)
    return d


def metrics_path(day: str | None = None, root: Path | None = None) -> Path:
    """Файл метрик за день: <root>/_metrics/YYYY-MM-DD.jsonl."""
    name = day or datetime.date.today().isoformat()
    return metrics_dir(root) / f"{name}.jsonl"


def cleanup_metrics(keep_days: int = 30, root: Path | None = None) -> int:
    """Удалить файлы метрик старше keep_days. Возвращает число удалённых."""
    base = (root or _root()) / "_metrics"
    if not base.is_dir():
        return 0
    today = datetime.date.today()
    removed = 0
    for entry in base.iterdir():
        if entry.is_symlink() or not entry.is_file():
            continue
        stem = entry.name[:-6] if entry.name.endswith(".jsonl") else ""
        try:
            day = datetime.date.fromisoformat(stem)
        except ValueError:
            continue
        if (today - day).days <= keep_days:
            continue
        try:
            entry.unlink()
        except OSError:
            # Best-effort: a failed deletion must not be counted as removed.
            continue
        removed += 1
    return removed


def _atomic_write(path: Path, raw: bytes) -> None:
    """Publish complete bytes without following a pre-existing destination symlink."""
    fd, temp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def append_private(path: Path, text: str) -> None:
    """Append one record to a private regular file without following symlinks.

    Bounded advisory locking serializes cooperating writers. Existing logs are
    tightened to 0600; multiply-linked files are rejected. A busy log is skipped
    by the best-effort callers rather than blocking a command indefinitely.
    """
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("append target must be a singly-linked regular file")
        os.fchmod(fd, 0o600)
        deadline = time.monotonic() + 0.25
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.005)
        with os.fdopen(fd, "a", encoding="utf-8", closefd=False) as out:
            out.write(text)
    finally:
        os.close(fd)


def spill(id_: str, channel: str, content: str | bytes) -> dict:
    """Записать content в cli-results/YYYY-MM-DD/<id>.<channel>.

    Возвращает {path, bytes, lines, sha256}.
    Повторный вызов с тем же id/channel перезаписывает файл.
    """
    root = _root()
    ddir = _day_dir(root)
    safe_id = storage_id(id_)
    fname = f"{safe_id}.{channel}"
    fpath = ddir / fname

    if isinstance(content, bytes):
        raw = content
        text = content.decode("utf-8", errors="replace")
    else:
        raw = content.encode("utf-8")
        text = content

    _atomic_write(fpath, raw)

    lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
    sha = hashlib.sha256(raw).hexdigest()

    return {
        "path": str(fpath.resolve()),
        "bytes": len(raw),
        "lines": lines,
        "sha256": sha,
    }


def object_path(sha: str) -> Path:
    """Content-addressed immutable snapshot path, constrained to a SHA-256."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("invalid object hash")
    return day_dir() / ".objects" / sha


def snapshot(content: bytes) -> str:
    """Atomically publish a hash-addressed snapshot for a dedup reference."""
    sha = hashlib.sha256(content).hexdigest()
    path = object_path(sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
        return sha
    _atomic_write(path, content)
    return sha


def cleanup(max_age_days: int = 1, root: Path | None = None) -> int:
    """Удалить подкаталоги YYYY-MM-DD старше max_age_days.

    Вызывается в начале каждого запуска. Возвращает кол-во удалённых каталогов.
    Дополнительно удаляет лок-файлы, которые никто не держит (счётчик каталогов
    от этого не меняется).
    """
    root = root or _root()
    if not root.exists():
        return 0

    today = datetime.date.today()
    removed = 0
    for entry in root.iterdir():
        # Never count dated symlinks as removed directories. rmtree refuses
        # symlinks, and following one would target data outside this root.
        if entry.is_symlink() or not entry.is_dir():
            continue
        try:
            d = datetime.date.fromisoformat(entry.name)
        except ValueError:
            continue
        age = (today - d).days
        if age > max_age_days:
            try:
                shutil.rmtree(entry)
            except OSError:
                # Cleanup is best-effort, but a failed or partial deletion
                # must not be reported as a successfully removed directory.
                continue
            removed += 1
    _sweep_locks(root)
    return removed


def result_path(name: str) -> Path:
    """Путь в каталоге текущего дня для файла-результата (matches/overflow).

    Сохраняет расширение: "matches.jsonl" → <day>/matches.jsonl.
    """
    ddir = _day_dir()
    safe = _sanitize_id(name.replace(".", "_"))
    # восстановить расширение, если было
    if "." in name:
        ext = name.rsplit(".", 1)[1]
        safe = safe.rsplit("_", 1)[0] + "." + _sanitize_id(ext)
    return ddir / safe
