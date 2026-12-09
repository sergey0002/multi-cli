"""Heuristic prompt compression, inspired by microsoft/LLMLingua.

Drops low-information tokens (filler phrases, stopwords, redundant
whitespace) while protecting code-looking lines, numbers and user-marked
terms. Deterministic and model-free; for LLMLingua-2 quality you can wrap
their compressor and keep this API.
"""

from __future__ import annotations

import re

from .counter import count_tokens

FILLER_PHRASES = [
    "as a matter of fact",
    "it is important to note that",
    "needless to say",
    "please note that",
    "at the end of the day",
    "as you know",
    "feel free to",
    "in order to",
    "basically",
    "essentially",
    "kindly",
    "please",
]

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for",
    "with", "at", "by", "from", "as", "is", "are", "was", "were", "be",
    "been", "it", "this", "that", "these", "those", "you", "your", "we",
    "our", "i", "me", "my", "they", "their", "its", "will", "would", "can",
    "could", "should", "may", "might", "do", "does", "did", "have", "has",
    "had", "not", "no", "yes", "so", "if", "then", "than", "when", "which",
    "who", "what", "how", "why", "where", "all", "any", "some", "more",
    "most", "other", "such", "only", "own", "same", "too", "also", "just",
    "now", "out", "up", "down", "about", "into", "over", "after", "before",
    "between", "through", "during", "very", "really", "quite", "rather",
    "simply", "actually", "literally", "obviously", "certainly", "there",
}

_WS = re.compile(r"[ \t]{2,}")
_NL = re.compile(r"\n{3,}")
_PUNCT = re.compile(r"\s+([,.;:!?])")
_CODE_CHARS = re.compile(r"[{};=]")
_CALL = re.compile(r"\w+\(")
_BLOCK_KEYWORDS = {"def", "class", "if", "for", "while", "elif", "else",
                   "try", "except", "with", "return", "import", "from"}


def _looks_like_code(line: str) -> bool:
    if line[:1] in (" ", "\t"):
        return True
    # Require >= 2 signals so prose mentioning e.g. "the validate() method"
    # is not mistaken for code. Braces/;/= count once, each call once.
    signals = 0
    if _CODE_CHARS.search(line):
        signals += 1
    signals += len(_CALL.findall(line))
    if signals >= 2:
        return True
    stripped = line.rstrip()
    if stripped.endswith(":"):
        return stripped.split()[0].lower() in _BLOCK_KEYWORDS
    return False


def compress(text: str, rate: float = 0.7, protected=None) -> str:
    """Compress text to roughly ``rate`` of its original token count.

    protected: iterable of terms that must never be dropped (API names etc.).
    Code-looking lines are kept verbatim apart from whitespace collapsing.
    """
    if not text or rate >= 1.0:
        return text
    protected = {p.lower() for p in (protected or ())}
    target = max(1, int(count_tokens(text) * rate))

    out_lines = []
    for line in text.splitlines():
        if not line.strip():
            out_lines.append("")
        elif _looks_like_code(line):
            out_lines.append(_WS.sub(" ", line))
        else:
            out_lines.append(_compress_line(line, target // max(1, text.count("\n") + 1), protected))
    result = _NL.sub("\n\n", "\n".join(out_lines))
    result = _PUNCT.sub(r"\1", result)
    return result.strip("\n") + "\n" if text.endswith("\n") else result.strip("\n")


def _compress_line(line: str, target: int, protected: set) -> str:
    for phrase in FILLER_PHRASES:
        line = re.sub(re.escape(phrase), "", line, flags=re.IGNORECASE)
    words = line.split()
    if count_tokens(line) <= target:
        return " ".join(words)

    # Candidate drops: stopwords that are not protected terms.
    drops = []
    for i, w in enumerate(words):
        bare = w.strip('.,;:!?"\'()').lower()
        if bare in STOPWORDS and bare not in protected:
            drops.append(i)

    kept = list(words)
    for i in reversed(drops):  # drop from the end so earlier indices stay valid
        candidate = kept[:i] + kept[i + 1:]
        joined = " ".join(candidate)
        if count_tokens(joined) <= target or len(kept) > 2:
            kept = candidate
        if count_tokens(joined) <= target:
            break
    if count_tokens(" ".join(kept)) <= target:
        return " ".join(kept)

    # Stage 2 (LLMLingua-style redundancy cut): when the target is still
    # unmet, drop repeated content words — first occurrence carries the term.
    seen, out = set(), []
    for w in kept:
        bare = w.strip('.,;:!?"\'()').lower()
        if bare in seen and bare not in protected:
            continue
        seen.add(bare)
        out.append(w)
    return " ".join(out)
