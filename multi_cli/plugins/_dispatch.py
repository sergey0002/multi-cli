"""_dispatch.py — токенизация команды (нормализация argv).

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
    """Убрать path-prefix у первого токена: /usr/bin/git → git.

    ``VAR=/path/bin cmd`` — не путь, а присваивание: его трогать нельзя,
    иначе ``unwrap_wrappers`` не увидит присваивание и команда не сматчится.
    """
    if not tokens:
        return tokens
    first = tokens[0]
    if "/" in first and not re.match(r"[A-Za-z_][A-Za-z0-9_]*=", first):
        tokens = list(tokens)
        tokens[0] = first.rsplit("/", 1)[-1]
        first = tokens[0]
    if re.fullmatch(r"python3\.\d+", first or "") or first == "python":
        tokens = list(tokens)
        tokens[0] = "python3"
    elif first == "sh":
        tokens = list(tokens)
        tokens[0] = "bash"
    return tokens


_OPERATORS = {"&&", "||", ";", "|"}


def _first(tokens: list[str]) -> str:
    """Первый токен без path-префикса (для сравнения с именем обёртки)."""
    if not tokens:
        return ""
    return normalize_tokens([tokens[0]])[0]


def unwrap_wrappers(tokens: list[str]) -> tuple[list[str], list[str]]:
    """Снять ведущие обёртки и вернуть ``(argv, applied)``.

    Обёртки: ``cd DIR &&``, ``env A=B …``, ``timeout N …``, ``nohup``,
    ``nice``, ``exec``, ``bash -c '…'`` / ``sh -lc '…'``. После снятия
    ведущих обёрток остаток режется по ``&&``, ``||``, ``;``, ``|`` — для
    матчинга нужен только первый простой сегмент. Исполнение команды при
    этом не меняется (конституция 6.2/6.6): функция только разбирает argv.
    """
    toks = list(tokens or [])
    applied: list[str] = []
    changed = True
    while changed and toks:
        changed = False
        head = _first(toks)
        if head == "cd" and len(toks) >= 3 and toks[2] in ("&&", ";"):
            applied.append("cd")
            toks = toks[3:]
            changed = True
            continue
        # `VAR=value cmd …` —bare-присваивание перед командой (как env).
        index = 0
        while index < len(toks) and re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[index] or ""):
            index += 1
        if index and index < len(toks):
            applied.append("env")
            toks = toks[index:]
            changed = True
            continue
        if head == "env":
            index = 1
            while (index < len(toks) and "=" in toks[index]
                   and not toks[index].startswith("-")):
                index += 1
            if index > 1:
                applied.append("env")
                toks = toks[index:]
                changed = True
                continue
        if head == "timeout" and len(toks) >= 3:
            applied.append("timeout")
            toks = toks[2:]
            changed = True
            continue
        if head in ("nohup", "exec") and len(toks) >= 2:
            applied.append(head)
            toks = toks[1:]
            changed = True
            continue
        if head == "nice" and len(toks) >= 2:
            applied.append("nice")
            # nice -n 10 cmd / nice -n 10 cmd
            if toks[1] in ("-n", "--adjustment") and len(toks) >= 4:
                toks = toks[3:]
            else:
                toks = toks[1:]
            changed = True
            continue
        if (head in ("bash", "sh", "zsh") and len(toks) >= 3
                and toks[1] in ("-c", "-lc", "-ic")):
            applied.append("shell")
            toks = tokenize(toks[2])
            changed = True
            continue
    for index, token in enumerate(toks):
        if token in _OPERATORS:
            toks = toks[:index]
            break
    return toks, applied
