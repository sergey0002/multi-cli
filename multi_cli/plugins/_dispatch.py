"""_dispatch.py — подбор манифеста по команде (specificity-диспетчер).

Правила:
- токенизация quote-aware (| внутри кавычек — не пайп);
- normalize path-prefix: /usr/bin/git → git (только для матчинга);
- argv_prefix: список токенов-префиксов; совпадение = первые N токенов равны;
- specificity = (длина префикса, точность), больше — лучше; ничья → имя (детерминизм).
"""
import re

_PREFIX_TOKEN_RE = re.compile(r"[ \t]+")


def tokenize(cmd: str) -> list[str]:
    """Quote-aware токенизация: кавычки и обратный слэш защищают пробелы/|."""
    tokens: list[str] = []
    cur: list[str] = []
    quote = ""
    escaped = False
    for ch in cmd:
        if escaped:
            cur.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = ""
            else:
                cur.append(ch)
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch.isspace():
            if cur:
                tokens.append("".join(cur))
                cur = []
            continue
        cur.append(ch)
    if cur:
        tokens.append("".join(cur))
    return tokens


def normalize_tokens(tokens: list[str]) -> list[str]:
    """Убрать path-prefix у первого токена: /usr/bin/git → git."""
    if not tokens:
        return tokens
    first = tokens[0]
    if "/" in first:
        tokens = list(tokens)
        tokens[0] = first.rsplit("/", 1)[-1]
    return tokens


def match_by_name(name: str, manifests: list[dict]) -> dict | None:
    for m in manifests:
        if m["name"] == name:
            return m
    return None
