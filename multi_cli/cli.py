"""cli.py — общий парсер аргументов и JSON-Lines writer."""
import json
import sys
from typing import Any

from . import CUT_MARKER, EXIT_OK, EXIT_FAIL, EXIT_ARGS
from . import tokens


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
        if a == "--":
            positional.extend(argv[i + 1:])
            break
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


def _jsonl_prefix(rows: list[dict], max_output: int) -> tuple[list[str], bool]:
    """Serialize the prefix accepted by the JSONL row budget."""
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
    return shown, truncated_all


def emit_jsonl(rows: list[dict], meta: dict, max_output: int,
               keep_defaults: bool = True, stats: dict | None = None) -> int:
    """Печатает строки + _meta как JSON-Lines.

    Если суммарный размер > max_output, обрезает с пометкой truncated:true.
    `keep_defaults=False` не публикует пустой hint и `truncated: false`.
    Возвращает exit code: 0 если нет failed, 1 если есть failed, 2 если пусто.
    `stats` (если передан) заполняется фактическими байтами публикации.
    """
    shown, truncated_all = _jsonl_prefix(rows, max_output)
    meta = dict(meta)
    meta["truncated"] = truncated_all or meta.get("truncated", False)
    if keep_defaults:
        meta.setdefault("hint", "")
    else:
        if not meta.get("hint"):
            meta.pop("hint", None)
        if not meta["truncated"]:
            meta.pop("truncated", None)
    failed = meta.get("failed", 0)

    out_lines = list(shown)
    out_lines.append(json.dumps({"_meta": meta}, ensure_ascii=False))
    payload = "\n".join(out_lines) + "\n"
    sys.stdout.write(payload)
    sys.stdout.flush()
    if stats is not None:
        stats["bytes_emitted"] = len(payload)
        stats["tokens_emitted"] = tokens.count(payload)
        stats["rows_published"] = len(shown)
        stats["truncated"] = bool(meta.get("truncated"))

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
    hint = hint or "usage: --help"
    obj = {"error": msg, "hint": hint}
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    sys.stderr.write(f"error: {msg}\n")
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
    """Последние n строк text, каждая обрезана до line_trunc **токенов**.

    План 19: физический лимит задаётся в токенах, а не в символах; 0 — не
    резать (символьная обрезка осталась в ``truncate`` для search-матчей).
    """
    if n <= 0:
        return ""
    lines = text.splitlines()
    if not lines:
        return ""
    tail = lines[-n:]
    out = [tokens.truncate(ln, line_trunc, CUT_MARKER) for ln in tail]
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def emit_budget_jsonl(rows: list[dict], meta: dict, max_bytes: int,
                      keep_defaults: bool = True,
                      stats: dict | None = None,
                      max_tokens: int = 0) -> int:
    """Emit valid ASCII JSONL within a hard byte cap; whole rows remain atomic.

    On truncation retain complete head/tail rows when possible and always emit
    an explicit marker. Raw channels are already stored separately by exec.

    ``max_tokens`` (план 19 T5) — бюджет в токенах, посчитанный точно
    (tiktoken), а не через ``bytes // 4``; ``0`` — выключен. Байтовый cap
    остаётся внешним физическим ограничением.
    """
    def encode(obj):
        return json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n"

    def tokens_of(text: str) -> int:
        return tokens.count(text) if max_tokens else 0

    full_meta = dict(meta)
    if keep_defaults:
        full_meta.setdefault("truncated", False)
        full_meta.setdefault("hint", "")
    else:
        if not full_meta.get("truncated"):
            full_meta.pop("truncated", None)
        if not full_meta.get("hint"):
            full_meta.pop("hint", None)
    lines = [encode(row) for row in rows]
    footer = encode({"_meta": full_meta})
    published = len(rows)
    fits_bytes = sum(map(len, lines)) + len(footer) <= max_bytes
    fits_tokens = (not max_tokens
                   or sum(tokens_of(line) for line in lines)
                   + tokens_of(footer) <= max_tokens)
    if fits_bytes and fits_tokens:
        output = "".join(lines) + footer
    else:
        # Reserve enough space for the chosen truncation footer first.
        summary = {"truncated": True, "total": len(rows), "omitted": len(rows)}
        if full_meta.get("failed"):
            summary["failed"] = full_meta["failed"]
        if full_meta.get("hint"):
            summary["hint"] = full_meta["hint"]
        reserve_text = encode({"_meta": summary})
        if (len(reserve_text) > max_bytes or tokens_of(reserve_text) > max_tokens
                or (max_tokens and tokens_of(reserve_text) > max_tokens - 40)):
            # Крайний случай ничтожного бюджета: hint может не влезть.
            summary = {"truncated": True, "total": len(rows), "omitted": len(rows)}
            if full_meta.get("failed"):
                summary["failed"] = full_meta["failed"]
            reserve_text = encode({"_meta": summary})
            if len(reserve_text) > max_bytes or tokens_of(reserve_text) > max_tokens:
                summary = {"truncated": True}
                reserve_text = encode({"_meta": summary})
        reserve = len(reserve_text)
        reserve_tokens = tokens_of(reserve_text)
        left, right = 0, len(lines) - 1
        selected = []
        space = max_bytes - reserve
        token_space = (max_tokens - reserve_tokens) if max_tokens else 0

        def fits(text: str) -> bool:
            return len(text) <= space and (not max_tokens
                                           or tokens_of(text) <= token_space)

        def spend(text: str) -> None:
            nonlocal space, token_space
            space -= len(text)
            if max_tokens:
                token_space -= tokens_of(text)

        while left <= right:
            for idx in ((left,) if left == right else (left, right)):
                if fits(lines[idx]):
                    selected.append(idx)
                    spend(lines[idx])
            left += 1
            right -= 1
        compact = ""
        if not selected and rows:
            # Retain an identifiable row and, where space allows, a
            # UTF-8-safe head/tail preview instead of dropping a huge detail.
            row = rows[0]
            small = {key: row[key] for key in ("id", "status", "exit") if key in row}
            small_text = encode(small)
            if fits(small_text):
                compact = small_text
                for key in ("stdout_text", "stderr_text", "read_text"):
                    value = row.get(key)
                    if not isinstance(value, str) or not value:
                        continue
                    lo, hi = 0, len(value) - 1
                    while lo <= hi:
                        keep = (lo + hi) // 2
                        head = (keep + 1) // 2
                        tail = keep - head
                        prefix = value[:head]
                        suffix = value[-tail:] if tail else ""
                        omitted = max(0, len(value.encode("utf-8")) - len((prefix + suffix).encode("utf-8")))
                        marker = f"… [omitted ~{(omitted + 3) // 4} tokens]"
                        candidate = encode({**small, key: prefix + marker + suffix})
                        if fits(candidate):
                            compact = candidate
                            lo = keep + 1
                        else:
                            hi = keep - 1
                    break
        if "omitted" in summary:
            summary["omitted"] = len(rows) - len(selected)
        output = "".join(lines[i] for i in sorted(selected)) + compact + encode({"_meta": summary})
        published = len(selected) + (1 if compact else 0)
    sys.stdout.write(output)
    sys.stdout.flush()
    if stats is not None:
        stats["bytes_emitted"] = len(output)
        stats["tokens_emitted"] = tokens.count(output)
        stats["rows_published"] = published
        stats["truncated"] = published < len(rows)
    return EXIT_FAIL if meta.get("failed", 0) else EXIT_OK
