"""tools/rank.py — BM25-ранжирование строк (план 21 B5).

Документ = одна строка; корпус = совпадения текущего прогона (stateless).
"""

import math
import re

K1 = 1.5
B = 0.75

_WORD_SPLIT = re.compile(r"\W+")
_CAMEL_SPLIT = re.compile(
    r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+"
)


def tokenize(text: str, mode: str = "word") -> list[str]:
    """Токенизация.

    word — split по \\W+, lowercase, токены длиной >= 2.
    code — camel/snake split: get_order / getOrder → get, order.
    """
    if mode == "code":
        tokens = _code_tokens(text)
    else:
        tokens = [t.lower() for t in _WORD_SPLIT.split(text)]
    return [t for t in tokens if len(t) >= 2]


def _code_tokens(text: str) -> list[str]:
    """Split по non-word, затем camel/snake boundaries. Без lowercase здесь."""
    out: list[str] = []
    for word in _WORD_SPLIT.split(text):
        if not word:
            continue
        for sub in _CAMEL_SPLIT.findall(word):
            if sub:  # pragma: no branch - findall всегда непустые группы
                out.append(sub.lower())
        # snake_case: подчёркивания уже убраны \W+ split
    return out


def bm25_rank(matches: list[dict], patterns: list[str],
              tokenizer: str = "word") -> list[dict]:
    """Ранжировать совпадения по BM25 относительно паттернов.

    Добавляет поле 'score' каждому match (округление до 4 знаков).
    Возвращает отсортированный по убыванию score список.
    Если корпус пуст или <= 1 документа — возвращает как есть без score.
    """
    if len(matches) <= 1 or not patterns:
        return matches

    docs = [tokenize(m.get("match", ""), tokenizer) for m in matches]
    query = []
    for p in patterns:
        query.extend(tokenize(p, tokenizer))
    if not query:
        return matches

    n_docs = len(docs)
    # частоты документов: кол-во документов с токеном
    df: dict[str, int] = {}
    for doc in docs:
        for t in set(doc):
            df[t] = df.get(t, 0) + 1

    avgdl = sum(len(d) for d in docs) / n_docs
    if avgdl <= 0:
        avgdl = 1.0

    def idf(t: str) -> float:
        n_t = df.get(t, 0)
        return math.log((n_docs - n_t + 0.5) / (n_t + 0.5) + 1)

    scored = []
    for m, doc in zip(matches, docs):
        tf: dict[str, int] = {}
        for t in doc:
            tf[t] = tf.get(t, 0) + 1
        dl = len(doc)
        score = 0.0
        for qt in query:
            f = tf.get(qt, 0)
            if f == 0:
                continue
            norm = f * (K1 + 1) / (f + K1 * (1 - B + B * dl / avgdl))
            score += idf(qt) * norm
        m = dict(m)
        m["score"] = round(score, 4)
        scored.append(m)

    scored.sort(key=lambda x: x.get("score", 0), reverse=True)
    return scored


def score_stats(ranked: list[dict]) -> dict | None:
    """min/mean/max по score, если score есть."""
    scores = [r["score"] for r in ranked if "score" in r]
    if not scores:
        return None
    return {
        "min": min(scores),
        "mean": round(sum(scores) / len(scores), 4),
        "max": max(scores),
    }


from .base import register

register(tokenize)
register(bm25_rank)
register(score_stats)

__all__ = ["K1", "B", "tokenize", "bm25_rank", "score_stats", "_code_tokens"]
