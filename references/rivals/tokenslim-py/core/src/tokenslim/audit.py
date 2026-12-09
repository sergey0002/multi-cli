"""Token auditing: find where the tokens actually go before cutting anything.

Inspired by GitHub's "Daily Token Usage Auditor" pattern from the Agentic
Workflows blog post — measure first, then optimize what's actually big.
"""

from __future__ import annotations

import re
from collections import Counter

from .counter import count_messages, count_tokens

_WS_RUNS = re.compile(r"[ \t]{2,}")
_NL_RUNS = re.compile(r"\n{2,}")


def audit(messages: list, tools: list = None) -> dict:
    """Profile an OpenAI-style message list and surface waste.

    tools: optional list of tool schemas (dicts) sent with every request.
    """
    by_role = Counter()
    largest = []
    tool_tokens = 0
    whitespace_waste = 0
    contents = []

    for i, m in enumerate(messages):
        content = str(m.get("content", ""))
        n = count_tokens(content) + 4
        by_role[m.get("role", "?")] += n
        largest.append((n, i, m.get("role", "?")))
        if m.get("role") == "tool":
            tool_tokens += n
        stripped = _NL_RUNS.sub("\n", _WS_RUNS.sub(" ", content))
        whitespace_waste += count_tokens(content) - count_tokens(stripped)
        contents.append(content)

    duplicate_tool_outputs = 0
    seen = set()
    for c in contents:
        key = c.strip()
        if len(key) > 80:  # only bulky outputs matter
            if key in seen:
                duplicate_tool_outputs += 1
            seen.add(key)

    tool_schema_tokens = sum(count_tokens(str(t)) for t in (tools or []))
    largest.sort(reverse=True)

    report = {
        "total_tokens": count_messages(messages) + tool_schema_tokens,
        "by_role": dict(by_role),
        "tool_result_tokens": tool_tokens,
        "tool_schema_tokens": tool_schema_tokens,
        "largest_messages": largest[:5],
        "whitespace_waste_tokens": whitespace_waste,
        "duplicate_tool_outputs": duplicate_tool_outputs,
        "message_count": len(messages),
    }
    return report


def suggestions(report: dict) -> list:
    """Actionable cuts, biggest win first."""
    tips, total = [], report["total_tokens"]
    if report["tool_result_tokens"] > total * 0.3:
        tips.append(
            "tool results are {:.0f}% of context — run truncator.truncate_text / "
            "elide_old_tool_results".format(100 * report["tool_result_tokens"] / total)
        )
    if report["tool_schema_tokens"] > total * 0.15:
        tips.append(
            "tool schemas are {:.0f}% — send only the tools the current step needs".format(
                100 * report["tool_schema_tokens"] / total
            )
        )
    if report["whitespace_waste_tokens"] > total * 0.05:
        tips.append("repeated whitespace/newlines waste ~{} tokens — collapse them".format(report["whitespace_waste_tokens"]))
    if report["duplicate_tool_outputs"]:
        tips.append("{} duplicate tool outputs detected — cache them with TokenCache".format(report["duplicate_tool_outputs"]))
    if report["message_count"] > 40:
        tips.append("{} messages — compact_history will summarize the old tail".format(report["message_count"]))
    if not tips:
        tips.append("context looks lean — nothing obvious to cut")
    return tips
