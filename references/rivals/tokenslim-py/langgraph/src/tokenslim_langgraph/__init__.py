"""TokenSlim × LangGraph/LangChain integration.

Trim agent tool outputs with TokenSlim before they re-enter the context
— without breaking the tool-calling protocol.

Two entry points:

* :func:`trim_tool_messages` — a LangGraph node that trims the tool
  messages already in graph state, in place, by id.
* :class:`TokenSlimMiddleware` — LangChain agent middleware that trims
  each tool result at the moment it is produced.

Plus :func:`trim_messages`, the message-list function both are built on.
"""

from __future__ import annotations

from typing import Any

from .core import message_to_dict, messages_to_dicts, trim_messages
from .node import make_trim_tool_messages_node, trim_tool_messages

__version__ = "0.1.0"

__all__ = [
    "TokenSlimMiddleware",
    "make_trim_tool_messages_node",
    "message_to_dict",
    "messages_to_dicts",
    "trim_messages",
    "trim_tool_messages",
    "__version__",
]


def __getattr__(name: str) -> Any:
    # Lazy: importing the node/core needs only langgraph + langchain-core;
    # the middleware additionally needs langchain itself.
    if name == "TokenSlimMiddleware":
        from .middleware import TokenSlimMiddleware

        return TokenSlimMiddleware
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
