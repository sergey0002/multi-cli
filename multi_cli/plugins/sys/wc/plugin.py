"""wc — счётчики строк/слов/байт (план 26 T08)."""
import re

from multi_cli.plugins import Plugin


def _parse(text: str, argv=()):
    flags = [a for a in argv if a.startswith("-") and not a.startswith("--")]
    only_lines = any("l" in f[1:] for f in flags)
    only_words = any("w" in f[1:] for f in flags)
    only_bytes = any("c" in f[1:] or "m" in f[1:] for f in flags)
    single = sum([only_lines, only_words, only_bytes]) == 1
    files: list[tuple[str, int, int, int]] = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        m3 = re.match(r"^(\d+)\s+(\d+)\s+(\d+)\s+(.+)$", s)
        if m3:
            files.append((m3.group(4), int(m3.group(1)), int(m3.group(2)),
                          int(m3.group(3))))
            continue
        m1 = re.match(r"^(\d+)\s+(.+)$", s)
        if m1 and single:
            n, name = int(m1.group(1)), m1.group(2)
            if single and only_words:
                files.append((name, 0, n, 0))
            elif single and only_bytes:
                files.append((name, 0, 0, n))
            else:
                files.append((name, n, 0, 0))
            continue
        m0 = re.fullmatch(r"(\d+)", s)
        if m0:
            n = int(m0.group(1))
            if single and only_words:
                files.append(("", 0, n, 0))
            elif single and only_bytes:
                files.append(("", 0, 0, n))
            else:
                files.append(("", n, 0, 0))
    kept = [f for f in files if f[0] != "total"]
    return kept or files[-1:]  # --total=only: единственная total-строка и есть итог


class SysWc(Plugin):
    name = "sys/wc"
    argv_prefix = ("wc",)
    answers = "inventory"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "wc line word byte counts"
    hint = "full list: stdout.path; total only: wc -l --total=only"
    hint_ok = "status: ok; answer: view; counts complete"

    def transform(self, doc):
        files = _parse(doc.text or "", list(doc.argv or ()))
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
