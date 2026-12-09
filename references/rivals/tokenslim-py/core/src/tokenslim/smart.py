"""Smart layered pipeline: save tokens WITHOUT deleting facts.

The naive pipeline (blind truncate + elide + opening-sentence summary)
buys its big percentages by throwing content away. This module does the
opposite: every stage keeps the highest-signal content and only drops
what is provably low-value.

Stages, cheapest first:
0. collapse whitespace + drop exact-duplicate tool outputs (free, lossless)
1. smart_truncate(): head + tail + ERROR/signal lines (never a blind cut)
2. rank_chunks(): RAG chunks ranked by relevance; top-k stay verbatim,
   the rest get compressed (never compress the chunk that answers the query)
3. compact_history() with fact_aware_summary(): old turns collapse into a
   dense fact summary instead of opening sentences or pure deletion
"""

from __future__ import annotations

import json
import re
from collections import Counter

from .cache import TokenCache
from .compactor import compact_history
from .compressor import compress
from .counter import count_messages, count_tokens
from .truncator import ITEMS_ELIDED, truncate_text

# --- stage 0: free, lossless -------------------------------------------------

_WS_RE = re.compile(r"[ \t]+")
_BLANK_RE = re.compile(r"\n{3,}")


def collapse_whitespace(text: str) -> str:
    """Collapse runs of blank lines / trailing spaces. Pure token waste."""
    lines = [re.sub(r"[ \t]+$", "", line) for line in text.splitlines()]
    return _BLANK_RE.sub("\n\n", "\n".join(lines)).strip()


# --- stage 1: signal-aware truncation ----------------------------------------

ERROR_RE = re.compile(
    r"(?i)\b(error|exception|traceback|fail(?:ed|ure)?|assert|panic|"
    r"denied|refused|critical|fatal|uncaught)\b"
    r"|\bHTTP[/ ]?[45]\d\d\b|\bstatus[=: ]\s*[45]\d\d\b"
)
ID_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}\.[A-Za-z0-9_]+|\b\d{3,}|0x[0-9a-fA-F]+|trace[_-]?id|req[_-]?id|[A-Za-z0-9_-]+/[A-Za-z0-9_.\-/]+")


def _signal_score(line: str) -> int:
    score = 0
    if ERROR_RE.search(line):
        score += 5
    if re.search(r"\bERROR\b", line):  # log LEVEL, not just the word: this line IS an error
        score += 5
    if re.search(r"\bWARN(ING)?\b", line):
        score += 1
    if ID_RE.search(line):
        score += 2
    if re.search(r"`[^`]+`", line):  # code span
        score += 2
    if re.search(r"\b(def|class)\s+[A-Za-z_]\w*", line):  # code definition line
        # search (not match): a JSON-quoted value starts with a quote,
        # and a dict dump buries the def mid-string — either way the
        # definition is the load-bearing line of the record.
        score += 4
    # Identifier that mixes letters AND digits (tx012, handler_7_3, p99).
    # A bare number alone does NOT count — it is not an identifier.
    if re.search(r"\b(?=[A-Za-z0-9_]*[A-Za-z_])(?=[A-Za-z0-9_]*\d)[A-Za-z0-9_]+\b", line):
        score += 2
    if re.search(r"\d", line):
        score += 1
    return score


FACT_UNIT_RE = re.compile(r"\d\s*(ms|%|seconds?|minutes?)")


# --- query-aware scoring -------------------------------------------------------
#
# Why this exists: truncation without the question is blind to what the
# reader needs. The question "What is the total of the failed order?"
# names the field ("total") and the row ("failed") — a compressor that
# ignores it can keep the failed row and still delete its total, which
# is exactly what happened in the 2026-11-28 Dahl eval (json-orders-1:
# the failed order survived, its total did not). When a query is known,
# lines/elements/keys that mention its words score higher. When no query
# is given the bonus is zero and every call site behaves exactly as
# before, so all query-less tests are unaffected.

_QUERY_STOP = {
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "does", "do", "did", "is", "are", "was", "were", "be", "been", "being",
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "from", "that", "this", "these", "those", "it", "its", "as", "at", "by",
    "if", "then", "than", "so", "such", "any", "some", "all", "no", "not",
    "per", "many", "much", "more", "most", "other", "only", "own", "same",
    "too", "also", "just", "now", "very", "out", "up", "down", "over",
    "after", "before", "between", "through", "during", "about", "into",
    "there", "here", "can", "could", "should", "would", "will", "shall",
    "may", "might", "must", "has", "have", "had", "get", "got", "give",
    "list", "show", "tell", "find",
}


def _query_words(query: str) -> frozenset:
    """Content words of the question, lowercased, stopwords removed."""
    words = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
    return frozenset(w for w in words if w not in _QUERY_STOP)


def _query_overlap(text: str, qwords) -> int:
    """How many distinct query words appear in the text (whole words)."""
    if not qwords:
        return 0
    words = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    return len(words & set(qwords))


def _rarity_bonus(line: str, freq) -> int:
    """Bonus for identifier words that occur exactly once in the text.

    Why this exists: in a code file every def line looks alike, and the
    generic ones outscore the distinctive one — "def validate_payment_0"
    carries digits (+2) and a digit (+1) on top of the def bonus (+4),
    while "def handle_refund" carries only the def bonus. But the
    distinctive name is made of words that appear ONCE in the file
    ("handle", "refund"), while the generic names reuse verbs and nouns
    that appear dozens of times ("validate", "payment"). Rare words are
    the load-bearing ones: this is plain IDF, restricted to pure-alpha
    tokens of length >= 4 so numbers and trace IDs (already scored by
    _signal_score) never trigger it. In the 2026-11-28 Dahl eval this
    was the whole code failure: all three function-name answers were
    lost because generic def lines outscored the distinctive one.
    """
    if not freq:
        return 0
    bonus, seen = 0, set()
    for w in re.findall(r"[A-Za-z]{4,}", line.lower()):
        if w in seen:
            continue
        seen.add(w)
        if freq.get(w, 0) == 1:
            bonus += 4
            if bonus >= 8:
                break
    return bonus


