"""cli.py — общий парсер аргументов и JSON-Lines writer."""
import json
import sys
from typing import Any

from . import CUT_MARKER, EXIT_OK, EXIT_FAIL, EXIT_ARGS


def parse_argv(argv: list[str], spec: dict[str, dict]) -> tuple[dict, list[str]]:
    """Парсит argv по spec.

    spec = {
        "--flag": {"type": str|int, "multi": bool, "default": ...},
        ...
    }
    Возвращает (values, positional). Неизвестный флаг → ValueError.
    Булев флаг (без значения) задаётся {"type": "flag"}.
    """
    values: dict[str, Any] = {}
    positional: list[str] = []
    for flag, cfg in spec.items():
        if cfg.get("type") == "flag":
            values[flag] = False
        elif cfg.get("multi"):
            values[flag] = []
        else:
            values[flag] = cfg.get("default")

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            return values, ["__help__"]
        matched = False
        for flag, cfg in spec.items():
            if a == flag:
                matched = True
                if cfg.get("type") == "flag":
                    values[flag] = True
                    i += 1
                else:
                    if i + 1 >= len(argv):
                        raise ValueError(f"missing value for {flag}")
                    raw = argv[i + 1]
                    if cfg.get("type") == "int":
                        try:
                            v = int(raw)
                        except ValueError:
                            raise ValueError(f"bad int for {flag}: {raw}")
                    else:
                        v = raw
                    if cfg.get("multi"):
                        values[flag].append(v)
                    else:
                        values[flag] = v
                    i += 2
                break
        if not matched:
            if a.startswith("-") and len(a) > 1:
                raise ValueError(f"unknown flag: {a}")
            positional.append(a)
            i += 1
    return values, positional


def emit_jsonl(rows: list[dict], meta: dict, max_output: int) -> int:
    """Печатает строки + _meta как JSON-Lines.

    Если суммарный размер > max_output, обрезает с пометкой truncated:true.
    Возвращает exit code: 0 если нет failed, 1 если есть failed, 2 если пусто.
    """
    shown: list[str] = []
    acc = 0
    truncated_all = False
    for r in rows:
        s = json.dumps(r, ensure_ascii=False)
        if acc + len(s) > max_output:
            truncated_all = True
            break
        shown.append(s)
        acc += len(s)

    meta = dict(meta)
    meta["truncated"] = truncated_all or meta.get("truncated", False)
    meta.setdefault("hint", "")
    failed = meta.get("failed", 0)

    out_lines = list(shown)
    out_lines.append(json.dumps({"_meta": meta}, ensure_ascii=False))
    sys.stdout.write("\n".join(out_lines) + "\n")
    sys.stdout.flush()

    if not rows and "tree" not in meta and "output" not in meta:
        return EXIT_ARGS
    return EXIT_FAIL if failed else EXIT_OK


def fail(msg: str, hint: str = "", code: int = EXIT_ARGS,
         tool: str = "") -> int:
    """Печатает структурированную ошибку (JSON в stdout) + строку в stderr.

    JSON-объект всегда содержит поле hint (пустое, если не задано), чтобы
    агент получал машинно-читаемую подсказку по исправлению вызова.
    Ошибки уровня оболочки (tool указан) пишутся в журнал errlog.
    """
    obj = {"error": msg, "hint": hint}
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    sys.stderr.write(f"error: {msg}\n")
    if hint:
        sys.stderr.write(f"hint: {hint}\n")
    if tool:
        try:
            from . import errlog
            errlog.log(tool, "usage_error", msg)
        except Exception:  # pragma: no cover - журнал не должен ломать вывод
            pass
    return code


def truncate(text: str, limit: int) -> str:
    """Обрезает text до limit байт с учётом длины маркера cut."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    cut = CUT_MARKER
    return text[: max(0, limit - len(cut))] + cut


def tail_lines(text: str, n: int, line_trunc: int) -> str:
    """Последние n строк text, каждая обрезана до line_trunc."""
    if n <= 0:
        return ""
    lines = text.splitlines()
    if not lines:
        return ""
    tail = lines[-n:]
    out = [truncate(ln, line_trunc) for ln in tail]
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")
