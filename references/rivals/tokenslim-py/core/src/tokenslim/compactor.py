"""Conversation-history compaction, inspired by letta-ai/letta (MemGPT).

Old tool results get replaced with tiny stubs ("context editing"), and when
the history still exceeds the budget the oldest block collapses into a single
summary message. Recent turns always stay verbatim.
"""

from __future__ import annotations

import inspect

from .counter import count_messages, count_tokens
from .truncator import truncate_text

TOOL_STUB = "[earlier tool output elided: {} tokens]"
SUMMARY_HEADER = "[earlier conversation summarized]"


def elide_old_tool_results(messages: list, keep_recent: int = 6):
    """Replace tool outputs older than the last ``keep_recent`` messages with stubs.

    A stub is only used when it is actually smaller than the content —
    eliding a 4-token output into a 10-token stub would inflate the context.
    """
    cutoff = len(messages) - keep_recent
    out, elided = [], 0
    for i, m in enumerate(messages):
        if i < cutoff and m.get("role") == "tool":
            content = str(m.get("content", ""))
            n = count_tokens(content)
            stub = TOOL_STUB.format(n)
            stub_tokens = count_tokens(stub)
            if stub_tokens < n:
                elided += n - stub_tokens
                out.append({**m, "content": stub})
            else:
                out.append(m)
        else:
            out.append(m)
    return out, elided


def summarize_text(text: str, max_sentences: int = 3) -> str:
    """Extractive fallback summarizer: keep the opening sentences."""
    import re

    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(sentences[:max_sentences])


def _extractive(messages: list) -> str:
    lines = []
    for m in messages:
        role = m.get("role", "?")
        if role in ("tool", "system"):
            continue
        content = str(m.get("content", ""))
        if content.strip():
            lines.append("{}: {}".format(role, summarize_text(content, 2)))
    return summarize_text("\n".join(lines), 6) if lines else "(no content)"


