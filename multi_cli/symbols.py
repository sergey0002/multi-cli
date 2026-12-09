"""symbols.py — оглавление символов файла (C6.4).

Файловый I/O остаётся здесь; сканирование — ``tools.scan.scan_text`` (B5).
"""
from pathlib import Path

from .tools.scan import MAX_ROWS, PATTERNS
from .tools.scan import scan_text as _scan_text

__all__ = ["PATTERNS", "MAX_ROWS", "scan", "scan_text"]


def scan_text(path: str, text: str, *, offset: int = 1,
              limit: int | None = None) -> tuple[list[dict], dict]:
    """Сканировать текст; ``limit=None`` → текущий ``symbols.MAX_ROWS``.

    Обёртка нужна, чтобы патчи ``symbols.MAX_ROWS`` (тесты, конфиг) работали.
    """
    return _scan_text(path, text, offset=offset,
                      limit=MAX_ROWS if limit is None else limit)


def scan(path: str) -> tuple[list[dict] | None, dict]:
    """Список {line, kind, name} или (None, {}) если файл не читается."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, {}
    return scan_text(path, text)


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
