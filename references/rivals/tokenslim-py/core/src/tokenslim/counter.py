"""Token counting. Uses tiktoken when available, else a chars/4 estimator.

Set ``TOKENSLIM_NO_TIKTOKEN=1`` to force the estimator (useful offline —
tiktoken downloads its encoding file on first use).
"""

from __future__ import annotations

import os

try:
    import tiktoken
except ImportError:  # pragma: no cover - exercised on minimal installs
    tiktoken = None

_ENC = None
_BROKEN = False


def _get_enc():
    global _ENC, _BROKEN
    if _BROKEN:
        return None
    if _ENC is None:
        try:
            _ENC = tiktoken.get_encoding("cl100k_base")
        except Exception:  # offline / blocked download -> degrade, never hang twice
            _BROKEN = True
            return None
    return _ENC


def count_tokens(text: str) -> int:
    """Estimate token count for a string (0 for empty input)."""
    if not text:
        return 0
    if tiktoken is not None and not os.environ.get("TOKENSLIM_NO_TIKTOKEN"):
        enc = _get_enc()
        if enc is not None:
            return len(enc.encode(text))
    return max(1, (len(text) + 3) // 4)  # ~4 chars per token for English


def count_messages(messages: list) -> int:
    """Estimate tokens for an OpenAI-style message list, incl. framing overhead."""
    total = 0
    for m in messages:
        total += 4  # role/name/content framing per message
        for k, v in m.items():
            if k == "role":
                continue
            if isinstance(v, str):
                total += count_tokens(v)
            else:
                total += count_tokens(str(v))
    return total