def compact_history(messages: list, max_tokens: int, keep_recent: int = 6, summarizer=None):
    """Return ``(compact_messages, saved_tokens)`` within ``max_tokens``.

    Strategy, cheapest first:
    1. elide tool results outside the recent tail
    2. summarize the oldest non-system block into one message (repeat as needed)
    ``summarizer``: callable(list_of_messages) -> str; defaults to extractive.
    Plug an LLM call in here for higher-quality summaries.

    A negative ``max_tokens`` is invalid input (raise); zero means an
    empty history — the only output that fits a zero budget. Before this
    guard a zero or negative budget returned the input unchanged, which
    silently violated the budget the caller asked for.
    """
    if max_tokens < 0:
        raise ValueError("compact_history max_tokens must be >= 0, got {}".format(max_tokens))
    before = count_messages(messages)
    if max_tokens == 0:
        return [], before
    summarize = summarizer or _extractive
    # keep_recent <= 0 means "keep nothing verbatim": every turn is old.
    # (Plain ``[-keep_recent:]`` would silently keep EVERYTHING when
    # keep_recent is 0, because ``[-0:]`` is ``[0:]`` — the budget then
    # never engages and the caller gets an over-budget history back.)
    keep_recent = max(0, keep_recent)
    msgs, _ = elide_old_tool_results(messages, keep_recent)

    prev = count_messages(msgs)
    while prev > max_tokens:
        non_system = [i for i, m in enumerate(msgs) if m.get("role") != "system"]
        tail = set(non_system[-keep_recent:]) if keep_recent > 0 else set()
        head = [i for i in non_system if i not in tail]
        if not head:
            break  # only system + recent tail left; nothing safe to summarize
        cut = head[-1] + 1
        block, rest = msgs[:cut], msgs[cut:]
        system = [m for m in block if m.get("role") == "system"]
        # The summary must fit the room the budget leaves after the
        # tail: a fixed 250-token summary already exceeds a 200-token
        # budget, so the loop re-summarizes it and the last-resort
        # blind trim then chops the facts out mid-sentence. Tell the
        # summarizer the room it has; summarizers that take only the
        # block keep working unchanged.
        room = max(40, max_tokens - count_messages(rest)
                   - count_messages(system) - count_tokens(SUMMARY_HEADER) - 4)
        try:
            params = inspect.signature(summarize).parameters
            accepts_budget = ("max_tokens" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in params.values()))
        except (TypeError, ValueError):
            accepts_budget = False
        summary_text = (summarize(block, max_tokens=room) if accepts_budget
                        else summarize(block))
        summary = {"role": "user", "content": SUMMARY_HEADER + "\n" + summary_text}
        candidate = system + [summary] + rest
        now = count_messages(candidate)
        if now >= prev:
            break  # summary would inflate (e.g. no-condensation extractive) -> stop
        msgs = candidate
        prev = now

    # Last resort: the recent tail alone is still over budget -> hard-trim
    # each oversized message (guarantees termination and the budget).
    # System messages are trimmed too: exempting them lets a pair of long
    # system prompts return 263 tokens against a budget of 100, which
    # silently breaks the contract the caller asked for. The one
    # exception is the pinned rescue note (the "[key facts ..." system
    # message): it exists precisely to survive compaction, and trimming
    # it would delete the facts it protects. If the note alone exceeds
    # the budget, the budget cannot be met — that case is pathological
    # and the count still tells the caller.
    #
    # Two rules, both learned in round 4 (second-round summary at
    # budget 50 returned 68 tokens with the facts chopped out):
    #   * A summary message is RE-CONDENSED with the summarizer at its
    #     share, never blind-chopped: truncate_text keeps head+tail of
    #     the text, which lands mid-sentence and deletes the ledger
    #     lines at the end that carry the facts. The share is a BODY
    #     cap for summaries (the "[earlier conversation summarized]"
    #     header is extra), because the header alone eats 6 tokens.
    #   * The total is VERIFIED and the loop keeps shrinking until it
    #     fits: a fixed 20-token floor per message let 3 messages
    #     return 68 tokens against a budget of 50, and truncate_text
    #     estimates by characters so a pass can overshoot its cap.
    #     Shrinking prefers non-summary messages (the summary is the
    #     condensed history — cutting it first deletes the facts to
    #     save the filler); when nothing can shrink further, the
    #     largest non-essential message is dropped.
    if count_messages(msgs) > max_tokens:
        def _is_pinned(m) -> bool:
            return str(m.get("content", "")).startswith("[key facts")

        def _is_summary(m) -> bool:
            return str(m.get("content", "")).startswith(SUMMARY_HEADER)

        def _recondense(m, body_cap: int):
            content = str(m.get("content", ""))
            body = content[len(SUMMARY_HEADER):].strip()
            if not body or body_cap < 8:
                return {**m, "content": SUMMARY_HEADER + "\n(no content)"}
            try:
                params = inspect.signature(summarize).parameters
                accepts = ("max_tokens" in params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD
                    for p in params.values()))
            except (TypeError, ValueError):
                accepts = False
            new_body = (summarize([{"role": "user", "content": body}], max_tokens=body_cap)
                        if accepts
                        else summarize([{"role": "user", "content": body}]))
            # A summarizer that ignores the cap (the default extractive
            # one takes no budget) would return the body unchanged and
            # the last resort could never shrink the summary at all —
            # a 703-token summary against a 600-token budget survived
            # exactly that way (round 4, stress t1). Enforce the cap
            # here, summarizer-agnostic: head+tail keeps the first
            # lines and the ledger lines at the end.
            if count_tokens(new_body) > body_cap:
                new_body = truncate_text(new_body, max(8, body_cap))
            return {**m, "content": SUMMARY_HEADER + "\n" + new_body}

        def _trim_to(m, cap: int):
            if _is_pinned(m):
                return m
            if _is_summary(m):
                return _recondense(m, cap)
            content = str(m.get("content", ""))
            if count_tokens(content) > cap:
                # Signal-aware trim, not a blind head+tail cut: a blind
                # cut deletes whatever sits in the middle of a long
                # message — a mid-list fs-search path, a buried trace
                # id — while the signal-aware trimmer keeps anchors +
                # high-signal lines at the same token budget. Strip our
                # own trailing elision-marker line first: stage-1 output
                # is single-line JSON + marker, and the marker makes the
                # JSON unparsable, so the trimmer falls back to line
                # logic that mangles the head of a single-line document
                # (the first result's sha, the first ERROR's trace).
                # Without the marker it trims structurally and keeps the
                # anchors. (The re-trim writes a fresh marker counting
                # this trim only, so the total elision vs the raw input
                # is understated — facts outrank marker arithmetic.)
                # Deferred import: smart.py imports compact_history from
                # here, so a top-level import would be circular.
                original = content
                try:
                    from .smart import smart_truncate
                    lines = content.splitlines()
                    if lines and lines[-1].startswith("...["):
                        content = "\n".join(lines[:-1])
                    trimmed = smart_truncate(content, max_tokens=max(8, cap))
                except Exception:
                    trimmed = None
                if trimmed is not None and count_tokens(trimmed) <= cap:
                    return {**m, "content": trimmed}
                return {**m, "content": truncate_text(original, max(8, cap))}
            return m

        # Trim only as much as the budget demands: an equal share for
        # every message would gut the summary (a 480-token summary cut
        # to 75 when only 107 tokens had to go) for no reason. Each
        # pass trims the largest shrinkable message by exactly the
        # excess, non-summaries first; the summary is the condensed
        # history, so it is cut only when nothing else can shrink.
        guard = 0
        while count_messages(msgs) > max_tokens and guard < 64:
            guard += 1
            over = count_messages(msgs) - max_tokens
            # Largest non-summary message first; summaries only when
            # nothing else can shrink (their facts are the point).
            order = sorted(range(len(msgs)),
                           key=lambda i: (_is_summary(msgs[i]),
                                          -count_tokens(str(msgs[i].get("content", "")))))
            progressed = False
            for i in order:
                m = msgs[i]
                if _is_pinned(m):
                    continue
                size = count_tokens(str(m.get("content", "")))
                if size <= 8:
                    continue
                new_m = _trim_to(m, max(8, size - over))
                new_size = count_tokens(str(new_m.get("content", "")))
                if new_size < size:
                    msgs[i] = new_m
                    progressed = True
                    break
            if progressed:
                continue
            # Nothing can shrink further: drop the largest message that
            # is neither the pinned note, the summary, nor a system
            # message (the system prompt is the instruction — dropping
            # it to save a few tokens changes what the model is asked
            # to do; a huge system message is trimmed, not dropped).
            droppable = [i for i, m in enumerate(msgs)
                         if not _is_pinned(m) and not _is_summary(m)
                         and m.get("role") != "system"]
            if not droppable:
                break
            drop_i = max(droppable,
                         key=lambda i: count_tokens(str(msgs[i].get("content", ""))))
            del msgs[drop_i]

    return msgs, before - count_messages(msgs)
