"""Prompt/response caching, inspired by GPTCache.

Repeated (or near-repeated) prompts don't need another paid inference.
Exact match plus Jaccard similarity over word 3-grams gives a fuzzy layer
without any embedding model.
"""

from __future__ import annotations

import re

from .counter import count_tokens

_MISS = object()
_PUNCT = re.compile(r"[^\w\s]")
_WS = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WS.sub(" ", _PUNCT.sub("", text.lower())).strip()


def _shingles(text: str, n: int = 3) -> set:
    words = text.split()
    if len(words) < n:
        return {tuple(words)} if words else set()
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


class TokenCache:
    """Exact + fuzzy response cache that tracks how many tokens it saved."""

    def __init__(self, threshold: float = 0.75, maxsize: int = 1024):
        self.threshold = threshold
        self.maxsize = maxsize
        self._exact = {}
        self._fuzzy = []  # (normalized, shingles, value)
        self.hits = 0
        self.misses = 0
        self.saved_tokens = 0

    def get(self, prompt: str):
        """Return the cached value, or ``None`` on a miss."""
        norm = _normalize(prompt)
        if norm in self._exact:
            return self._hit(prompt, self._exact[norm])
        sh = _shingles(norm)
        if sh:
            for n, other, value in self._fuzzy:
                union = len(sh | other)
                if union and len(sh & other) / union >= self.threshold:
                    return self._hit(prompt, value)
        self.misses += 1
        return None

    def _hit(self, prompt: str, value):
        self.hits += 1
        self.saved_tokens += count_tokens(prompt)
        return value

    def put(self, prompt: str, value):
        norm = _normalize(prompt)
        self._exact[norm] = value
        self._fuzzy.append((norm, _shingles(norm), value))
        if len(self._fuzzy) > self.maxsize:  # FIFO eviction
            old_norm, _, _ = self._fuzzy.pop(0)
            self._exact.pop(old_norm, None)

    def stats(self) -> dict:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "saved_tokens": self.saved_tokens,
            "entries": len(self._fuzzy),
        }
