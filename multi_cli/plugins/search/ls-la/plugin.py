"""ls -la — длинный листинг: компактный список + счётчики (план 19/6.17–6.26)."""
import re

from multi_cli.plugins import Plugin
from multi_cli.tools.text import ansi_strip

# permissions links owner group size date name[ -> target]
_ENTRY = re.compile(
    r"^(?P<mode>[-dlbcps?][rwxsStT-]{9}[.+]?)\s+"
    r"(?P<links>\d+)\s+(?P<owner>\S+)\s+(?P<group>\S+)\s+"
    r"(?P<size>\d+(?:,\s*\d+)?)\s+"
    r"(?P<date>\S{1,12}\s+\d{1,2}\s+(?:\d{4}|[\d:]{4,5})"
    r"|\d{1,2}\s+\S{1,12}\s+(?:\d{4}|[\d:]{4,5}))\s+"
    r"(?P<name>.+)$"
)
_TOTAL = re.compile(r"^total\s+(\d+)")
# Ошибки ls: каталог недоступен, прав нет, опция не распознана.
_ERROR = re.compile(
    r"(?i)(cannot open directory|permission denied|no such file or directory|"
    r"not a directory|invalid option|unrecognized option|cannot access)"
)
_MAX_ITEMS = 200


def _parse(text: str) -> tuple[list[dict], int]:
    """Записи ``ls -la`` (без ``.``/``..``) и число 512-байтных блоков."""
    entries: list[dict] = []
    blocks = 0
    for line in ansi_strip(text).splitlines():
        total = _TOTAL.match(line.strip())
        if total:
            blocks = int(total.group(1))
            continue
        match = _ENTRY.match(line.strip())
        if not match:
            continue
        name = match.group("name").strip()
        if name in (".", ".."):
            continue
        mode = match.group("mode")
        size = match.group("size")
        entries.append({
            "name": name,
            "kind": {"d": "dir", "l": "link", "-": "file"}.get(mode[0], "other"),
            # у device-файлов в size «major, minor» — это не байты
            "size": 0 if "," in size else int(size),
            "hidden": name.startswith("."),
        })
    return entries, blocks


def _error_lines(stderr: str) -> list[str]:
    out: list[str] = []
    for line in ansi_strip(stderr).splitlines():
        stripped = line.strip()
        if stripped and _ERROR.search(stripped) and stripped not in out:
            out.append(stripped)
            if len(out) >= 20:
                break
    return out


def _where(doc) -> dict[str, str] | None:
    """Ссылка на полный листинг — только когда digest усечён или источник велик (6.37)."""
    full = doc.settings.get("stdout_path") or doc.settings.get("full_path")
    return {"full": full} if full else None


def _item(entry: dict) -> str:
    """Компактная строка списка: каталог с ``/``, файл с размером."""
    if entry["kind"] == "dir":
        return entry["name"] + "/"
    if entry["kind"] == "file":
        return f"{entry['name']} {entry['size']}"
    return entry["name"]          # link: 'name -> target' уже в выводе ls


class SearchLsLa(Plugin):
    name = "search/ls-la"
    on_empty = "warn"
    answers = "inventory"
    streams = "both"
    handles_failure = True
    caption = "ls -la compact listing with counts"
    argv_prefix = ("ls", "-la")
    hint = "содержимое каталога: ls -la <dir>; только имена: ls <dir>; дерево: tree <dir>"
    hint_ok = "directory listed — do NOT read stdout unless a name is missing."

    def transform(self, doc):
        text = doc.text or doc.raw_text or ""
        entries, blocks = _parse(text)
        errors = _error_lines(doc.stderr_text or "")
        failed = bool(errors) or doc.exit_code != 0
        if not entries and not failed:
            # Неизвестный формат длинного листинга: имена всё равно факты (6.20).
            fallback = [ln.strip() for ln in ansi_strip(text).splitlines()
                        if ln.strip() and not _TOTAL.match(ln.strip())
                        and ln.split()[-1:] not in (["."], [".."])]
            if fallback:
                entries = [{"name": ln, "kind": "other", "size": 0,
                            "hidden": ln.startswith(".")}
                           for ln in fallback]
        counts = {
            "entries": len(entries),
            "dirs": sum(1 for e in entries if e["kind"] == "dir"),
            "files": sum(1 for e in entries if e["kind"] == "file"),
            "links": sum(1 for e in entries if e["kind"] == "link"),
            "hidden": sum(1 for e in entries if e["hidden"]),
            "bytes": sum(e["size"] for e in entries if e["kind"] == "file"),
            "blocks": blocks,
        }
        items = [_item(e) for e in entries[:_MAX_ITEMS]]
        truncated = len(entries) > _MAX_ITEMS
        if truncated:
            items.append(f"... {len(entries) - _MAX_ITEMS} entries omitted ...")
        if failed:
            items = errors or [f"ls failed with exit code {doc.exit_code}"]
            counts = {key: 0 for key in counts}
        digest = [self.render_counts(counts)]
        digest.extend(items)
        doc.replace("\n".join(digest))
        where = (_where(doc) if truncated or errors
                 or len(doc.raw_text or "") > 800 else None)
        doc.answer("failed" if failed else ("ok" if entries else "empty"),
                   counts, items or None, where)
        return doc
