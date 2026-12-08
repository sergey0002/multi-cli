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


def _match_score(tokens: list[str], prefix: list) -> int | None:
    """Длина совпавшего префикса или None. '*' в префиксе = любой токен."""
    if not prefix or len(tokens) < len(prefix):
        return None
    for i, want in enumerate(prefix):
        got = tokens[i]
        if want == "*":
            continue
        if got != want:
            return None
    return len(prefix)


def match_manifest(cmd: str, manifests: list[dict]) -> tuple[dict | None, int]:
    """Вернуть (манифест, specificity) для cmd или (None, 0)."""
    tokens = normalize_tokens(tokenize(cmd.strip()))
    best: dict | None = None
    best_score = 0
    for m in manifests:
        prefix = m.get("match", {}).get("argv_prefix", [])
        score = _match_score(tokens, prefix)
        if score is None:
            continue
        # точность: полное совпадение токена важнее wildcard
        exact = sum(1 for i, w in enumerate(prefix)
                    if w != "*" and tokens[i] == w)
        key = score * 100 + exact
        if (best is None or key > best_score
                or (key == best_score and m["name"] < best["name"])):
            best_score = key
            best = m
    return best, (best_score // 100 if best else 0)


def match_by_name(name: str, manifests: list[dict]) -> dict | None:
    for m in manifests:
        if m["name"] == name:
            return m
    return None
