"""Tests for the LangGraph node and the trim_messages core."""

from __future__ import annotations

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph.message import add_messages
from tokenslim import count_messages

from tokenslim_langgraph import (
    make_trim_tool_messages_node,
    messages_to_dicts,
    trim_messages,
    trim_tool_messages,
)

from conftest import BIG_LOG, make_conversation


def _tokens(messages) -> int:
    return count_messages(messages_to_dicts(messages))


def test_trimming_preserves_tool_message_identity():
    msgs = make_conversation()
    new, _ = trim_messages(msgs)

    tool = new[3]
    assert isinstance(tool, ToolMessage)
    assert tool.id == "tool-1"
    assert tool.tool_call_id == "call_1"
    assert tool.name == "dump_logs"
    assert tool.content != BIG_LOG
    assert len(tool.content) < len(BIG_LOG)


def test_tool_call_pairing_stays_valid():
    msgs = make_conversation()
    new, _ = trim_messages(msgs)

    called_ids = {
        tc["id"]
        for m in new if isinstance(m, AIMessage)
        for tc in (m.tool_calls or [])
    }
    answered_ids = {m.tool_call_id for m in new if isinstance(m, ToolMessage)}
    # Every tool result still answers exactly one issued tool call.
    assert answered_ids == called_ids == {"call_1"}


def test_key_facts_survive_trimming():
    # The ERROR line and the identifiers it carries are the facts the
    # run is about; TokenSlim's signal scoring keeps them while the
    # repeated bulk around them is elided.
    msgs = make_conversation()
    new, _ = trim_messages(msgs)
    content = new[3].content
    assert "exit_code=137" in content
    assert "req-9f27c1" in content
    assert "job-88112" in content
    assert "FAILED" in content


def test_huge_redundant_log_shrinks_by_a_large_factor():
    msgs = make_conversation()
    before = _tokens(msgs)
    new, report = trim_messages(msgs)
    after = _tokens(new)
    assert report["messages_trimmed"] == 1
    assert after * 5 < before  # measured ~15x; require at least 5x


def test_human_and_system_messages_are_untouched():
    msgs = make_conversation()
    new, _ = trim_messages(msgs)
    # Identical objects: not copied, not whitespace-collapsed, nothing.
    assert new[0] is msgs[0]
    assert new[1] is msgs[1]
    assert new[2] is msgs[2]
    # The human message keeps its trailing spaces and blank lines.
    assert new[1].content == "Why did the deploy fail?  \n\n\nCheck the logs."


def test_node_update_merges_in_place_by_id():
    msgs = make_conversation()
    update = trim_tool_messages({"messages": msgs})

    # Only the trimmed ToolMessage is in the update.
    assert [m.id for m in update["messages"]] == ["tool-1"]

    merged = add_messages(msgs, update["messages"])
    assert [m.id for m in merged] == ["sys-1", "hum-1", "ai-1", "tool-1"]
    assert merged[3].tool_call_id == "call_1"
    assert len(merged[3].content) < len(BIG_LOG)
    # Untouched messages survive the merge byte-identical.
    assert merged[1].content == msgs[1].content


def test_empty_state_is_a_noop():
    assert trim_tool_messages({"messages": []}) == {"messages": []}
    assert trim_tool_messages({}) == {"messages": []}
    new, report = trim_messages([])
    assert new == []
    assert report["messages_trimmed"] == 0


def test_small_tool_output_is_left_alone():
    msgs = [
        HumanMessage(content="hi", id="h-1"),
        ToolMessage(content="ok: 3 rows", tool_call_id="c-1", id="t-1"),
    ]
    update = trim_tool_messages({"messages": msgs})
    assert update == {"messages": []}


def test_duplicate_tool_outputs_are_deduped_with_ids_intact():
    msgs = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "dump_logs", "args": {}, "id": "call_1", "type": "tool_call"},
                {"name": "dump_logs", "args": {}, "id": "call_2", "type": "tool_call"},
            ],
            id="ai-1",
        ),
        ToolMessage(content=BIG_LOG, tool_call_id="call_1", name="dump_logs", id="tool-1"),
        ToolMessage(content=BIG_LOG, tool_call_id="call_2", name="dump_logs", id="tool-2"),
    ]
    new, _ = trim_messages(msgs)
    assert new[1].id == "tool-1" and new[2].id == "tool-2"
    assert new[2].tool_call_id == "call_2"
    # The second identical dump collapses to the cache marker.
    assert "cached" in new[2].content
    assert _tokens(new) * 5 < _tokens(msgs)


def test_configured_node_factory():
    node = make_trim_tool_messages_node(tool_max_tokens=100)
    update = node({"messages": make_conversation()})
    assert [m.id for m in update["messages"]] == ["tool-1"]
    assert _tokens(update["messages"]) <= _tokens(make_conversation()) // 10
