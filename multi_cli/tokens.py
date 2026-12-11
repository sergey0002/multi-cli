"""tokens.py — токен-учёт (план 19): cl100k_base или эвристика ``bytes // 4``.

Источник истины по количеству токенов — этот модуль:

* :func:`count` — точный счёт (``tiktoken`` + локальные ранги) или ``n // 4``;
* :func:`source` — ``"tiktoken"`` или ``"heuristic"`` (для метрик и отчётов);
* :func:`error` — причина fallback'а (пустая строка, если всё в порядке).

Ограничения (конституция 2.8, 6.4): ``tiktoken`` — основная зависимость
репозитория (extra ``multi-cli[tokens]`` оставлен для совместимости);
без него работает эвристика. Сеть при работе не нужна: ранги лежат в
пакете, SHA256 проверяется при загрузке. Одинаковый текст всегда даёт
одинаковое число.

Загрузка рангов ленивая и один раз на процесс; счёт кэшируется по SHA256
spill-файла (мета канала уже содержит хеш, повторно хешировать текст не нужно).
"""
from __future__ import annotations

import base64
import hashlib
import os
import sys
import threading
from pathlib import Path

RANKS_PATH = Path(__file__).resolve().parent / "tokens" / "cl100k_base.tiktoken"
RANKS_SHA256 = "085dcea7fc301966830f245cb17c9702c63e7aa9d9409563578d567670ba869e"
# Паттерн cl100k_base (tiktoken): pretokenizer перед BPE.
PAT_STR = (r"""(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}"""
           r"""| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+""")
_SPECIAL = {"<|endoftext|>": 100257}
_CACHE_MAX = 4096

_lock = threading.Lock()
_encoder = None
_source: str | None = None
_error = ""
_warned = False
_cache: dict[str, int] = {}


def _warn(message: str) -> None:
    global _warned
    if _warned:
        return
    _warned = True
    print(f"multi-cli: {message}; token counts use bytes//4", file=sys.stderr)


def _load() -> None:
    """Загрузить ранги один раз на процесс; любая ошибка — эвристика."""
    global _encoder, _source, _error
    with _lock:
        if _source is not None:
            return
        override = os.environ.get("MULTI_CLI_TOKENIZER", "").strip()
        if override.lower() in {"heuristic", "off", "none"}:
            _source = "heuristic"
            return
        path = Path(override) if override else RANKS_PATH
        if not path.is_file():
            _error = f"tokenizer ranks not found: {path}"
            if override:
                _warn(_error)
            _source = "heuristic"
            return
        try:
            raw = path.read_bytes()
            # Контроль целостности — только для штатного файла: для
            # переопределённого словаря ожидаемого хеша нет.
            if not override and hashlib.sha256(raw).hexdigest() != RANKS_SHA256:
                _error = "tokenizer ranks sha256 mismatch"
                _warn(_error)
                _source = "heuristic"
                return
            import tiktoken
            ranks: dict[bytes, int] = {}
            for line in raw.splitlines():
                if line.strip():
                    token, rank = line.split()
                    ranks[base64.b64decode(token)] = int(rank)
            _encoder = tiktoken.Encoding(name="cl100k_base", pat_str=PAT_STR,
                                         mergeable_ranks=ranks,
                                         special_tokens=_SPECIAL)
            _source = "tiktoken"
        except ModuleNotFoundError as exc:
            # tiktoken не установлен — штатный режим (конституция 2.8),
            # без warning: иначе каждый вызов multi-exec печатал бы шум.
            _encoder = None
            _error = f"{type(exc).__name__}: {exc}"
            if override:
                _warn(f"tokenizer unavailable ({_error})")
            _source = "heuristic"
        except Exception as exc:            # битый файл — warning + эвристика
            _encoder = None
            _error = f"{type(exc).__name__}: {exc}"
            _warn(f"tokenizer unavailable ({_error})")
            _source = "heuristic"


def reset() -> None:
    """Сбросить состояние (тесты, смена окружения)."""
    global _encoder, _source, _error, _warned
    with _lock:
        _encoder = None
        _source = None
        _error = ""
        _warned = False
        _cache.clear()


def source() -> str:
    _load()
    return _source or "heuristic"


def error() -> str:
    _load()
    return _error


def truncate(text: str, limit: int, marker: str = "") -> str:
    """Обрезать ``text`` до ``limit`` токенов (0 — не резать).

    Маркер входит в бюджет: сначала резервируются его токены, затем
    двоичным поиском ищется максимальный префикс, укладывающийся в остаток.
    """
    if limit <= 0:
        return text
    if not text:
        return text
    reserve = count(marker) if marker else 0
    budget = limit - reserve
    if budget <= 0:
        return marker
    if count(text) <= budget:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count(text[:mid]) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + marker


def count(text: str, sha256: str | None = None) -> int:
    """Число токенов в ``text``; при ``sha256`` результат кэшируется."""
    _load()
    if _encoder is None:
        return max(0, len(text.encode("utf-8", errors="replace")) // 4)
    if sha256 and sha256 in _cache:
        return _cache[sha256]
    encoded = _encoder.encode(text, disallowed_special=())
    n = len(encoded)
    if sha256:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[sha256] = n
    return n
