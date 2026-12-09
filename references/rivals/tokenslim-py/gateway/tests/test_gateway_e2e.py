"""End-to-end tests: a real client -> the gateway subprocess -> the fake
upstream subprocess, over stdio. A direct client -> upstream connection
is the control for every comparison.
"""

import asyncio
import sys
from contextlib import asynccontextmanager

import anyio
import mcp_types as types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tokenslim import count_tokens

import fake_upstream as fu
from conftest import FAKE_UPSTREAM, subprocess_env

TIMEOUT = 60


def _params(command_args: list[str]) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable, args=command_args, env=subprocess_env()
    )


def direct_params() -> StdioServerParameters:
    return _params([str(FAKE_UPSTREAM)])


def gateway_params(*gateway_args: str) -> StdioServerParameters:
    return _params(
        ["-m", "tokenslim_gateway.cli", *gateway_args, "--", sys.executable, str(FAKE_UPSTREAM)]
    )


@asynccontextmanager
async def connect(params, message_handler=None):
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(
            read_stream, write_stream, message_handler=message_handler
        ) as session:
            await session.initialize()
            yield session


def run(coro):
    async def guarded():
        with anyio.fail_after(TIMEOUT):
            return await coro

    return asyncio.run(guarded())


def test_tools_list_matches_upstream():
    async def scenario():
        async with connect(direct_params()) as direct:
            expected = await direct.list_tools()
        async with connect(gateway_params()) as gateway:
            actual = await gateway.list_tools()
        return expected, actual

    expected, actual = run(scenario())
    assert [t.model_dump() for t in actual.tools] == [
        t.model_dump() for t in expected.tools
    ]


def test_big_result_trimmed_and_facts_survive():
    async def scenario():
        async with connect(direct_params()) as direct:
            raw = await direct.call_tool("big_log", {})
        async with connect(gateway_params()) as gateway:
            trimmed = await gateway.call_tool("big_log", {})
        return raw, trimmed

    raw, trimmed = run(scenario())
    assert trimmed.is_error is False
    assert len(trimmed.content) == 1
    assert isinstance(trimmed.content[0], types.TextContent)
    before = count_tokens(raw.content[0].text)
    after = count_tokens(trimmed.content[0].text)
    assert after <= 0.2 * before  # >= 80% fewer tokens
    for fact in fu.FACTS:
        assert fact in trimmed.content[0].text


def test_error_result_passes_through_untrimmed():
    async def scenario():
        async with connect(gateway_params()) as gateway:
            return await gateway.call_tool("fail", {})

    result = run(scenario())
    assert result.is_error is True
    assert result.content[0].text == fu.ERROR_TEXT


def test_small_result_untouched():
    async def scenario():
        async with connect(gateway_params()) as gateway:
            return await gateway.call_tool("small", {})

    result = run(scenario())
    assert result.is_error is False
    assert result.content[0].text == fu.SMALL_TEXT


def test_prompts_and_resources_forwarded():
    async def scenario():
        async with connect(gateway_params()) as gateway:
            prompts = await gateway.list_prompts()
            prompt = await gateway.get_prompt(fu.PROMPT_NAME, {"name": "Kamal"})
            resources = await gateway.list_resources()
            resource = await gateway.read_resource(fu.RESOURCE_URI)
        return prompts, prompt, resources, resource

    prompts, prompt, resources, resource = run(scenario())
    assert [p.name for p in prompts.prompts] == [fu.PROMPT_NAME]
    assert prompt.messages[0].content.text == "Say hello to Kamal."
    assert [r.name for r in resources.resources] == ["fixture"]
    assert resource.contents[0].text == fu.RESOURCE_TEXT


def test_upstream_notification_is_forwarded():
    received: list = []

    async def handler(message):
        received.append(message)

    async def scenario():
        async with connect(gateway_params(), message_handler=handler) as gateway:
            await gateway.call_tool("big_log", {})
            for _ in range(60):  # up to ~3s for the notification to arrive
                if any(
                    isinstance(m, types.ToolListChangedNotification) for m in received
                ):
                    return True
                await anyio.sleep(0.05)
        return False

    assert run(scenario()) is True


def test_trim_descriptions_flag():
    async def scenario():
        async with connect(direct_params()) as direct:
            raw = await direct.list_tools()
        async with connect(gateway_params("--trim-descriptions", "20")) as gateway:
            trimmed = await gateway.list_tools()
        return raw, trimmed

    raw, trimmed = run(scenario())
    raw_tool = raw.tools[0]
    trimmed_tool = trimmed.tools[0]
    assert trimmed_tool.name == raw_tool.name
    assert trimmed_tool.input_schema == raw_tool.input_schema
    assert count_tokens(trimmed_tool.description) < count_tokens(raw_tool.description)
    # smart_truncate has a floor at tiny budgets: the elision marker plus
    # minimum head/tail fragments put a 20-token cap at ~36 tokens out.
    # What the flag promises is a drastic cut, not an exact fit.
    assert count_tokens(trimmed_tool.description) <= 40
