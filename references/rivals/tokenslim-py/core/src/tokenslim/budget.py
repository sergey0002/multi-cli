"""Context budgeting: decide what survives when the window is tight."""

from __future__ import annotations

from .counter import count_tokens

DEFAULT_WEIGHTS = {"system": 0.10, "tools": 0.15, "history": 0.50, "retrieval": 0.25}


def allocate(total_tokens: int, weights: dict = None) -> dict:
    """Split a context budget across sections (fractions are renormalized)."""
    weights = weights or DEFAULT_WEIGHTS
    total = sum(weights.values())
    return {k: int(total_tokens * v / total) for k, v in weights.items()}


def select(items: list, budget: int, score_fn=None):
    """Greedily keep the best items that fit ``budget`` tokens.

    items: dicts with ``tokens`` and ``score`` keys (plus whatever you like).
    score_fn: optional callable(item) -> float overriding item["score"].
    Returns ``(kept, dropped)``.

    Rank is score-per-token, so short high-value items (a schema, a key fact)
    beat long medium-value dumps. Scores are usually relevance 0..1 from
    your retriever; count_tokens is used when ``tokens`` is missing.
    """
    rank = sorted(
        items,
        key=lambda it: (score_fn(it) if score_fn else it.get("score", 0.0))
        / max(it.get("tokens", count_tokens(str(it.get("payload", "")))), 1),
        reverse=True,
    )
    kept, used = [], 0
    for it in rank:
        t = it.get("tokens", count_tokens(str(it.get("payload", ""))))
        if used + t <= budget:
            kept.append(it)
            used += t
    kept_ids = {id(it) for it in kept}
    dropped = [it for it in rank if id(it) not in kept_ids]
    return kept, dropped


def fit_text(text: str, max_tokens: int) -> str:
    """Return text unchanged if it fits; truncate via head+tail if not."""
    from .truncator import truncate_text

    return text if count_tokens(text) <= max_tokens else truncate_text(text, max_tokens)
