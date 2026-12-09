"""A tiny fake upstream MCP server, for the demo and the test suite.

Run it directly (it speaks MCP over stdio):

    python examples/fake_upstream.py

Tools:
  * ``big_log`` — returns a large, highly redundant build log with a few
    unique facts buried in it (see FACTS). Also emits a
    ``notifications/tools/list_changed`` while handling the call, so
    notification forwarding through the gateway can be observed.
  * ``fail`` — returns an ``isError`` result (must pass through the
    gateway byte-identical).
  * ``small`` — returns a short text, already under any sane cap.

Plus one prompt (``greet``) and one resource (``file:///fixture.txt``)
so prompt/resource forwarding can be exercised too.
"""

from __future__ import annotations

import asyncio

import mcp_types as types
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.stdio import stdio_server

# The facts embedded in the big log. Tests assert every one of these
# survives trimming; the demo prints the check.
FACT_JOB = "job-88112"
FACT_TRACE = "req-9f27c1"
FACT_ERROR = "exit_code=137"
FACT_TESTS = "tests_passed=342"
FACTS = [FACT_JOB, FACT_TRACE, FACT_ERROR, FACT_TESTS]

ERROR_TEXT = (
    "ERROR kaboom: database connection refused at db-7.internal:5432 "
    "(attempt 3 of 3, giving up)"
)
SMALL_TEXT = "all good: 3 rows updated"
RESOURCE_URI = "file:///fixture.txt"
RESOURCE_TEXT = "fixture resource body: the quick brown fox\n"
PROMPT_NAME = "greet"


def build_log() -> str:
    """~34k chars of log: mostly exact-duplicate heartbeat lines."""
    lines = [
        f"2026-11-28T09:15:01Z INFO build started {FACT_JOB} "
        f"trace_id={FACT_TRACE} pipeline=nightly",
    ]
    lines += [
        "2026-11-28T09:15:02Z INFO worker-3 heartbeat ok step=ingest elapsed_ms=1000"
    ] * 240
    lines += [
        f"2026-11-28T09:16:0{i % 10}Z INFO worker-1 fetching shard batch "
        f"progress={i} rows=500"
        for i in range(60)
    ]
    lines.append(
        f"2026-11-28T09:17:44Z ERROR deploy stage failed {FACT_ERROR} "
        "reason=OOMKilled container=api"
    )
    lines += [
        "2026-11-28T09:17:45Z INFO worker-3 heartbeat ok step=ingest elapsed_ms=1000"
    ] * 120
    lines.append(
        f"2026-11-28T09:18:02Z INFO SUMMARY {FACT_TESTS} tests_failed=1 "
        f"duration_ms=98412 {FACT_JOB} done"
    )
    return "\n".join(lines)


BIG_LOG = build_log()

LONG_DESCRIPTION = " ".join(
    ["Returns the full nightly build log for the requested job, including"
     " every worker heartbeat, shard fetch progress line and the final"
     " summary, completely unfiltered and unabridged."] * 6
)


async def _list_tools(ctx, params):
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name="big_log",
                description=LONG_DESCRIPTION,
                input_schema={"type": "object", "properties": {}},
            ),
            types.Tool(
                name="fail",
                description="Always returns an error result.",
                input_schema={"type": "object", "properties": {}},
            ),
            types.Tool(
                name="small",
                description="Returns a short confirmation line.",
                input_schema={"type": "object", "properties": {}},
            ),
        ]
    )


async def _call_tool(ctx, params):
    if params.name == "big_log":
        # Exercise upstream -> downstream notification forwarding.
        await ctx.session.send_notification(types.ToolListChangedNotification())
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=BIG_LOG)]
        )
    if params.name == "fail":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=ERROR_TEXT)],
            is_error=True,
        )
    if params.name == "small":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=SMALL_TEXT)]
        )
    raise ValueError(f"unknown tool: {params.name}")


async def _list_prompts(ctx, params):
    return types.ListPromptsResult(
        prompts=[
            types.Prompt(
                name=PROMPT_NAME,
                description="A greeting prompt.",
                arguments=[
                    types.PromptArgument(
                        name="name", description="Who to greet", required=True
                    )
                ],
            )
        ]
    )


async def _get_prompt(ctx, params):
    who = (params.arguments or {}).get("name", "world")
    return types.GetPromptResult(
        description="A greeting prompt.",
        messages=[
            types.PromptMessage(
                role="user",
                content=types.TextContent(type="text", text=f"Say hello to {who}."),
            )
        ],
    )


async def _list_resources(ctx, params):
    return types.ListResourcesResult(
        resources=[
            types.Resource(
                name="fixture",
                uri=RESOURCE_URI,
                description="A fixture text resource.",
                mime_type="text/plain",
            )
        ]
    )


async def _read_resource(ctx, params):
    return types.ReadResourceResult(
        contents=[
            types.TextResourceContents(
                uri=RESOURCE_URI,
                text=RESOURCE_TEXT,
                mime_type="text/plain",
            )
        ]
    )


def make_server() -> Server:
    return Server(
        "fake-upstream",
        version="0.0.1",
        instructions="Fake upstream used by tokenslim-gateway demos and tests.",
        on_list_tools=_list_tools,
        on_call_tool=_call_tool,
        on_list_prompts=_list_prompts,
        on_get_prompt=_get_prompt,
        on_list_resources=_list_resources,
        on_read_resource=_read_resource,
    )


async def _main() -> None:
    server = make_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(
                notification_options=NotificationOptions(tools_changed=True)
            ),
        )


if __name__ == "__main__":
    asyncio.run(_main())
