"""wc — счётчики строк/слов/байт (план 26 T08)."""
from multi_cli.plugins import Plugin


def _parse(text: str):
    files: list[tuple[str, int, int, int]] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if not parts or not parts[0].isdigit():
            continue
        if (len(parts) == 4 and all(p.isdigit() for p in parts[:3])):
            files.append((parts[3], int(parts[0]), int(parts[1]), int(parts[2])))
        elif len(parts) == 2:
            files.append((parts[1], int(parts[0]), 0, 0))
        elif len(parts) == 1:
            files.append(("", int(parts[0]), 0, 0))
    return [f for f in files if f[0] != "total"]


class SysWc(Plugin):
    name = "sys/wc"
    argv_prefix = ("wc",)
    answers = "inventory"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "wc line word byte counts"
    hint = "полный список: stdout.path; только итог: wc -l --total=only"
    hint_ok = "counts complete; nothing else to read"

    def transform(self, doc):
        files = _parse(doc.text or "")
        counts = {
            "files": len(files),
            "lines": sum(f[1] for f in files),
            "words": sum(f[2] for f in files),
            "bytes": sum(f[3] for f in files),
        }
        items = [f"file={path} lines={lines} words={words} bytes={size}"
                 for path, lines, words, size in files]
        where = None
        if len(items) > 20:
            # >20 файлов: в ответе топ-20, полный список — по ссылке (6.20).
            items = items[:20] + [f"… [{len(items) - 20} lines omitted]"]
            where = doc.where("stdout") or None
        doc.answer("ok" if doc.exit_code == 0 else "failed",
                   counts, items, where)
        return doc
