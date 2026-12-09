"""LangGraph node that trims tool outputs inside a running graph.

Wire it between the tools node and the model node::

    graph.add_node("tools", ToolNode(tools))
    graph.add_node("trim", trim_tool_messages)
    graph.add_edge("tools", "trim")
    graph.add_edge("trim", "model")

The node returns a minimal ``{"messages": [...]}`` update containing only
the messages whose content actually changed. Because each update is a
copy of the original message *with the same id*, LangGraph's
``add_messages`` reducer replaces the fat original in place — order,
ids, ``tool_call_id`` pairing, names and statuses are all preserved.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from .core import trim_messages


def trim_tool_messages(
    state: dict,
    *,
    tool_max_tokens: int = 400,
    query: str = "",
    report_key: Optional[str] = None,
) -> dict:
    """LangGraph node: trim ``ToolMessage`` contents in ``state``.

    Args:
        state: Graph state with a ``messages`` list (e.g. MessagesState).
        tool_max_tokens: Per-tool-message token cap passed to TokenSlim.
        query: Optional current question/task; TokenSlim scores lines
            that mention it higher, so the facts the run is about are
            the last to be trimmed.
        report_key: If given *and* your state schema declares this key,
            the TokenSlim stage report is included in the update under
            it (handy for observability). Ignored otherwise.

    Returns:
        ``{"messages": [changed messages only]}`` — an empty list for an
        empty or already-lean state, so the node is always a safe no-op
        when there is nothing to trim.
    """
    messages = state.get("messages") or []
    if not messages:
        return {"messages": []}

    new_messages, report = trim_messages(
        messages, tool_max_tokens=tool_max_tokens, query=query)
    updates = [new for old, new in zip(messages, new_messages) if new is not old]

    out: dict[str, Any] = {"messages": updates}
    if report_key is not None:
        out[report_key] = report
    return out


def make_trim_tool_messages_node(**kwargs: Any) -> Callable[[dict], dict]:
    """Return a pre-configured trim node (e.g. ``tool_max_tokens=200``).

    LangGraph nodes are plain callables taking only ``state``, so
    configuration goes through this factory::

        graph.add_node("trim", make_trim_tool_messages_node(tool_max_tokens=200))
    """

    def _node(state: dict) -> dict:
        return trim_tool_messages(state, **kwargs)

    _node.__name__ = "trim_tool_messages"
    return _node
