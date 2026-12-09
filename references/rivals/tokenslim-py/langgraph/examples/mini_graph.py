"""Mini LangGraph demo: a tool returns a huge redundant log; TokenSlim
trims it before the model ever re-reads it.

Runs fully offline — a stub chat model (no API keys) drives the graph:

    START -> model -> tools -> [trim] -> model -> END

The graph is run twice, with and without the TokenSlim trim node, and
the real token totals of both final states are printed.

    python examples/mini_graph.py
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import tokenslim_langgraph  # noqa: F401
except ImportError:  # running from a fresh clone without installing
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from tokenslim import count_messages

from tokenslim_langgraph import messages_to_dicts, trim_tool_messages


# --------------------------------------------------------------------------
# A big, redundant tool output: repeated heartbeats, the same traceback
# pasted over and over, an echoed JSON payload — plus a few unique facts
# (an ERROR, a trace id, an exit code) that must survive trimming.
# --------------------------------------------------------------------------

def build_big_log() -> str:
    lines = ["2026-11-28T03:12:01Z INFO  deploy-worker boot service=deploy build=4815"]
    for i in range(240):
        lines.append(
            f"2026-11-28T03:12:{1 + i % 50:02d}Z INFO  heartbeat ok worker=worker-7 "
            f"queue=0 cpu=11% mem=38% tick={i}"
        )
    traceback_block = [
        "Traceback (most recent call last):",
        '  File "deploy/worker.py", line 212, in run_job',
        "    payload = render(job.spec)",
        '  File "deploy/render.py", line 88, in render',
        "    return template.fill(spec)",
        "MemoryError: unable to allocate 2147483648 bytes for render buffer",
    ]
    for _ in range(12):
        lines.extend(traceback_block)
    payload = (
        '{"job_id": "job-88112", "service": "deploy", "region": "eu-west", '
        '"image": "registry.local/deploy:4815", "replicas": 3, '
        '"env": {"MODE": "prod", "LOG_LEVEL": "info", "FEATURE_X": "on"}}'
    )
    for _ in range(6):
        lines.append(f"2026-11-28T03:12:40Z DEBUG echo payload {payload}")
    lines.append(
        "2026-11-28T03:12:44Z ERROR job job-88112 FAILED exit_code=137 (OOM) "
        "worker=worker-7 trace_id=req-9f27c1"
    )
    lines.append("2026-11-28T03:12:45Z INFO  deploy-worker shutdown complete")
    return "\n".join(lines)


@tool
def dump_logs(service: str) -> str:
    """Return the raw log dump for a service."""
    return build_big_log()


# --------------------------------------------------------------------------
# Stub chat model: first turn asks for the logs, second turn answers
# from them. No network, no API key.
# --------------------------------------------------------------------------

class StubChatModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "stub-chat-model"

    def _generate(self, messages: list[BaseMessage], stop=None,
                  run_manager=None, **kwargs) -> ChatResult:
        if any(isinstance(m, ToolMessage) for m in messages):
            answer = AIMessage(
                content=(
                    "The deploy failed: worker-7 was OOM-killed "
                    "(exit_code=137) rendering job-88112; trace_id=req-9f27c1."
                ),
                id="ai-final",
            )
        else:
            answer = AIMessage(
                content="",
                tool_calls=[{
                    "name": "dump_logs",
                    "args": {"service": "deploy"},
                    "id": "call_1",
                    "type": "tool_call",
                }],
                id="ai-1",
            )
        return ChatResult(generations=[ChatGeneration(message=answer)])


# --------------------------------------------------------------------------
# The graph, with an optional trim node between tools and model.
# --------------------------------------------------------------------------

def build_graph(with_trim: bool):
    model = StubChatModel()

    def call_model(state: MessagesState) -> dict:
        return {"messages": [model.invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("model", call_model)
    graph.add_node("tools", ToolNode([dump_logs]))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition)
    if with_trim:
        graph.add_node("trim", trim_tool_messages)
        graph.add_edge("tools", "trim")
        graph.add_edge("trim", "model")
    else:
        graph.add_edge("tools", "model")
    return graph.compile()


def total_tokens(messages: list[BaseMessage]) -> int:
    return count_messages(messages_to_dicts(messages))


def tool_tokens(messages: list[BaseMessage]) -> int:
    return count_messages(
        messages_to_dicts([m for m in messages if isinstance(m, ToolMessage)]))


def main() -> None:
    prompt = {"messages": [{"role": "user",
                            "content": "Why did the deploy fail? Check the logs."}]}

    raw = build_graph(with_trim=False).invoke(prompt)
    slim = build_graph(with_trim=True).invoke(prompt)

    raw_total, slim_total = total_tokens(raw["messages"]), total_tokens(slim["messages"])
    raw_tool, slim_tool = tool_tokens(raw["messages"]), tool_tokens(slim["messages"])

    print("=== TokenSlim x LangGraph mini demo (offline, stub model) ===")
    print(f"tool output tokens : {raw_tool:>7,}  ->  {slim_tool:>5,}  "
          f"({100 * (raw_tool - slim_tool) / raw_tool:.1f}% saved)")
    print(f"total state tokens : {raw_total:>7,}  ->  {slim_total:>5,}  "
          f"({100 * (raw_total - slim_total) / raw_total:.1f}% saved)")
    print()
    print("final answer (trimmed run):")
    print(" ", slim["messages"][-1].content)
    print()
    print("trimmed tool output (what the model actually re-read):")
    tool_msg = next(m for m in slim["messages"] if isinstance(m, ToolMessage))
    print(tool_msg.content)


if __name__ == "__main__":
    main()
