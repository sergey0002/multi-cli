"""Shared fixtures: a conversation whose tool returned a huge log."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))

from langchain_core.messages import (  # noqa: E402
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from mini_graph import build_big_log  # noqa: E402

BIG_LOG = build_big_log()


def make_conversation() -> list:
    """System + human + AI(tool_call) + ToolMessage(huge log)."""
    return [
        SystemMessage(content="You are a deploy assistant.", id="sys-1"),
        HumanMessage(
            content="Why did the deploy fail?  \n\n\nCheck the logs.",
            id="hum-1",
        ),
        AIMessage(
            content="",
            tool_calls=[{
                "name": "dump_logs",
                "args": {"service": "deploy"},
                "id": "call_1",
                "type": "tool_call",
            }],
            id="ai-1",
        ),
        ToolMessage(
            content=BIG_LOG,
            tool_call_id="call_1",
            name="dump_logs",
            id="tool-1",
        ),
    ]
