"""Tests for TokenSlimMiddleware (langchain >= 1.0 agent middleware)."""

from __future__ import annotations

import asyncio

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallRequest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage

from tokenslim_langgraph import TokenSlimMiddleware

from conftest import BIG_LOG
from mini_graph import dump_logs


class _FakeModel(GenericFakeChatModel):
    """GenericFakeChatModel + the bind_tools create_agent asks for."""

    def bind_tools(self, tools, **kwargs):  # noqa: D102 - test shim
        return self


def _request() -> ToolCallRequest:
    return ToolCallRequest(
        tool_call={
            "name": "dump_logs",
            "args": {"service": "deploy"},
            "id": "call_9",
            "type": "tool_call",
        },
        tool=dump_logs,
        state={"messages": []},
        runtime=None,
    )


def _handler(request: ToolCallRequest) -> ToolMessage:
    return ToolMessage(
        content=BIG_LOG,
        tool_call_id=request.tool_call["id"],
        name="dump_logs",
        id="t-9",
    )


def test_wrap_tool_call_trims_result_and_keeps_identity():
    mw = TokenSlimMiddleware(tool_max_tokens=200)
    result = mw.wrap_tool_call(_request(), _handler)

    assert isinstance(result, ToolMessage)
    assert result.id == "t-9"
    assert result.tool_call_id == "call_9"
    assert result.name == "dump_logs"
    assert len(result.content) < len(BIG_LOG) // 10
    assert "exit_code=137" in result.content


def test_awrap_tool_call_trims_result():
    mw = TokenSlimMiddleware(tool_max_tokens=200)

    async def ahandler(request: ToolCallRequest) -> ToolMessage:
        return _handler(request)

    result = asyncio.run(mw.awrap_tool_call(_request(), ahandler))
    assert isinstance(result, ToolMessage)
    assert result.tool_call_id == "call_9"
    assert len(result.content) < len(BIG_LOG) // 10


def test_create_agent_trims_tool_results_before_context():
    fake = _FakeModel(messages=iter([
        AIMessage(
            content="",
            tool_calls=[{
                "name": "dump_logs",
                "args": {"service": "deploy"},
                "id": "call_1",
                "type": "tool_call",
            }],
        ),
        AIMessage(content="done"),
    ]))
    agent = create_agent(
        fake,
        tools=[dump_logs],
        middleware=[TokenSlimMiddleware(tool_max_tokens=200)],
    )
    out = agent.invoke({"messages": [{"role": "user", "content": "check the logs"}]})

    tool_msgs = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 1
    assert tool_msgs[0].tool_call_id == "call_1"
    assert len(tool_msgs[0].content) < len(BIG_LOG) // 10
    assert out["messages"][-1].content == "done"