def _signal_window(line: str, before: int = 100, after: int = 140,
                   qwords=frozenset(), max_chars: int | None = None) -> str:
    """For an over-long line, return the window around the BEST signal match.

    The first match is often filler (a sequence number in a log series,
    an early variable in minified code); the load-bearing match is the
    one whose window carries the most signal — error words, identifiers,
    query words. Score every candidate window and keep the best, so a
    URL or a code buried mid-line is not lost to an earlier "a100=700".

    Query words are candidates too, not just scorers: in a spaceless
    blob (one 10,000-char word) there is no ERROR or ID match to anchor
    on, and the needle the question names ("NEEDLE-77") is invisible
    to the window picker even though the line itself scores on query
    overlap. A whole-word query match is a legitimate anchor.

    When ``max_chars`` is given, the window shrinks to fit it (match
    kept whole, centred in the room): a fixed 240-char window that does
    not fit the caller's signal share is dropped entirely by the caller,
    so the fragment — and the fact in it — is lost even though the
    signal was found. That is exactly how a trace id inside one huge
    spaceless word was lost.
    """
    cands = list(ERROR_RE.finditer(line)) + list(ID_RE.finditer(line))
    if qwords:
        # Substring matches, not whole-word only: in a spaceless blob
        # the needle is glued to its neighbours ("xxxxNEEDLE-77yyyy"),
        # so a \b-bounded search finds nothing at all. A substring hit
        # is a legitimate anchor — the match score below still prefers
        # a whole-word hit over a glued one.
        for qw in sorted(qwords):
            cands.extend(re.finditer(re.escape(qw), line, re.IGNORECASE))
    if not cands:
        return ""

    def _window(m, before_n=before, after_n=after):
        start = max(0, m.start() - before_n)
        end = min(len(line), m.end() + after_n)
        frag = line[start:end].strip()
        return ("..." if start > 0 else "") + frag + ("..." if end < len(line) else "")

    def _match_score(m):
        # The load-bearing token is the match itself, not its neighbourhood:
        # a digit-run window can borrow a query word from its edge and tie
        # with the window that actually holds the URL, then cut the URL
        # off at its border (a minified-JS probe lost its API URL exactly
        # that way). Rank by the match first, the window second.
        t = m.group(0)
        s = _signal_score(t) + min(12, 4 * _query_overlap(t, qwords))
        if qwords and t.lower() in set(qwords):
            # A query word found as a whole word outranks the same word
            # glued inside a longer token ("needle" inside "needless"
            # is a weaker anchor than the word on its own).
            start, end = m.start(), m.end()
            left_ok = start == 0 or not (line[start - 1].isalnum() or line[start - 1] == "_")
            right_ok = end == len(line) or not (line[end].isalnum() or line[end] == "_")
            if left_ok and right_ok:
                s += 2
        return s

    def _window_score(m):
        frag = _window(m)
        return _signal_score(frag) + min(12, 4 * _query_overlap(frag, qwords))

    best = max(cands, key=lambda m: (_match_score(m), _window_score(m), -m.start()))
    if max_chars is None:
        return _window(best)
    mlen = best.end() - best.start()
    if mlen >= max_chars:
        # The match itself is longer than the room: return its head.
        # Cutting a match is still better than dropping the line whole,
        # and the caller only uses this path when nothing else fits.
        return line[best.start():best.start() + max_chars]
    # Reserve 6 chars for the "..." markers so the result never exceeds
    # max_chars; the caller drops anything larger than the room.
    # The cap is SHRINK-ONLY: the window never grows past its
    # ~240-char natural size to fill a large share. A caller that
    # budgets the fragment at (room // 4) tokens assumes ~4 chars per
    # token, and a 1300-char window in 5.9-char/token prose blows that
    # budget and drops the whole key — a confirmation-code probe
    # regressed exactly that way. A small max_chars only shrinks it.
    room = max(0, max_chars - mlen - 6)
    before_n = min(before, room // 3)
    after_n = min(after, room - before_n)
    return _window(best, before_n, after_n)


# --- stage 1b: structural JSON trimming ---------------------------------------
#
# Why this exists: a tool dump is often ONE line of JSON (tens of thousands
# of tokens, no newlines). The line-based smart_truncate can only keep the
# head, the tail and one signal window around the FIRST match — every
# identifier in the middle of the payload (a commit sha, a trace_id, an
# issue title) is deleted before the rescue step ever sees it. On
# Headroom's own proof-table inputs that cost 12 of 18 tracked facts.
#
# The fix trims JSON by structure instead of by characters, inside the
# same token budget:
#   * lists keep positional anchors (first / middle / last) plus the
#     first/middle/last of the highest-signal elements, a short head run,
#     the top-signal elements and evenly spaced fill — so a fact can sit
#     at any position and still survive;
#   * objects keep their highest-signal keys first (identifying keys such
#     as sha / email / title / trace_id outrank payload and metadata);
#   * short values (identifiers) are kept whole or dropped, never cut in
#     half — a truncated sha is a corrupted fact, worse than a missing one.
# Non-JSON text is untouched: this path returns None and the caller falls
# back to the line-based logic.


def _compact_len(obj) -> int:
    """Length of the compact (no-whitespace) JSON serialization."""
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


# Key names that identify a record, as opposed to payload or metadata.
# Their values are the facts an agent needs back. ("message" is NOT in
# this list on purpose: a log message is payload, and its score must come
# from its content alone — otherwise a 60-char message outranks the
# trace_id sitting next to it.)
ID_KEY_RE = re.compile(
    r"(?i)(^|_)(id|name|title|sha|email|path|trace|error|status|level|"
    r"code|user|repo|repository|key|number|sku)($|_)"
)


def _key_score(key: str, value, qwords=frozenset()) -> int:
    """Signal score of one object key: identifying-name bonus + value signal.

    The name bonus (6) is deliberately larger than any single content
    pattern, so an identifying key (trace_id, sha, email) always outranks
    a payload key (message, description) whose value happens to mention
    an error word — otherwise a 60-char log message eats the budget and
    the identifier next to it is dropped. A record's human-readable
    title outranks even the other identifying keys (10): the title IS
    the content — an issue's title carries its number with it — while
    an id, a number or a user object is a pointer to it.

    When the query names the key ("What is the total of the failed
    order?" names "total"), that key gets +10: the field the question
    asks about is kept first, not dropped as the lowest-signal scalar.
    """
    if re.search(r"(?i)(^|_)title($|_)", key):
        score = 10
    elif ID_KEY_RE.search(key):
        score = 6
    else:
        score = 0
    if qwords:
        key_words = set(re.findall(r"[a-z0-9]{2,}", key.lower()))
        if key_words & set(qwords):
            score += 10
        # A short scalar VALUE that IS a query word is the filter the
        # question selects on ("plan":"enterprise", "status":"failed"):
        # without it the row survives but the link to the question is
        # gone. The 2026-11-28 MiniMax re-run missed json-users-0
        # exactly this way — the email was kept, its plan was dropped,
        # and the model correctly said no enterprise user exists.
        # Exact single-token match only: a value that merely CONTAINS
        # a query word ("User 17" contains "user") matches every row
        # and promotes nothing — the first version of this bonus did
        # exactly that and ranked the name above the plan.
        if isinstance(value, str) and " " not in value.strip():
            if value.strip().lower() in set(qwords):
                score += 10
    sample = json.dumps(value, separators=(",", ":"), ensure_ascii=False)[:500]
    return score + _signal_score(sample)


# Values at or below this size are identifiers / short fields: kept whole
# or dropped, never truncated. (SMALL_VALUE_CHARS)
_SMALL_VALUE_CHARS = 80
# Identity-size trim used to measure how "slimmable" a list element is.
_SLIM_CHARS = 100
_HIGH_SIGNAL = 10  # _signal_score at/above this marks a load-bearing element
_MIN_LIST_KEEP = 3
_MAX_LIST_KEEP = 24
# Leaf-path samples kept for tree-shaped JSON (see _trim_tree_sample).
# Nine quantile samples span the whole leaf order, so an arbitrary
# middle leaf — one with no distinguishing signal of its own — is
# covered by position alone instead of by lottery.
_TREE_SAMPLE_COUNT = 9
_MIN_TREE_LEAVES = 8


def _representative(lst: list):
    """One element that stands for a list: the highest-signal element,
    or the middle one when nothing stands out (uniform rows). Ties on
    the best score break toward the middle, not the first element: the
    first element is already an anchor, so a tie-broken representative
    that is also the first element adds no coverage at all."""
    if not lst:
        return None
    scored = []
    for i, el in enumerate(lst):
        s = json.dumps(el, separators=(",", ":"), ensure_ascii=False)
        scored.append((_signal_score(s[:800]), i))
    best = max(s for s, _ in scored)
    if best > 0:
        cands = [i for s, i in scored if s == best]
        return lst[min(cands, key=lambda i: (abs(i - len(lst) // 2), i))]
    return lst[len(lst) // 2]


def _subtree_id_count(v, depth: int = 0) -> int:
    """How many identifying keys live in this subtree (depth capped).

    The identity of a dict with no identifying key of its own is the
    key that LEADS somewhere: a subtree holding a sha, an email, a
    target_key. Picking by size instead (the old rule) chose a 300-char
    junk string over the subtree that held the fact — a nested JSON
    probe (level1/level2/level3/level4, target_key four levels down)
    lost its needle exactly that way.
    """
    if depth > 4:
        return 0
    if isinstance(v, dict):
        n = 0
        for k, val in v.items():
            if ID_KEY_RE.search(k):
                n += 1
            n += _subtree_id_count(val, depth + 1)
        return n
    if isinstance(v, list):
        return sum(_subtree_id_count(el, depth + 1) for el in v[:8])
    return 0


def _is_identifying_key(k: str, v, qwords=frozenset()) -> bool:
    """True when a key identifies its record for this read: its name is
    an identifying name, the question names it, or its short scalar
    value IS a query word (the filter the question selects on). Mirrors
    the rule _trim_dict uses to order keys — the identity skeleton must
    use the same rule, or a query-named field (the failed order's
    "total") is dropped from the identity while the greedy path would
    have kept it."""
    if ID_KEY_RE.search(k):
        return True
    if qwords:
        key_words = set(re.findall(r"[a-z0-9]{2,}", k.lower()))
        if key_words & set(qwords):
            return True
        if isinstance(v, str) and " " not in v.strip():
            return v.strip().lower() in set(qwords)
    return False


def _identity_value(v, depth: int = 0, qwords=frozenset()):
    """The identifying skeleton of a JSON value: the keys that name the
    record (sha, email, title, path, trace_id, ...) plus one
    representative element of each nested list, so the skeleton reflects
    the cost of keeping a sample of the contents too. A dict with no
    identifying key keeps its single highest-signal key instead (e.g. a
    code line's "content") so the identity is never empty."""
    if isinstance(v, dict):
        out = {}
        for k, val in v.items():
            if _is_identifying_key(k, val, qwords):
                out[k] = _identity_value(val, depth + 1, qwords)
            elif isinstance(val, list) and depth < 2 and val:
                out[k] = _identity_value(val, depth + 1, qwords)
        # A dict with no identifying key keeps its single highest-signal
        # key instead (e.g. a code line's "content") so the identity is
        # never empty.
        if not out and v:
            best = max(v.keys(),
                       key=lambda k: (_subtree_id_count(v[k]), _key_score(k, v[k], qwords),
                                      -_compact_len(v[k])))
            out[best] = _identity_value(v[best], depth + 1, qwords)
        return out
    if isinstance(v, list):
        if _compact_len(v) <= _SMALL_VALUE_CHARS:
            return v
        rep = _representative(v)
        return [_identity_value(rep, depth + 1, qwords)] if rep is not None else []
    return v


def _identity_len(el, qwords=frozenset()) -> int:
    """Compact size of the identifying skeleton of one element."""
    return _compact_len(_identity_value(el, qwords=qwords))


def _odd_one_out_bonus(lst: list) -> list:
    """Bonus per list element for rows that deviate from their siblings.

    In a uniform table the row that differs is the load-bearing row: the
    one failed order, the one enterprise plan, the one empty stock. A
    field only discriminates when most rows share values (distinct < n)
    and this row's value is unique in that field; fully-unique fields
    (ids, skus) discriminate nothing, so they are skipped. The bonus
    scales with how constant the field is: 8 * (1 - distinct/n), so a
    field that is one value everywhere except this row pays ~8, while a
    near-unique field pays ~1. Numeric extremes (min/max) get +6: they
    are the rows people ask about (cheapest, emptiest, fullest). Capped
    at 16 per element. In the 2026-11-28 Dahl eval this was the
    json-users-0 / json-inventory-0 failure: the enterprise user and the
    out-of-stock item carried no signal word, so the spaced fill dropped
    them by lottery.
    """
    n = len(lst)
    if n < 3:
        return [0] * n
    bonus = [0.0] * n
    dicts = [el for el in lst if isinstance(el, dict)]
    if len(dicts) < 3:
        # Scalar list (strings, numbers): the odd one out among uniform
        # siblings is the load-bearing element, exactly as for dict
        # rows — a token list where 29 entries share a prefix and one
        # does not. Only when the values are mostly constant
        # (distinct < n); a list of all-distinct values carries no
        # such signal, and neither does a list of all-identical ones.
        scalars = [el for el in lst
                   if isinstance(el, (str, int, float, bool)) or el is None]
        if len(scalars) >= 3:
            vals = [json.dumps(el, ensure_ascii=False) for el in scalars]
            distinct = len(set(vals))
            if 1 < distinct < len(vals):
                counts = Counter(vals)
                field_bonus = 8.0 * (1 - distinct / len(vals))
                for i, el in enumerate(lst):
                    if not (isinstance(el, (str, int, float, bool)) or el is None):
                        continue
                    if counts.get(json.dumps(el, ensure_ascii=False), 0) == 1:
                        bonus[i] += field_bonus
        return [min(16, int(round(b))) for b in bonus]
    keys = set()
    for el in dicts:
        keys.update(el.keys())
    for k in keys:
        vals = []
        for el in dicts:
            v = el.get(k)
            if isinstance(v, (str, int, float, bool)) or v is None:
                vals.append(json.dumps(v, ensure_ascii=False))
        if len(vals) < 3:
            continue
        distinct = len(set(vals))
        if distinct >= len(vals):
            continue  # fully-unique field: every row differs, no signal
        counts = Counter(vals)
        field_bonus = 8.0 * (1 - distinct / len(vals))
        for i, el in enumerate(lst):
            if not isinstance(el, dict) or k not in el:
                continue
            v = el[k]
            if not (isinstance(v, (str, int, float, bool)) or v is None):
                continue
            if counts.get(json.dumps(v, ensure_ascii=False), 0) == 1:
                bonus[i] += field_bonus
        nums = [(i, el[k]) for i, el in enumerate(lst)
                if isinstance(el, dict) and isinstance(el.get(k), (int, float))
                and not isinstance(el.get(k), bool)]
        if len(nums) >= 3:
            lo = min(v for _, v in nums)
            hi = max(v for _, v in nums)
            if hi > lo:
                for i, v in nums:
                    if v == lo or v == hi:
                        bonus[i] += 6
    return [min(16, int(round(b))) for b in bonus]


def _is_tree_shape(obj) -> bool:
    """True for tree-shaped JSON: {"children": [{"path": ..., ...}, ...]}.

    A filesystem tree, an org chart, a nested menu — any payload whose
    leaves are named by a "path" string and whose structure is the
    content. Signal scoring cannot rank these leaves: every path looks
    alike, so a middle leaf is dropped by lottery whenever the tree
    does not fit the budget.
    """
    if not isinstance(obj, dict):
        return False
    children = obj.get("children")
    if not isinstance(children, list) or not children:
        return False
    return all(
        isinstance(el, dict) and isinstance(el.get("path"), str)
        for el in children
    )


def _tree_leaf_paths(node, out: list) -> None:
    """All leaf "path" strings of a tree, in document order."""
    if isinstance(node, dict):
        children = node.get("children")
        if isinstance(children, list) and children:
            for child in children:
                _tree_leaf_paths(child, out)
        elif isinstance(node.get("path"), str):
            out.append(node["path"])
    elif isinstance(node, list):
        for el in node:
            _tree_leaf_paths(el, out)


def _trim_tree_sample(obj: dict, budget_chars: int, depth: int,
                      qwords=frozenset()):
    """Trim a tree-shaped value with a quantile leaf-path sample.

    Signal scoring keeps the highest-signal leaves, but a tree's leaves
    are positional facts: the path in the middle of the tree is no more
    or less signal-bearing than its neighbours, so scoring drops it by
    lottery. Instead, keep evenly-spaced (quantile) leaf paths plus the
    five-number summary of the leaf order (first, lower quartile,
    median, upper quartile, last) under "_sampled_paths" — a positional
    sketch of the whole tree — and trim the rest of the tree with the
    remaining budget. The sample costs only the paths themselves; the
    tree's own trimming then proceeds exactly as before. Returns None
    when the tree is too small to sample (fewer than _MIN_TREE_LEAVES
    leaves), in which case the caller falls through to the normal dict
    trim.
    """
    paths: list = []
    _tree_leaf_paths(obj, paths)
    if len(paths) < _MIN_TREE_LEAVES:
        return None
    k = _TREE_SAMPLE_COUNT
    idx = [round(i * (len(paths) - 1) / (k - 1)) for i in range(k)]
    # Plus the five-number summary of the leaf order (first, lower
    # quartile, median, upper quartile, last): the positions a question
    # plausibly asks about, mirroring the list trimmer's anchors. The
    # quantile grid alone can miss a quartile by one — round(6*(n-1)/8)
    # is 314 while 3n//4 is 315 — so the anchors are added explicitly
    # instead of trusting the grid to land on them.
    n = len(paths)
    idx = sorted(set(idx) | {0, n // 4, n // 2, (3 * n) // 4, n - 1})
    samples = [paths[i] for i in idx]
    sample_cost = sum(len(p) + 4 for p in samples)
    rest = max(100, budget_chars - sample_cost)
    trimmed, dropped = _trim_dict(obj, rest, depth, qwords)
    if isinstance(trimmed, dict):
        trimmed = dict(trimmed)
        trimmed["_sampled_paths"] = samples
    return trimmed, dropped


def _trim_value(obj, budget_chars: int, depth: int = 0, qwords=frozenset()):
    """Trim a parsed JSON value to roughly budget_chars of compact text.

    Returns (trimmed, dropped) where dropped counts elided list elements
    and object keys in the subtree. Scalars are never altered.
    """
    if depth > 8:
        s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
        if len(s) <= budget_chars:
            return obj, 0
        return truncate_text(s, max(8, budget_chars // 4)), 0
    if isinstance(obj, str):
        if len(obj) <= budget_chars:
            return obj, 0
        if " " not in obj.strip():
            # Spaceless value (a token, a hash, a key): cutting it
            # corrupts it into a plausible-looking wrong identifier,
            # worse than losing it. Drop it whole. (Prose strings are
            # handled by the caller with signal-aware truncation.)
            return "", 1
        return truncate_text(obj, max(8, budget_chars // 4)), 0
    if isinstance(obj, list):
        return _trim_list(obj, budget_chars, depth, qwords)
    if isinstance(obj, dict):
        if depth == 0 and _is_tree_shape(obj) \
                and _compact_len(obj) > budget_chars:
            sampled = _trim_tree_sample(obj, budget_chars, depth, qwords)
            if sampled is not None:
                return sampled
        return _trim_dict(obj, budget_chars, depth, qwords)
    return obj, 0


def _trim_list(lst: list, budget_chars: int, depth: int, qwords=frozenset()):
    """Trim a JSON array: keep anchors + signal + spaced coverage."""
    if _compact_len(lst) <= budget_chars:
        return lst, 0
    n = len(lst)
    if n == 0:
        return lst, 0

    # Element signal = content signal + query overlap + odd-one-out.
    # The query bonus (+4 per distinct query word, capped at 12) ranks
    # the row the question is about first; the odd-one-out bonus ranks
    # the row that deviates from its siblings first. Either one alone
    # can be gamed by uniformity — together they cover both the named
    # row ("the failed order", "the enterprise user") and the unnamed
    # deviant ("the out-of-stock item", whose stock is 0 and whose
    # query only names the key).
    #
    # Two scores are kept apart on purpose. The ANCHOR class (first /
    # middle / last) is decided by the base content signal ONLY: the
    # boosted score ranks individual elements (top-3, top-signal
    # guarantee), but it must not redefine the class — a bonus that
    # fires on many rows (odd-one-out) would turn the anchor pool into
    # "deviant rows" and move the positional anchors, dropping the
    # first/middle/last rows the old logic guaranteed. That regression
    # showed up immediately in the proof-table run (triage 5/5 -> 2/5).
    _ooo = _odd_one_out_bonus(lst)
    base_scores = []
    scores = []
    qovs = []
    content_counts: Counter = Counter()
    for i, el in enumerate(lst):
        s = json.dumps(el, separators=(",", ":"), ensure_ascii=False)
        content_counts[s] += 1
        base_scores.append(_signal_score(s[:800]))
        qovs.append(min(12, 4 * _query_overlap(s, qwords)))
        scores.append(base_scores[-1] + qovs[-1] + _ooo[i])

    # How many elements can we afford? If elements slim down well
    # (identity fields are a small fraction of the whole element — a
    # uniform table of rows), keep many slim ones; otherwise keep a few
    # fuller ones. Medians over a sample keep this cheap on huge lists.
    # The identity size is a floor: a kept element must at least hold
    # its identifying keys (sha + repo + path, id + email, number +
    # title). Keeping 23 items that each hold only a sha is worse than
    # 9 items that each hold sha + repo + path — a bare sha is a
    # dangling pointer.
    sample_idx = sorted(set(
        [round(i * (n - 1) / 24) for i in range(25)] if n > 25 else range(n)
    ))
    slim_costs, full_costs, ident_costs = [], [], []
    for i in sample_idx:
        el = lst[i]
        full_costs.append(_compact_len(el))
        slim, _ = _trim_value(el, _SLIM_CHARS, depth + 1, qwords)
        slim_costs.append(_compact_len(slim))
        ident_costs.append(_identity_len(el, qwords))
    slim_costs.sort()
    full_costs.sort()
    ident_costs.sort()
    med_slim = slim_costs[len(slim_costs) // 2]
    med_full = full_costs[len(full_costs) // 2]
    med_ident = ident_costs[len(ident_costs) // 2]
    usable = int(budget_chars * 0.9)  # reserve room for the elision marker
    per_elem = med_slim if 0 < med_slim <= 0.5 * med_full else med_full
    # The +8 is the overhead of actually holding the identity: the key
    # separator fudge (+3 per key) and the braces the compact length
    # does not charge for. Without it the share equals the identity
    # size exactly, and the deepest fact falls a few chars short.
    per_elem = max(per_elem, med_ident + 8)
    k = max(_MIN_LIST_KEEP, min(_MAX_LIST_KEEP, usable // max(1, per_elem)))

    # Priority-ordered candidates. Anchors come first: a fact can sit at
    # any position, and uniform elements carry no signal to rank by.
    # The anchors are the five-number summary (first, lower quartile,
    # median, upper quartile, last) — the standard positional cover for
    # a uniform list — not just the extremes. When a high-signal class
    # exists (e.g. ERROR log entries), the anchors are taken inside
    # that class instead of the whole list.
    order: list[int] = []

    def add(i: int):
        if 0 <= i < n and i not in order:
            order.append(i)

    hi = [i for i, s in enumerate(base_scores) if s >= _HIGH_SIGNAL]
    anchor_pool = hi if hi else list(range(n))
    anchor_idx = [anchor_pool[0], anchor_pool[len(anchor_pool) // 4],
                  anchor_pool[len(anchor_pool) // 2],
                  anchor_pool[3 * len(anchor_pool) // 4], anchor_pool[-1]]
    anchor_set = set(anchor_idx)
    for i in anchor_idx:
        add(i)
    for i in range(1, 5):  # head run: top-ranked results matter most
        add(i)
    for i in range(n - 3, n - 1):  # tail run
        add(i)
    add(n // 2 - 1)
    add(n // 2 + 1)
    for i in sorted(range(n), key=lambda i: (-scores[i], i))[:3]:
        add(i)
    # Fill the remaining slots with evenly spaced positions across the
    # WHOLE list. A fixed step from the front stops at the front when
    # the slot count is small, so the back of the list is never sampled.
    stride_slots = max(0, k - len(order))
    if stride_slots == 1:
        add(n // 2)
    elif stride_slots > 1:
        for i in range(stride_slots):
            add(round(i * (n - 1) / (stride_slots - 1)))

    # The share reserves one char per element for the separator the kept
    # loop charges (cost = compact_len + 1): without the reserve, k
    # full-share elements cost usable + k and the last one in line is
    # skipped by a few chars — the last positional anchor starved
    # systematically.
    share = max(20, (usable - k) // max(1, k))
    # The single highest-signal element is always kept: it is the most
    # load-bearing element of the list (a def line, an ERROR entry), and
    # at k == 1 it would otherwise lose to the first anchor.
    top_sig = max(range(n), key=lambda i: (scores[i], -i))
    # Richness guard: a kept element must at least hold its identity.
    # If the share is too small for the median identity, keep fewer,
    # richer elements instead of many gutted ones. The same applies to
    # the top-signal element's identity: a query-named field that only
    # fits when its row is whole (a 200-char token, a "disputed" flag
    # next to the total the question asks for) is gutted at the median
    # share while low-signal rows keep their full rows — the answer is
    # lost to make room for filler.
    top_ident = _identity_len(lst[top_sig], qwords)
    # The demand is bounded so at least 2 elements still fit: an
    # identity larger than half the usable budget cannot be satisfied
    # at any k, and shrinking further would only destroy coverage for
    # nothing. (The bound was a third; a query-named 200-char token
    # next to its owner field needs 229 of 663 usable chars — just over
    # a third — and was gutted for it.)
    need = max(med_ident, min(top_ident + 8, usable // 2))
    while k > 1 and share < need:
        k -= 1
        share = max(20, (usable - k) // max(1, k))
    kept_order = order[:k]
    if scores[top_sig] > 0 and top_sig not in kept_order:
        # The top-signal element JOINS the kept set; it never evicts a
        # positional anchor — unless the QUESTION singles it out. It
        # takes the lowest-priority NON-anchor slot (the tail run is
        # near-duplicate coverage of the last anchor, the head run of
        # the first). Only when every kept slot is an anchor does it
        # fall back: if the question names it (its query overlap beats
        # every kept element's — it IS the answer, e.g. the session
        # whose token the question asks for), it takes the last slot;
        # otherwise it appends best-effort, and only when it can
        # actually fit — either the share can shrink to hold one more
        # element without gutting identities, or a kept element's
        # content is duplicated elsewhere, so fitting it costs a
        # duplicate, not a unique fact (the fit loop tries unique
        # content first). Appending blindly fattens the output past the
        # token budget and the grow loop then rejects the WHOLE bigger
        # output — including the anchors it was meant to protect.
        replaced = False
        for pos in range(len(kept_order) - 1, -1, -1):
            if kept_order[pos] not in anchor_set:
                kept_order[pos] = top_sig
                replaced = True
                break
        if not replaced:
            if qwords and kept_order and qovs[top_sig] > max(qovs[i] for i in kept_order):
                kept_order[-1] = top_sig
            else:
                wider = len(kept_order) + 1
                new_share = max(20, (usable - wider) // wider)
                if new_share >= need:
                    share = new_share
                    kept_order = kept_order + [top_sig]
                elif any(content_counts[json.dumps(lst[i], separators=(",", ":"),
                                                   ensure_ascii=False)] > 1
                         for i in kept_order):
                    kept_order = kept_order + [top_sig]
    kept: list[tuple[int, object]] = []
    used = 0
    elem_dropped = 0
    # Trim every candidate once, then fit the budget. Trimming first
    # lets the fit drop whole-survivor duplicates before spending room
    # on them: an element whose trimmed content is already held by
    # another kept element costs coverage nothing. (A uniform table of
    # 29 identical tokens and one deviant key: the anchors are
    # interchangeable, the deviant is the fact — keeping six copies of
    # the same token while the key starves is the failure.) Only
    # elements that survived whole are deduped: two distinct elements
    # trimmed to the same skeleton are different records that happen to
    # share an identity shape, and must both stay.
    cands: list[tuple[int, object, int, bool]] = []
    for i in kept_order:
        tv, d = _trim_value(lst[i], share, depth + 1, qwords)
        elem_dropped += d
        whole = _compact_len(tv) == _compact_len(lst[i])
        cands.append((i, tv, _compact_len(tv) + 1, whole))  # +1 separator
    seen: dict[str, int] = {}
    uniq: list[tuple[int, object, int]] = []
    for i, tv, cost, whole in cands:
        if whole:
            key = json.dumps(tv, separators=(",", ":"), ensure_ascii=False)
            if key in seen:
                continue
            seen[key] = i
        uniq.append((i, tv, cost))
    # Fit unique content first: an element whose content is duplicated
    # many times in the list is a weak representative — when the budget
    # fits only one element, the unique deviant (the fact) must win over
    # one more copy of the filler. Unique elements keep their priority
    # order; duplicated ones follow in theirs. (A 30-token array with 29
    # identical tokens and one owner key: at a 357-char usable budget
    # only one 202-char token fits, and the loop tried the filler
    # first.) All-unique lists are unaffected: the order is unchanged.
    order_pos = {idx: pos for pos, idx in enumerate(kept_order)}

    def _is_dup(idx: int) -> bool:
        s = json.dumps(lst[idx], separators=(",", ":"), ensure_ascii=False)
        return content_counts[s] > 1

    uniq.sort(key=lambda t: (_is_dup(t[0]), order_pos[t[0]]))
    for i, tv, cost in uniq:
        if used + cost <= usable or not kept:
            kept.append((i, tv))
            used += cost
    kept.sort(key=lambda t: t[0])
    dropped = n - len(kept) + elem_dropped
    out: list = [tv for _, tv in kept]
    if n - len(kept) > 0:
        out.append(ITEMS_ELIDED.format(n - len(kept)))
    return out, dropped


def _count_nodes(v) -> int:
    """Dict keys + list elements in a JSON value, recursively."""
    if isinstance(v, dict):
        return len(v) + sum(_count_nodes(x) for x in v.values())
    if isinstance(v, list):
        return len(v) + sum(_count_nodes(x) for x in v)
    return 0


def _trim_dict(d: dict, budget_chars: int, depth: int, qwords=frozenset()):
    """Trim a JSON object: keep the highest-signal keys first.

    Identifying keys (sha, email, title, path, trace_id) are processed
    first, then every other key by signal — so a bulky value that
    carries the content is not starved by junk small keys, and a cheap
    identifying key is not starved by a bulky value. Short values stay
    whole or are dropped (never cut in half); long values are trimmed
    to their share of the remaining budget.
    """
    if _compact_len(d) <= budget_chars:
        return d, 0
    # Tiny-budget shortcut: when the room holds the identifying skeleton
    # but not much more, return the skeleton. The greedy path below
    # divides the room equally across big keys and empties nested dicts
    # level by level — a target_key four levels down was lost while a
    # junk sibling string survived. The skeleton is the most informative
    # use of a tiny budget; when the budget is generous the greedy path
    # below runs instead and can keep more than the skeleton.
    ident = _identity_value(d, qwords=qwords)
    ident_len = _compact_len(ident)
    if ident_len + 4 <= budget_chars <= 2 * ident_len + 4:
        return ident, max(0, _count_nodes(d) - _count_nodes(ident))
    keys = list(d.keys())
    big = [k for k in keys if _compact_len(d[k]) > _SMALL_VALUE_CHARS]
    # Process order: identifying keys first (a huge list value cannot
    # starve them), then every other key by signal. The old small-first
    # rule let junk small keys (size, modified, score, type) eat the
    # budget before the one big key that carries the content (a file's
    # "matches" list holding the def line) — a big key with real signal
    # outranks a small key with none.
    def _is_identifying(k: str) -> bool:
        # Same rule as the module-level _is_identifying_key: a key named
        # by the query is identifying for this read (the question singles
        # it out, so it must be processed with the identifying keys
        # instead of after them — otherwise a +10 query bonus still
        # leaves it last and the room is gone), as is a key whose short
        # scalar value IS a query word ("plan":"enterprise").
        return _is_identifying_key(k, d.get(k), qwords)
    first = [k for k in keys if _is_identifying(k)]
    rest = [k for k in keys if k not in first]
    order = sorted(first, key=lambda k: (-_key_score(k, d[k], qwords), -_compact_len(d[k]),
                                         keys.index(k)))
    order += sorted(rest, key=lambda k: (-_key_score(k, d[k], qwords), -_compact_len(d[k]),
                                        keys.index(k)))

    kept: dict = {}
    used = 2  # braces
    dropped = 0
    big_left = len(big)
    for k in order:
        v = d[k]
        vlen = _compact_len(v)
        key_cost = len(json.dumps(k, ensure_ascii=False)) + 3  # "key":
        room = budget_chars - used
        if key_cost + vlen <= room:
            if isinstance(v, dict) and vlen > _SMALL_VALUE_CHARS:
                # Bulky nested dict that fits whole: keeping it whole
                # also keeps its junk keys (stars, language, avatar_url),
                # which can starve the keys still to come. Keep only its
                # identity unless ample room remains after it.
                ident = _identity_len(v, qwords)
                if (key_cost + ident + 4 <= room
                        and room - (key_cost + vlen) < budget_chars // 4):
                    tv, dv = _trim_value(v, ident + 4, depth + 1, qwords)
                    dropped += dv
                    kept[k] = tv
                    used += key_cost + _compact_len(tv)
                    if k in big:
                        big_left -= 1
                    continue
            kept[k] = v
            used += key_cost + vlen
        elif isinstance(v, str) and v.count(" ") >= 4 and len(v) > 30:
            # Prose string (a log message, a description): trim it to the
            # room — but signal-aware, not head+tail only. A bare head+tail
            # cut deletes a code or id buried in the middle of a long
            # note (a confirmation code mid-report was lost exactly that
            # way); smart_truncate keeps the head, the tail AND the window
            # around the highest-signal match, query-aware when the
            # question is known. A string with few spaces is a code line
            # or an identifier and is handled below: whole or dropped,
            # never cut in half — a truncated code line is a corrupted
            # fact, not a saved one.
            tv = smart_truncate(v, max_tokens=max(8, (room - key_cost) // 4),
                                query=" ".join(sorted(qwords)))
            if key_cost + _compact_len(tv) <= room:
                kept[k] = tv
                used += key_cost + _compact_len(tv)
            else:
                dropped += 1
        elif isinstance(v, (dict, list)):
            # Structured value: trim to its share of what is left. The
            # share is computed from the room AFTER the key itself is
            # paid for — the old code trimmed to the full room and then
            # failed the fit check by exactly the key's width.
            share = max(20, (room - key_cost) // max(1, big_left))
            tv, dv = _trim_value(v, share, depth + 1, qwords)
            dropped += dv
            if key_cost + _compact_len(tv) <= room:
                kept[k] = tv
                used += key_cost + _compact_len(tv)
            else:
                # One harder try at half the remaining room, else drop it.
                tv2, dv2 = _trim_value(v, max(20, (room - key_cost) // 2), depth + 1, qwords)
                dropped += dv2
                if (key_cost + _compact_len(tv2) <= room
                        and _compact_len(tv2) < _compact_len(tv)):
                    kept[k] = tv2
                    used += key_cost + _compact_len(tv2)
                else:
                    dropped += 1
        else:
            # Identifier / short field / scalar that does not fit: drop it.
            # A truncated identifier is a corrupted fact, worse than absent.
            dropped += 1
        if k in big:
            big_left -= 1
    out = {k: kept[k] for k in keys if k in kept}
    return out, dropped


def _smart_truncate_json(text: str, max_tokens: int, qwords=frozenset()):
    """Trim single-line JSON structurally, or None if not JSON.

    Returns the trimmed compact JSON plus one elision-marker line with
    the dropped element/key counts, guaranteed to fit max_tokens.
    """
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        obj = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(obj, (dict, list)):
        return None
    n = count_tokens(text)
    if n <= max_tokens:
        return None  # fits already; leave the text exactly as it is
    chars_per_token = len(text) / max(n, 1)
    budget_chars = int((max_tokens - 12) * chars_per_token)
    trimmed, dropped = _trim_value(obj, budget_chars, qwords=qwords)
    out = None
    for _ in range(6):  # shrink until the token budget is met
        body = json.dumps(trimmed, separators=(",", ":"), ensure_ascii=False)
        marker = ("...[{} tokens elided — JSON trimmed, "
                  "{} elements/keys dropped]...".format(max(0, n - max_tokens), dropped))
        out = body + "\n" + marker
        if count_tokens(out) <= max_tokens:
            break
        budget_chars = int(budget_chars * 0.8)
        trimmed, dropped = _trim_value(obj, budget_chars, qwords=qwords)
    else:
        # Last resort: plain text truncation (may break JSON, but fits).
        return truncate_text(
            json.dumps(trimmed, separators=(",", ":"), ensure_ascii=False), max_tokens
        )
    # Spend the leftover: the char budget was estimated from the input's
    # chars-per-token, but the trimmed output is compact JSON (denser
    # than the raw dump), so a first-try fit can leave half the token
    # budget unused — and unused budget is lost coverage (a 400-token
    # cap returned 168 tokens on a 200-row table). Grow the char budget
    # while the output stays within the token budget.
    for _ in range(3):
        if count_tokens(out) >= max_tokens * 0.95:
            break
        bigger_chars = int(budget_chars * 1.4)
        bigger, bigger_dropped = _trim_value(obj, bigger_chars, qwords=qwords)
        bigger_body = json.dumps(bigger, separators=(",", ":"), ensure_ascii=False)
        bigger_marker = ("...[{} tokens elided — JSON trimmed, "
                         "{} elements/keys dropped]...".format(
                             max(0, n - max_tokens), bigger_dropped))
        bigger_out = bigger_body + "\n" + bigger_marker
        if count_tokens(bigger_out) > max_tokens:
            break
        budget_chars, trimmed, dropped, out = bigger_chars, bigger, bigger_dropped, bigger_out
    return out


def _rescue_facts(messages: list, keep_recent: int, per_message: int = 2,
                  max_lines: int = 32, query: str = "") -> list:
    """Pull the highest-signal lines out of OLD tool outputs before they
    are elided by compaction. Without this, any fact that only lives in an
    old tool result (a trace ID, an error code, an amount) is deleted
    silently — the exact failure the naive pipeline hides behind its %.

    Fairness matters: take the best lines PER message, not the global top —
    otherwise the earliest messages hog the whole rescue budget and a
    buried ERROR line 30 turns in never gets in.
    """
    cutoff = len(messages) - keep_recent
    out, seen = [], set()
    qwords = _query_words(query)
    for i, m in enumerate(messages):
        if i >= cutoff or m.get("role") != "tool":
            continue
        cands = []
        for line in str(m.get("content", "")).splitlines():
            line = line.strip()
            if len(line) < 12:
                continue
            if "tokens elided" in line or line.startswith("...[") or line.startswith("[cached:"):
                continue  # our own markers are noise, never facts
            score = _signal_score(line)
            if FACT_UNIT_RE.search(line):
                score += 3
            if score < 3:
                continue
            if len(line) > 220:
                frag = _signal_window(line, qwords=qwords)
                if frag:
                    cands.append((score, frag))
                continue
            cands.append((score, line))
        cands.sort(key=lambda t: -t[0])
        for _, line in cands[:per_message]:
            key = re.sub(r"\W+", "", line[:40].lower())
            if key in seen:
                continue
            seen.add(key)
            out.append(line)
            if len(out) >= max_lines:
                return out
    return out


def _snap_head_tail(text: str, head_chars: int, tail_chars: int) -> tuple[int, int]:
    """Snap head/tail cut points to whole-word / whole-line boundaries.

    Why this exists: a blind character cut can split a fact in half at
    the boundary — the LangGraph middleware test failed exactly this way
    (2026-12-01): the tail cut landed inside ``exit_code=137``, so the
    signal section held ``exit_code=1`` and the tail held ``37 (OOM)``,
    and the fact survived nowhere whole. Snapping the head end back and
    the tail start forward to the nearest newline or space keeps every
    token whole; the middle then holds the full line and the signal
    section can keep it. Snaps are bounded (200 chars): in a spaceless
    blob there is no nearby boundary, the cut stays where it was, and
    the signal-window path still handles the line as before. Snapping
    only ever shrinks head/tail, so the token budget still holds.
    """
    n = len(text)
    head_end = head_chars
    lo = max(0, head_chars - 200)
    nearest = max(text.rfind("\n", lo, head_chars),
                   text.rfind(" ", lo, head_chars))
    if nearest >= 20:
        head_end = nearest
    tail_start = n - tail_chars
    hi = min(n, tail_start + 200)
    cands = [c for c in (text.find("\n", tail_start, hi),
                         text.find(" ", tail_start, hi)) if c != -1]
    if cands:
        tail_start = min(cands) + 1
    if head_end < 20 or tail_start <= head_end or tail_start > n:
        return head_chars, n - tail_chars
    return head_end, tail_start


def smart_truncate(text: str, max_tokens: int = 400, query: str = "") -> str:
    """Keep head + tail + the highest-signal lines; elide the rest.

    A blind head+tail cut drops the one ERROR line buried in the middle of
    a 500-line log. This keeps it: budget is split head 25% / tail 25% /
    signal lines 50%, and duplicate lines are dropped first. The head/tail
    cuts snap to word/line boundaries (_snap_head_tail), so a fact is
    never split across the cut — the signal line overlapping the boundary
    stays whole in the middle instead of being halved by it.

    When ``query`` is given, lines that mention its words score higher
    (the question names what matters) and lines built from words that
    occur exactly once in the text score higher (rare identifiers are
    the load-bearing ones — see _rarity_bonus). With no query both
    bonuses are zero and the behaviour is exactly the old one.
    """
    text = collapse_whitespace(text)
    n = count_tokens(text)
    if n <= max_tokens or max_tokens < 16:
        return text

    qwords = _query_words(query)

    # Single-line JSON dumps get structural trimming (keeps middle
    # identifiers); anything else keeps the line-based logic below.
    js = _smart_truncate_json(text, max_tokens, qwords)
    if js is not None:
        return js

    lines = text.splitlines()
    # Drop exact-duplicate lines (log spam), keeping first occurrence.
    seen, uniq = set(), []
    for line in lines:
        key = line.strip()
        if key and key in seen:
            continue
        seen.add(key)
        uniq.append(line)
    lines = uniq

    # Identifier-word frequencies for the rarity bonus: one pass over
    # the whole text, then every line scores against it.
    freq = Counter(re.findall(r"[A-Za-z]{4,}", text.lower()))

    marker = "...[{} tokens elided — head, tail and error lines kept]..."
    # Estimate char budget from the token budget. The marker appears
    # between every pair of parts (up to twice), so reserve for two.
    marker_cost = count_tokens(marker.format(0))
    chars_per_token = len(text) / max(n, 1)
    budget_chars = int((max_tokens - 2 * marker_cost - 4) * chars_per_token)
    head_chars = max(40, budget_chars // 4)
    tail_chars = max(40, budget_chars // 4)
    signal_chars = max(40, budget_chars // 2)

    def _score_middle(middle_text: str):
        def _line_score(ln: str) -> int:
            return (_signal_score(ln)
                    + min(12, 4 * _query_overlap(ln, qwords))
                    + _rarity_bonus(ln, freq))
        return sorted(
            ((_line_score(ln), i, ln) for i, ln in enumerate(middle_text.splitlines())
             if _line_score(ln) > 0 and "tokens elided" not in ln
             and not ln.strip().startswith("...[")),
            key=lambda t: (-t[0], t[1]),
        )

    def _split():
        h_end, t_start = _snap_head_tail(text, head_chars, tail_chars)
        return (text[:h_end],
                text[t_start:] if t_start < len(text) else "",
                text[h_end:t_start])

    head, tail, middle = _split()
    # Signal lines from the middle, in original order, until the budget runs out.
    scored = _score_middle(middle)
    if scored and signal_chars < len(scored[0][2]) + 1 <= budget_chars - 40:
        # The top signal line is the fact that matters most; at a tiny
        # budget it would not fit the signal share and would be lost
        # entirely. Rebalance the split so it fits whole, taking the
        # room from head/tail. The total budget is unchanged — only the
        # split moves. (If the line is longer than the whole budget, the
        # signal-window fragment path below handles it as before.)
        need = len(scored[0][2]) + 1
        signal_chars = need
        head_chars = tail_chars = max(20, (budget_chars - need) // 2)
        head, tail, middle = _split()
        scored = _score_middle(middle)
    kept, used = [], 0
    for _, _, ln in scored:
        if used + len(ln) + 1 > signal_chars:
            # Over-long line (e.g. one-line JSON with 40 orders): keeping
            # the whole line never fits, so keep the window around the
            # signal match instead of dropping the fact entirely. The
            # window is sized to the room that is left: an un-sized
            # window can be larger than the share and is then dropped
            # by the fit check below, losing the fact it found.
            frag = _signal_window(ln, qwords=qwords,
                                  max_chars=signal_chars - used - 1)
            if frag and frag not in kept and used + len(frag) + 1 <= signal_chars:
                kept.append(frag)
                used += len(frag) + 1
            continue
        kept.append(ln)
        used += len(ln) + 1
    # Fragments start with "..." — sort by their inner content's position.
    def _pos(ln):
        probe = ln[3:] if ln.startswith("...") else ln
        return middle.find(probe[:60])
    kept.sort(key=_pos)
    kept = [ln for ln in kept if ln not in head and ln not in tail]

    parts = [p for p in (head, "\n".join(kept), tail) if p.strip()]
    elided = n - max_tokens
    return "\n{}\n".format(marker.format(elided)).join(parts)


# --- stage 3: fact-aware summarization ----------------------------------------

DECISION_RE = re.compile(
    r"(?i)\b(root cause|decided|fix(ed|es)?|because|therefore|so the|"
    r"conclusion|result|answer|must|should|will|failed|error|bug)\b"
)


def _sentence_score(sent: str) -> int:
    score = 0
    if re.search(r"\d", sent):
        score += 3
    if ERROR_RE.search(sent):
        score += 3
    if DECISION_RE.search(sent):
        score += 2
    if re.search(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z0-9_]+|`[^`]+`", sent):
        score += 2
    if len(sent) > 200:  # rambling sentence, less likely a dense fact
        score -= 1
    return score


# --- fact ledger for compacted summaries --------------------------------------
#
# Why this exists: compact_history() summarizes old turns by keeping a few
# ranked sentences. The ranking preferred short generic prose, so a
# distinctive identifier that only lives in one long sentence (a model
# name, an error code, a trace id) was dropped while headline scores
# survived. On the user's own 14-message chat (2026-11-28, budget 600,
# keep_recent 2) that lost "MiniMax", "429" and "trace_id" at 71.7% saved.
#
# The fix has two parts, both inside fact_aware_summary():
#   * the sentence ranking is signal-aware (rare words, status codes and
#     identifiers outrank generic prose — the same signals stage 1 uses);
#   * whatever distinctive tokens are still missing from the kept
#     sentences are pinned as a compact "key: value" ledger inside the
#     summary, budget-bounded and capped, so the summary never exceeds
#     its token budget. The ledger covers ALL roles (user/assistant/tool),
#     not just tool outputs — the old _rescue_facts pinning only saw tool
#     messages, which is why chat facts had no safety net.
#
# A token only qualifies for the ledger when it is rare by itself (a
# status code, a proper noun seen at most twice) or rare by shape (an
# identifier whose digit-normalized shape occurs at most twice — one
# trace_id in a chat is a fact, the twenty-first tx002-00NN in a log
# series is spam). A bare number is never a code when it is a
# measurement ("400ms", "latency_ms=579").

_LEDGER_MAX_ENTRIES = 8
# Sized to hold the distinctive tokens of a dense technical history:
# several long identifiers (a model name is ~14 tokens), a code, a
# percentage. At 48 a third long identifier and the headline percentage
# did not fit, and the ledger pinned a guessed name instead of the
# number the claim was about. The reserve only binds when there ARE
# that many candidates; a sparse history uses less, and the sentence
# budget still dominates the summary.
_LEDGER_RESERVE_TOKENS = 64
_LEDGER_LABELS = {"code": "error code", "id": "identifier", "name": "name",
                  "pct": "percent", "score": "score"}
_GENERIC_ACRONYMS = {
    "OK", "ID", "AI", "ML", "API", "URL", "HTTP", "HTTPS", "JSON", "XML",
    "OS", "UI", "UX", "DB", "CPU", "GPU", "RAM", "SDK", "CLI", "DNS",
}
_CAPITAL_STOP = {
    "this", "that", "these", "those", "when", "then", "first", "second",
    "after", "before", "during", "while", "because", "however", "therefore",
    "another", "other", "more", "most", "only", "also", "just", "well",
    "here", "there", "what", "which", "with", "from", "into", "over",
    "under", "between", "through", "every", "each", "both", "many", "much",
    "some", "such", "same", "next", "last", "once",
}
_MEASURE_FIELD_RE = re.compile(
    r"(?i)(latency|duration|time|count|total|amount|price|size|length|"
    r"limit|timeout|threshold|budget|cap|quota|retries|rate|"
    r"p\d{2}|avg|mean|ms|bytes?|tokens?)\s*(?:is|was|:|=)?\s*$")
# Words right after a number that make it a count/measurement, not a code.
# The non-ASCII entries are Unicode escapes so this file stays ASCII-only
# (project rule): token, second, minute, item, number, percent.
# The plurals are the same rule in noun form: a number followed by a
# plural count noun is a count ("500 errors occurred", "512 fixes"),
# never a status code — the code phrasing puts the word BEFORE the
# number ("error 429", "HTTP 500"). "responses" is deliberately NOT
# here: "429 responses" can genuinely mean responses with status 429.
_COUNT_WORDS = {
    "ms", "s", "sec", "secs", "second", "seconds", "minute", "minutes",
    "token", "tokens", "item", "items", "row", "rows", "call", "calls",
    "request", "requests", "user", "users", "percent", "px", "kb", "mb",
    "gb", "byte", "bytes",
    "errors", "failures", "fixes",
    "records", "files", "lines",
    "events", "entries", "jobs", "tasks",
    "attempts", "occurrences",
    "warnings", "hits", "views", "downloads",
    "uploads", "results", "matches",
    "operations", "transactions",
    "messages",
    "\u062a\u0648\u06a9\u0646", "\u062b\u0627\u0646\u06cc\u0647",
    "\u062f\u0642\u06cc\u0642\u0647", "\u0645\u0648\u0631\u062f",
    "\u0639\u062f\u062f", "\u062f\u0631\u0635\u062f",
}
_MIXED_ID_RE = re.compile(
    r"\b(?=[A-Za-z0-9_/-]*[A-Za-z_])(?=[A-Za-z0-9_/-]*\d)[A-Za-z0-9_./-]{3,}\b")
_CAMEL_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:[A-Z][a-z]{2,})+\b")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}\b")
_CAPITAL_RE = re.compile(r"\b[A-Z][a-z]{3,}\b")


def _is_status_code(line: str, m) -> bool:
    """True when the digit run at match ``m`` is a 4xx/5xx status code.

    ``int()`` parses Unicode decimal digits natively, so a code reads the
    same in any digit script with no lookup table.

    A bare number is not a code when it is a measurement: "400ms" (a unit
    letter right after the run), "512 tokens" (a count word right after
    it) or "latency_ms=579" (a measurement field right before it). "429"
    in "(error 429)" and 500 in '"status": 500' all pass; a year, a
    version, a latency and a token count do not.
    """
    try:
        n = int(m.group(0))
    except ValueError:
        return False
    if not 400 <= n <= 599:
        return False
    # A digit run that is a fragment of a larger formatted number is not
    # a code: "35,413" is a token count, and the ledger pinned a phantom
    # "error code: 413" from it — a fabricated fact, worse than a miss.
    # The same applies after the run ("429,000" is a count, not a 429).
    if m.start() >= 2 and line[m.start() - 1] in ",._" and line[m.start() - 2].isdigit():
        return False
    if m.end() + 1 < len(line) and line[m.end()] in ",._" and line[m.end() + 1].isdigit():
        return False
    # Space-separated thousands (European format): "429 000 requests"
    # is the number 429,000, and "1 429 users" is 1,429 users — neither
    # run is a code. A thousands group is exactly 3 digits, so the
    # guard requires that on the neighbouring side: "429 5" is two
    # separate numbers and 429 stays a code.
    if re.search(r"\d{1,3} $", line[:m.start()]):
        return False
    if re.match(r" \d{3}(?!\d)", line[m.end():]):
        return False
    after = line[m.end():m.end() + 1]
    if after and after.isalpha():
        return False
    # The non-ASCII alternatives are Unicode escapes (see _COUNT_WORDS).
    nxt = re.match(r"\s*[,;:\)\]\}]*\s*([A-Za-z]+|\u062a\u0648\u06a9\u0646|\u062b\u0627\u0646\u06cc\u0647|\u062f\u0642\u06cc\u0642\u0647|\u0645\u0648\u0631\u062f|\u0639\u062f\u062f|\u062f\u0631\u0635\u062f)",
                   line[m.end():])
    if nxt and nxt.group(1).lower() in _COUNT_WORDS:
        return False
    before = line[max(0, m.start() - 40):m.start()]
    if _MEASURE_FIELD_RE.search(before):
        return False
    return True


def _status_code_bonus(sent: str) -> int:
    """+5 if the sentence carries a bare 4xx/5xx status code, in any digit script."""
    for m in re.finditer(r"\d{3,}", sent):
        if _is_status_code(sent, m):
            return 5
    return 0


def _has_identifier(sent: str) -> bool:
    """A load-bearing identifier: dotted name, trace/req id, or a
    letter-and-digit token (sku-3, tx012-0042, GLM-5.3-Flash)."""
    if ID_RE.search(sent):
        return True
    return bool(_MIXED_ID_RE.search(sent))


def _summary_sentence_score(sent: str, freq) -> int:
    """Ranking score for one summary candidate: the base fact score plus
    the signals that mark a sentence as carrying a distinctive identifier
    (rare words, a status code, a trace/id token). Generic prose scores
    low even when it is short; a sentence naming a model or an error code
    outranks it. Used only by fact_aware_summary()."""
    return (_sentence_score(sent)
            + _rarity_bonus(sent, freq)
            + _status_code_bonus(sent)
            + (2 if _has_identifier(sent) else 0))


def _ledger_covered_score(sent: str) -> int:
    """Score the sentence earns from tokens the fact ledger pins anyway.

    The ledger preserves status codes, trace/req ids and dotted names
    even when their sentence is dropped — so a sentence whose value is
    mostly those tokens is safe to drop, and the summary should spend
    its room on sentences carrying facts the ledger cannot express (a
    bare quantity, a score, a decision in prose). Without this, one
    long sentence naming a single error code outranks the short result
    lines, and the summary keeps a stale score while dropping the
    sentence that corrects it.
    """
    covered = _status_code_bonus(sent)
    if re.search(r"trace[_-]?id|req[_-]?id|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+",
                 sent):
        covered += 2
    return covered


def _summary_rank_key(sent: str, freq):
    """Sort key for one summary candidate: IRREPLACEABLE signal density.

    Ranking by raw score alone lets two long high-signal sentences eat
    the whole budget and displace the short score lines — on the user's
    14-message chat that dropped "15 of 24", "24 of 24", "74%" and
    "Headroom" while keeping two long sentences. Density (score per
    token) keeps the signal preference but charges for length, so a
    sentence must earn its room; the ledger below still guarantees the
    distinctive tokens of any sentence that loses.

    Density alone is not enough: a long sentence naming one error code
    still outranks the short result lines by a hair (its status-code
    and identifier bonuses), then eats the room they needed. So the
    density here charges only the IRREPLACEABLE part of the score —
    the part the ledger would not have pinned anyway. A sentence whose
    distinctive content is a status code or an identifier is cheap to
    lose; a sentence carrying a bare quantity or a score is not.
    """
    cost = count_tokens(sent) + 4
    score = _summary_sentence_score(sent, freq)
    irreplaceable = max(0, score - _ledger_covered_score(sent))
    return (-irreplaceable / cost, -irreplaceable, len(sent))


def _ledger_candidates(block_text: str, freq) -> list:
    """Distinctive tokens in the block, in pin order: code > identifier > name.

    Returns [(kind, token)] with the token in its original form. Our own
    elision markers are never candidates, and a token that is a substring
    of one already collected (GLM inside GLM-5.3-Flash) is collected once,
    keeping the richer form.
    """
    lines = [ln for ln in block_text.splitlines()
             if "tokens elided" not in ln and not ln.strip().startswith("...[")]
    # Shape frequencies first: a log series shares one shape.
    shapes = Counter()
    for ln in lines:
        for m in _MIXED_ID_RE.finditer(ln):
            shapes[re.sub(r"\d+", "#", m.group(0))] += 1
    cands, seen = [], set()

    def add(kind, tok):
        if not tok or len(tok) > 48:
            return
        key = tok.lower()
        if key in seen:
            return
        for i, (k2, t2) in enumerate(cands):
            if key in t2.lower():
                return  # a richer token already covers this one
            if t2.lower() in key:
                # the new token is richer: replace the shorter one
                seen.discard(t2.lower())
                cands[i] = (kind, tok)
                seen.add(key)
                return
        seen.add(key)
        cands.append((kind, tok))

    for ln in lines:
        for m in re.finditer(r"\d{3,}", ln):
            if _is_status_code(ln, m):
                add("code", m.group(0))
        # A trace/req id is only a fact as its VALUE ("trace_id=tx-9f31"
        # pins "tx-9f31"); the field name alone ("trace_id") is not a
        # fact, and pinning it wastes ledger room the value needs.
        for m in re.finditer(r"(?:trace[_-]?id|req[_-]?id)\s*[:=]\s*([A-Za-z0-9_./-]+)", ln):
            add("id", m.group(1))
        for m in re.finditer(
                r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+", ln):
            add("id", m.group(0))
        # A percentage is a headline quantity — the number a claim is
        # about (a saving, a score, a rate) — and the sentence carrying
        # it is often long, so the ranker drops it. Pin it like a code.
        for m in re.finditer(r"\d+(?:\.\d+)?%", ln):
            add("pct", m.group(0))
        # The word form ("74.1 percent") is the same fact, normalised
        # to the "%" form so the ledger stays compact and searchable.
        for m in re.finditer(r"\d+(?:\.\d+)?\s+percent", ln):
            add("pct", m.group(0).split()[0] + "%")
        # A bare score ("24 of 24", "23/24") is a headline result the
        # same way a percentage is: the number a claim is about. The
        # "of" form has no measurement reading; the slash form excludes
        # dates ("11/28/2026" has a third component after the slash).
        for m in re.finditer(r"\d+\s+of\s+\d+|\d+/\d+(?!/\d)", ln):
            add("score", m.group(0))
        for m in _MIXED_ID_RE.finditer(ln):
            tok = m.group(0)
            if tok.isdigit():
                continue
            if shapes[re.sub(r"\d+", "#", tok)] <= 2:
                add("id", tok)
        for m in _CAMEL_RE.finditer(ln):
            tok = m.group(0)
            if freq.get(tok.lower(), 0) <= 2:
                add("name", tok)
        for m in _ACRONYM_RE.finditer(ln):
            tok = m.group(0)
            if tok in _GENERIC_ACRONYMS:
                continue
            if freq.get(tok.lower(), 0) <= 2:
                add("name", tok)
        for m in _CAPITAL_RE.finditer(ln):
            tok = m.group(0)
            if freq.get(tok.lower(), 0) == 1 and tok.lower() not in _CAPITAL_STOP:
                # Sentence-initial capitalisation is positional, not a
                # name ("Follow-up question..." yields "Follow", "The"
                # yields "The"), and a capitalised fragment of a
                # hyphenated word is not a name either. A real name
                # appears mid-sentence (or matches CamelCase/acronym/
                # identifier patterns, which are checked separately).
                prefix = ln[:m.start()]
                if not prefix.strip() or prefix.rstrip().endswith("-"):
                    continue
                if ln[m.end():m.end() + 1] == "-":
                    continue
                add("name", tok)
    # Percentages sort above identifiers: a percentage is a headline
    # quantity — the number a claim is about — and it is cheap to pin
    # (one short token), while identifiers are long and eat the room.
    # A bare quantity is also the fact a summary drops most easily (a
    # score in a long sentence), so the ledger must not let the longest
    # identifier take its room. Names sort last: a capitalised word is
    # only a guess at a name, often just a sentence-initial word.
    order = {"code": 0, "pct": 1, "score": 1, "id": 2, "name": 3}
    return sorted(cands, key=lambda c: (order[c[0]], freq.get(c[1].lower(), 0),
                                        block_text.find(c[1])))


def fact_aware_summary(messages: list, max_tokens: int = 250) -> str:
    """Extractive summary that keeps FACTS, not opening sentences.

    Scores every sentence/line in the block by informativeness (numbers,
    errors, code identifiers, decisions, rare words, status codes),
    dedupes near-identical ones, and keeps the best until the token
    budget runs out. Distinctive tokens the kept sentences would drop
    (a model name, an error code, a trace id) are pinned as a compact
    "key: value" ledger at the end, inside the same budget. Used as the
    ``summarizer`` for compact_history().
    """
    block_text = "\n".join(
        collapse_whitespace(str(m.get("content", ""))) for m in messages)
    freq = Counter(re.findall(r"[A-Za-z]{4,}", block_text.lower()))

    candidates = []
    for m in messages:
        role = m.get("role", "?")
        content = collapse_whitespace(str(m.get("content", "")))
        if not content:
            continue
        if role == "tool":
            # Tool outputs are elided by compaction, so their facts would
            # vanish entirely. Rescue the signal lines (ERRORs, trace IDs)
            # into the summary instead.
            for line in content.splitlines():
                line = line.strip()
                if len(line) >= 12 and _signal_score(line) >= 5:
                    candidates.append((role, line))
            continue
        if role == "system":
            continue
        for sent in re.split(r"(?<=[.!?\n])\s+", content):
            sent = sent.strip()
            if len(sent) < 12:
                continue
            candidates.append((role, sent))

    # Dedupe near-identical sentences (same first 40 chars).
    seen, uniq = set(), []
    for role, sent in candidates:
        key = re.sub(r"\W+", "", sent[:40].lower())
        if key in seen:
            continue
        seen.add(key)
        uniq.append((role, sent))

    ranked = sorted(uniq, key=lambda rs: _summary_rank_key(rs[1], freq))

    # The ledger reserves room inside the summary budget; sentences get
    # the rest. When no distinctive token exists the reserve is zero and
    # the selection is exactly the old one. The reserve also covers the
    # COMPACT cost of pinning every candidate as bare tokens: at a tiny
    # budget the standard fifth (max_tokens//5 = 3 at cap 16) starves
    # the ledger, so a short content-free sentence eats the room and the
    # facts it was built to protect are gone. The compact cost only
    # binds when it exceeds the standard fifth — at normal budgets the
    # fifth dominates and nothing changes.
    ledger = _ledger_candidates(block_text, freq)
    compact_cost = 0
    for kind, tok in ledger[:_LEDGER_MAX_ENTRIES]:
        part_cost = count_tokens("error " + tok if kind == "code" else tok)
        compact_cost += part_cost + (2 if compact_cost else 0)
    reserve = min(_LEDGER_RESERVE_TOKENS,
                  max(max_tokens // 5, compact_cost)) if ledger else 0
    kept, used = [], 0
    for role, sent in ranked:
        cost = count_tokens(sent) + 4
        if used + cost > max_tokens - reserve:
            continue  # too big for the room left; a shorter one may still fit
        kept.append("{}: {}".format(role, sent))
        used += cost
    lines = ["- " + k for k in kept]
    if ledger:
        kept_text = "\n".join(kept).lower()
        # The ledger gets its reserve PLUS any room the sentences did
        # not use: leftover is genuinely free (the summary is already
        # within budget), and at a tiny budget the sentences use nothing
        # at all, so the reserve alone (max_tokens//5 = 3 at cap 16)
        # would starve the ledger into "(no content)". The reserve
        # still does its job — sentences can never eat below
        # max_tokens - reserve — it is a floor, not a ceiling.
        room = max(0, max(reserve, max_tokens - used))
        header = "- [key facts — pinned]"
        header_cost = count_tokens(header)
        # Candidates the kept sentences do not already preserve.
        missing = [(kind, tok) for kind, tok in ledger
                   if tok.lower() not in kept_text]
        # Labeled entries first: the label carries meaning ("error
        # code: 429" says what 429 IS), so use them whenever they fit —
        # entries plus the header must fit the room, or the summary
        # itself breaks its token budget by the header's width.
        entries, used_ledger = [], 0
        for kind, tok in missing:
            line = "- {}: {}".format(_LEDGER_LABELS[kind], tok)
            cost = count_tokens(line)
            if len(entries) >= _LEDGER_MAX_ENTRIES:
                break
            if used_ledger + header_cost + cost > room:
                continue
            entries.append(line)
            used_ledger += cost
        if len(entries) >= len(missing) and entries:
            # Every distinctive token fits labeled: keep the readable form.
            lines.append(header)
            lines.extend(entries)
        elif missing:
            # Labeled form cannot hold them all: fall back to a compact
            # line of bare tokens (codes keep an "error " prefix — that
            # label IS the meaning for a bare number; ids, names and
            # percentages are self-describing). The compact line holds
            # strictly more facts per token, so at an extreme budget it
            # is the only form that preserves them at all. It replaces
            # the labeled entries (never both — that would duplicate).
            parts, used_compact = [], 0
            for kind, tok in missing:
                part = "error " + tok if kind == "code" else tok
                cost = count_tokens(part) + (2 if parts else 0)
                if used_compact + cost > room:
                    continue
                parts.append(part)
                used_compact += cost
            if parts:
                lines.append(", ".join(parts))
            elif entries:
                lines.append(header)
                lines.extend(entries)
    return "\n".join(lines) if lines else "(no content)"


# --- stage 2: rank RAG chunks before compressing ------------------------------

def rank_chunks(chunks: list, query: str, keep_verbatim: int = 2):
    """Return (verbatim, to_compress): top chunks stay untouched.

    Score = query-word overlap (x3) + informativeness. The chunk that
    actually answers the question is never the one that gets compressed.
    """
    qwords = set(re.findall(r"[a-z0-9]+", query.lower()))
    stop = {"the", "a", "an", "is", "are", "of", "to", "and", "in", "on", "for",
            "what", "how", "why", "does", "do", "it", "this", "that", "with"}

    if not (qwords - stop):
        # No query words to rank by: ranking by digit count would be
        # arbitrary — a digit-heavy chunk would outrank the prose that
        # carries the answer, for no reason at all. Keep original order.
        return list(chunks[:keep_verbatim]), list(chunks[keep_verbatim:])

    def score(chunk: str) -> int:
        words = set(re.findall(r"[a-z0-9]+", chunk.lower()))
        overlap = len((words & qwords) - stop)
        info = sum(1 for _ in re.finditer(r"\d", chunk))
        # Digits are only a tie-breaker, capped at 3: a chunk with 13
        # digits is not more informative than one with 3, and an
        # uncapped count lets digit-heavy distractors (query ids,
        # latencies, error codes) outrank the chunk that actually
        # answers the question — with 50 such distractors the answer
        # chunk never reaches the verbatim top-2.
        return overlap * 3 + min(info, 3)

    ranked = sorted(range(len(chunks)), key=lambda i: -score(chunks[i]))
    verbatim_idx = set(ranked[:keep_verbatim])
    return ([c for i, c in enumerate(chunks) if i in verbatim_idx],
            [c for i, c in enumerate(chunks) if i not in verbatim_idx])


# --- full pipeline -------------------------------------------------------------

def smart_pipeline(messages: list, query: str = "", budget: int = 4000,
                   keep_recent: int = 8, tool_max_tokens: int = 400,
                   rag_rate: float = 0.75):
    """Run the layered pipeline; return (messages, report).

    report maps each stage to its token count, so tests can show exactly
    where the savings came from — and prove facts survived.
    """
    report = {}
    msgs = list(messages)
    report["raw"] = count_messages(msgs)

    # A budget is a contract, not a hint: a negative budget is invalid
    # input (raise, do not silently return the input uncompacted), and
    # a zero budget means an empty history (the only output that fits).
    # Before this guard, budget=0 and budget=-50 both returned the input
    # unchanged — the caller was told nothing was saved while the
    # history it asked to compact came back whole.
    if budget < 0:
        raise ValueError("smart_pipeline budget must be >= 0, got {}".format(budget))
    if budget == 0:
        report["stage0_cache_ws"] = report["raw"]
        report["stage1_smart_truncate"] = report["raw"]
        report["stage3_compact"] = 0
        report["saved_pct"] = 100.0
        return [], report

    # Stage 0: whitespace + exact-duplicate tool outputs (lossless).
    cache = TokenCache()
    out = []
    for m in msgs:
        content = collapse_whitespace(str(m.get("content", "")))
        m = {**m, "content": content}
        if m.get("role") == "tool" and cache.get(content) is not None:
            out.append({**m, "content": "[cached: identical to earlier tool result]"})
        else:
            cache.put(content, True)
            out.append(m)
    msgs = out
    report["stage0_cache_ws"] = count_messages(msgs)

    # Stage 1+2: tool outputs — RAG chunks ranked GLOBALLY first (the chunk
    # that answers the query must never be the one compressed), then
    # smart-truncated (head + tail + error lines).
    rag_idx = [i for i, m in enumerate(msgs)
               if m.get("role") == "tool"
               and str(m.get("content", "")).startswith(("[retrieved]", "[retrieved doc"))]
    if rag_idx:
        contents = [str(msgs[i].get("content", "")) for i in rag_idx]
        verbatim, _ = rank_chunks(contents, query, keep_verbatim=2)
        verbatim_set = set(verbatim)
        for i in rag_idx:
            content = str(msgs[i].get("content", ""))
            if content not in verbatim_set:
                msgs[i] = {**msgs[i], "content": compress(content, rate=rag_rate)}
    out = []
    for m in msgs:
        if m.get("role") != "tool":
            out.append(m)
            continue
        out.append({**m, "content": smart_truncate(str(m.get("content", "")), tool_max_tokens, query=query)})
    msgs = out
    report["stage1_smart_truncate"] = count_messages(msgs)

    # Stage 3: rescue key facts from old tool outputs FIRST (pin them as a
    # system note so compaction can never drop them), then compact history
    # with a fact-aware summary.
    rescued = _rescue_facts(msgs, keep_recent, query=query)
    if rescued:
        note = {"role": "system",
                "content": "[key facts from earlier tool outputs — pinned]\n"
                           + "\n".join("- " + r for r in rescued)}
        idx = 0
        while idx < len(msgs) and msgs[idx].get("role") == "system":
            idx += 1
        msgs = msgs[:idx] + [note] + msgs[idx:]
        report["rescued_facts"] = len(rescued)
    msgs, _ = compact_history(msgs, max_tokens=budget, keep_recent=keep_recent,
                              summarizer=lambda block, max_tokens=250: fact_aware_summary(block, max_tokens=max_tokens))
    report["stage3_compact"] = count_messages(msgs)
    report["saved_pct"] = round(100 * (report["raw"] - report["stage3_compact"]) / max(report["raw"], 1), 1)
    return msgs, report
