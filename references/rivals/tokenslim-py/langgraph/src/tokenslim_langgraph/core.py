"""Convert LangChain messages to/from TokenSlim's dict format and trim them.

TokenSlim works on OpenAI-style dicts: ``{"role": ..., "content": ...}``.
LangGraph state holds LangChain message objects whose identity (``id``,
``tool_call_id``, ``name``) is load-bearing: the ``add_messages`` reducer
merges by ``id``, and the tool-calling protocol pairs every ``ToolMessage``
with the ``tool_calls`` entry of an earlier ``AIMessage`` via
``tool_call_id``. This module is the bridge that lets TokenSlim shrink
*contents* while those identities stay exactly where they were.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from langchain_core.messages import BaseMessage, ToolMessage
from tokenslim.smart import smart_pipeline

# LangChain message .type -> TokenSlim/OpenAI role.
_ROLE_BY_TYPE = {
    "system": "system",
    "human": "user",
    "ai": "assistant",
    "tool": "tool",
    "function": "tool",
    "chat": "user",
}

# Effectively unbounded history budget: with keep_recent >= len(messages)
# and a budget the history cannot exceed, smart_pipeline's stage 3
# (history compaction / summarisation) never engages. Only the
# structure-preserving stages run: whitespace collapse, exact-duplicate
# tool-output dedupe, and per-tool-message signal-aware truncation.
# That is a deliberate choice — see docs/INTEGRATION.md.
_NO_COMPACT_BUDGET = 10**12


def _content_to_text(content: Any) -> tuple[str, bool]:
    """Return ``(text, trimmable)`` for a LangChain message content.

    Plain strings are trimmable. A list of blocks is trimmable only when
    every block is text (a plain string or a ``{"type": "text"}`` dict);
    the joined text is what gets trimmed, and a changed result is written
    back as a plain string. Anything else (images, files, mixed blocks)
    is returned untrimmable and is never touched.
    """
    if isinstance(content, str):
        return content, True
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            else:
                return "", False
        return "\n".join(parts), True
    return "", False


def message_to_dict(msg: BaseMessage) -> dict:
    """Convert one LangChain message to a TokenSlim dict.

    Only ``role`` and ``content`` are meaningful to TokenSlim; identity
    fields are *not* copied into the dict — they never leave the original
    message object, which is what gets copied on write-back.
    """
    text, _ = _content_to_text(msg.content)
    return {"role": _ROLE_BY_TYPE.get(msg.type, "user"), "content": text}


def messages_to_dicts(messages: Iterable[BaseMessage]) -> list[dict]:
    """Convert a sequence of LangChain messages to TokenSlim dicts."""
    return [message_to_dict(m) for m in messages]


def _run_trim_pipeline(dicts: list[dict], *, tool_max_tokens: int,
                       query: str) -> tuple[list[dict], dict]:
    """Run smart_pipeline in its structure-preserving configuration.

    Returns ``(out_dicts, report)`` where ``out_dicts`` has the same
    length and order as ``dicts``. If a future TokenSlim version ever
    changes the structure despite the pinned configuration, fall back to
    trimming each tool dict on its own — same library, same per-message
    stage, still structure-safe.
    """
    out, report = smart_pipeline(
        dicts,
        query=query,
        budget=_NO_COMPACT_BUDGET,
        keep_recent=max(1, len(dicts)),
        tool_max_tokens=tool_max_tokens,
    )
    if len(out) != len(dicts):
        out = []
        for d in dicts:
            single, _ = smart_pipeline(
                [d],
                query=query,
                budget=_NO_COMPACT_BUDGET,
                keep_recent=1,
                tool_max_tokens=tool_max_tokens,
            )
            out.append(single[0] if single else d)
        report = dict(report)
        report["structure_fallback"] = True
    return out, report


def trim_messages(
    messages: Sequence[BaseMessage],
    *,
    tool_max_tokens: int = 400,
    query: str = "",
) -> tuple[list[BaseMessage], dict]:
    """Trim tool-message contents in a LangChain message list.

    Runs TokenSlim's ``smart_pipeline`` over the whole list (the pipeline
    needs the full context for duplicate detection), then writes trimmed
    contents back onto copies of the original ``ToolMessage`` objects.

    Guarantees:
    * same length, same order as the input;
    * only ``ToolMessage`` contents are ever replaced — human, system and
      AI messages come back as the *identical objects*;
    * a trimmed message is a ``model_copy`` of the original, so ``id``,
      ``tool_call_id``, ``name``, ``status`` and metadata are preserved
      exactly — the tool-calling protocol cannot break;
    * messages whose content is not plain text (e.g. image blocks) are
      never touched.

    Returns ``(new_messages, report)`` where ``report`` is TokenSlim's
    per-stage token report plus ``messages_trimmed``.
    """
    msgs = list(messages)
    if not msgs:
        return [], {"raw": 0, "stage3_compact": 0, "saved_pct": 0.0,
                    "messages_trimmed": 0}

    dicts = messages_to_dicts(msgs)
    out_dicts, report = _run_trim_pipeline(
        dicts, tool_max_tokens=tool_max_tokens, query=query)

    new_messages: list[BaseMessage] = []
    trimmed = 0
    for original, before, after in zip(msgs, dicts, out_dicts):
        if not isinstance(original, ToolMessage):
            new_messages.append(original)
            continue
        _, trimmable = _content_to_text(original.content)
        new_text = after.get("content", "")
        if not trimmable or new_text == before.get("content", ""):
            new_messages.append(original)
            continue
        new_messages.append(original.model_copy(update={"content": new_text}))
        trimmed += 1

    report = dict(report)
    report["messages_trimmed"] = trimmed
    return new_messages, report
