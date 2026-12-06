"""store.py — spill-хранилище вывода в cli-results/YYYY-MM-DD/.

Контракт:
- корень: MULTI_CLI_RESULTS env или ./cli-results/ (в папке проекта)
- структура: YYYY-MM-DD/<id>.<channel>
- ВСЕ выводы пишутся в файлы, inline в JSON только метаданные
- cleanup удаляет каталоги дней старше max_age_days (по имени YYYY-MM-DD)
"""
import datetime
import hashlib
import os
import re
import shutil
from pathlib import Path


_ID_RE = re.compile(r"[^A-Za-z0-9_\-]")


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


def _day_dir(root: Path | None = None) -> Path:
    """Каталог текущего дня YYYY-MM-DD."""
    root = root or _root()
    day = datetime.date.today().isoformat()
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    return d


def spill(id_: str, channel: str, content: str | bytes) -> dict:
    """Записать content в cli-results/YYYY-MM-DD/<id>.<channel>.

    Возвращает {path, bytes, lines, sha256}.
    Повторный вызов с тем же id/channel перезаписывает файл.
    """
    root = _root()
    ddir = _day_dir(root)
    safe_id = _sanitize_id(id_)
    fname = f"{safe_id}.{channel}"
    fpath = ddir / fname

    if isinstance(content, bytes):
        raw = content
        text = content.decode("utf-8", errors="replace")
    else:
        raw = content.encode("utf-8")
        text = content

    fpath.write_bytes(raw)

    lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
    sha = hashlib.sha256(raw).hexdigest()

    return {
        "path": str(fpath.resolve()),
        "bytes": len(raw),
        "lines": lines,
        "sha256": sha,
    }


def cleanup(max_age_days: int = 1, root: Path | None = None) -> int:
    """Удалить подкаталоги YYYY-MM-DD старше max_age_days.

    Вызывается в начале каждого запуска. Возвращает кол-во удалённых каталогов.
    """
    root = root or _root()
    if not root.exists():
        return 0

    today = datetime.date.today()
    removed = 0
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        try:
            d = datetime.date.fromisoformat(entry.name)
        except ValueError:
            continue
        age = (today - d).days
        if age > max_age_days:
            shutil.rmtree(entry, ignore_errors=True)
            removed += 1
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
