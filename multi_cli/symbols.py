"""symbols.py — оглавление символов файла (C6.4).

Детерминированные regex (без tree-sitter/LSP — вне scope):
def/class/fn/function/const/method-сигнатуры. Экспорт: scan(path) → rows.
"""
import re
from pathlib import Path

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("def", re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")),
    ("class", re.compile(r"^\s*class\s+(\w+)")),
    ("fn", re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)")),
    ("function", re.compile(r"^\s*(?:export\s+)?function\s+(\w+)")),
    ("const", re.compile(r"^\s*(?:export\s+)?const\s+(\w+)\s*[=:]")),
    ("method", re.compile(
        r"^\s{2,}(?:(?:public|private|protected)\s+)?(?:async\s+)?"
        r"(\w+)\s*\([^)]*\)\s*(?:->[^{]+)?\{")),
]

MAX_ROWS = 5000


def scan(path: str) -> tuple[list[dict] | None, dict]:
    """Список {line, kind, name} или (None, {}) если файл не читается."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, {}
    return scan_text(path, text)


def scan_text(path: str, text: str, *, offset: int = 1,
              limit: int | None = None) -> tuple[list[dict], dict]:
    """Scan a snapshot, returning at most MAX_ROWS from a 1-based symbol window."""
    # Match Path.read_text's universal-newline behavior for raw snapshots.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cap = min(MAX_ROWS, limit) if limit is not None else MAX_ROWS
    rows: list[dict] = []
    total = 0
    for i, line in enumerate(text.split("\n"), start=1):
        for kind, pat in PATTERNS:
            m = pat.match(line)
            if m:
                total += 1
                if total >= offset and len(rows) < cap:
                    rows.append({"file": path, "line": i, "kind": kind,
                                 "name": m.group(1)})
                break
    truncated = total > len(rows)
    meta = {
        "total": total,
        "shown": len(rows),
        "truncated": truncated,
        "file": path,
        "hint": (f"{len(rows)} of {total} symbols. Context: --read "
                 f"{path} +<line> 40"),
    }
    return rows, meta


def main(argv: list[str]) -> int:
    import json
    import sys
    if not argv or argv[0] in ("-h", "--help"):
        sys.stdout.write("Usage: python -m multi_cli.symbols FILE\n")
        return 0
    rows, meta = scan(argv[0])
    if rows is None:
        sys.stdout.write(json.dumps({"error": f"cannot read {argv[0]}",
                                     "hint": "check path"},
                                    ensure_ascii=False) + "\n")
        return 2
    for r in rows:
        sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
    sys.stdout.write(json.dumps({"_meta": meta}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
