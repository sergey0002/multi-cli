"""Demo: the same tool call, direct vs through the TokenSlim Gateway.

    python examples/demo.py

Spawns the fake upstream twice — once directly, once behind the
gateway (with --stats) — calls its ``big_log`` tool both ways and
prints the real token counts, the facts check, and the gateway's own
stderr stats lines. No API keys, no network: everything is local stdio.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("TOKENSLIM_NO_TIKTOKEN", "1")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tokenslim import count_tokens

HERE = Path(__file__).resolve().parent
FAKE = HERE / "fake_upstream.py"
sys.path.insert(0, str(HERE))

import fake_upstream as fu  # noqa: E402


def _env() -> dict[str, str]:
    env = dict(os.environ)
    try:
        import tokenslim_gateway  # noqa: F401
    except ImportError:
        # Running from a source checkout without installing: make the
        # gateway subprocess able to import the package.
        src = str(HERE.parent / "src")
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return env


async def _call_big_log(params: StdioServerParameters, errlog=None) -> str:
    kwargs = {} if errlog is None else {"errlog": errlog}
    async with stdio_client(params, **kwargs) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool("big_log", {})
            return result.content[0].text


async def main() -> None:
    env = _env()
    direct = StdioServerParameters(
        command=sys.executable, args=[str(FAKE)], env=env
    )
    raw_text = await _call_big_log(direct)
    before = count_tokens(raw_text)

    with tempfile.TemporaryFile(mode="w+") as stats_log:
        gateway = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "tokenslim_gateway.cli",
                "--stats",
                "--",
                sys.executable,
                str(FAKE),
            ],
            env=env,
        )
        trimmed_text = await _call_big_log(gateway, errlog=stats_log)
        stats_log.seek(0)
        stats_output = stats_log.read().strip()

    after = count_tokens(trimmed_text)
    saved = 100.0 * (before - after) / before
    print("TokenSlim Gateway demo — tool 'big_log' (fake upstream, local stdio)")
    print(f"  direct from upstream : {before:>7,} tokens")
    print(f"  through the gateway  : {after:>7,} tokens  (-{saved:.1f}%)")
    facts_ok = all(fact in trimmed_text for fact in fu.FACTS)
    print(f"  facts preserved      : {facts_ok}  ({', '.join(fu.FACTS)})")
    print()
    print("gateway --stats output (stderr):")
    for line in stats_output.splitlines():
        print(f"  {line}")


if __name__ == "__main__":
    asyncio.run(main())
