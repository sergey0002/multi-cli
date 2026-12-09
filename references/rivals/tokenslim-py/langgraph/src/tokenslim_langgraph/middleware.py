"""LangChain agent middleware: trim tool results at the source.

``TokenSlimMiddleware`` hooks ``wrap_tool_call`` — the tool runs, and the
``ToolMessage`` it produces is trimmed *before* it is appended to the
agent's state, so the fat original never enters the context at all
(every later model call re-reads history; trimming at the source pays
on every one of them).

Usage with ``create_agent`` (langchain >= 1.0)::

    from langchain.agents import create_agent
    from tokenslim_langgraph import TokenSlimMiddleware

    agent = create_agent(
        model,
        tools=[...],
        middleware=[TokenSlimMiddleware(tool_max_tokens=400)],
    )

The trimmed result is a copy of the handler's ``ToolMessage`` with the
same ``id`` and ``tool_call_id`` — the tool-calling protocol is
untouched. If a tool returns a ``Command`` whose update carries
messages, the ``ToolMessage`` entries inside it are trimmed the same
way.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from .core import trim_messages


class TokenSlimMiddleware(AgentMiddleware):
    """Trim tool results with TokenSlim before they reach the context.

    Args:
        tool_max_tokens: Per-tool-result token cap passed to TokenSlim.
        query: Optional current task description; TokenSlim keeps lines
            that mention it preferentially.
    """

    def __init__(self, *, tool_max_tokens: int = 400, query: str = "") -> None:
        super().__init__()
        self.tool_max_tokens = tool_max_tokens
        self.query = query

    def _trim_result(self, result: Any) -> Any:
        if isinstance(result, ToolMessage):
            trimmed, _ = trim_messages(
                [result],
                tool_max_tokens=self.tool_max_tokens,
                query=self.query,
            )
            return trimmed[0]
        if isinstance(result, Command) and isinstance(result.update, dict):
            msgs = result.update.get("messages")
            if msgs:
                trimmed, _ = trim_messages(
                    list(msgs),
                    tool_max_tokens=self.tool_max_tokens,
                    query=self.query,
                )
                if any(new is not old for old, new in zip(msgs, trimmed)):
                    update = dict(result.update)
                    update["messages"] = trimmed
                    return Command(
                        goto=result.goto,
                        update=update,
                        graph=result.graph,
                    )
        return result

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        """Run the tool, then trim its result before it is stored."""
        return self._trim_result(handler(request))

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command]],
    ) -> ToolMessage | Command:
        """Async version of :meth:`wrap_tool_call`."""
        return self._trim_result(await handler(request))
