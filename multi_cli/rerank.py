"""rerank.py — обёртка над ``tools.rank`` (план 21 B5).

BM25 реранкер строк-совпадений; реализация — в tools.rank.
"""
from .tools.rank import (  # noqa: F401
    B,
    K1,
    _code_tokens,
    bm25_rank,
    score_stats,
    tokenize,
)

__all__ = ["K1", "B", "tokenize", "bm25_rank", "score_stats"]
