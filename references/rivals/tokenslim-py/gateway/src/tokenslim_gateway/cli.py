"""Command line: ``tokenslim-gateway [options] -- <upstream command> [args...]``

The gateway's own stdout is the MCP protocol channel for the downstream
client — nothing but protocol frames may ever be written to it. All
human-facing output (usage, errors, --stats) goes to stderr. The
upstream server inherits this process's environment and its stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

import mcp_types as types
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.stdio import stdio_server

from . import __version__
from .gateway import Gateway
from .trim import TrimStats

USAGE = (
    "usage: tokenslim-gateway [--tool-max-tokens N] [--trim-descriptions N] "
    "[--stats] -- <upstream command> [args...]"
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tokenslim-gateway",
        description="MCP proxy that trims upstream tool results with TokenSlim.",
    )
    parser.add_argument(
        "--tool-max-tokens",
        type=int,
        default=400,
        help="token cap applied to each text block of a tool result (default: 400)",
    )
    parser.add_argument(
        "--trim-descriptions",
        type=int,
        default=None,
        metavar="N",
        help="also cap tool descriptions in tools/list at N tokens (default: off)",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="write one line per trimmed call, plus session totals, to stderr",
    )
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def _parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    if "--" not in argv:
        if any(a in ("-h", "--help", "--version") for a in argv):
            # Help/version must work without an upstream command;
            # argparse prints and exits 0 for both.
            _build_parser().parse_args(argv)
        print(USAGE, file=sys.stderr)
        print(
            "tokenslim-gateway: error: '--' separating the upstream command is required",
            file=sys.stderr,
        )
        raise SystemExit(2)
    split = argv.index("--")
    own_args, upstream_cmd = argv[:split], argv[split + 1 :]
    if not upstream_cmd:
        print(USAGE, file=sys.stderr)
        print(
            "tokenslim-gateway: error: no upstream command given after '--'",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return _build_parser().parse_args(own_args), upstream_cmd


async def _serve(args: argparse.Namespace, upstream_cmd: list[str]) -> int:
    def on_trim(tool_name: str, before: int, after: int) -> None:
        if args.stats:
            print(TrimStats.call_line(tool_name, before, after), file=sys.stderr, flush=True)

    gateway = Gateway(
        tool_max_tokens=args.tool_max_tokens,
        trim_descriptions=args.trim_descriptions,
        on_trim=on_trim,
    )
    params = StdioServerParameters(
        command=upstream_cmd[0],
        args=upstream_cmd[1:],
        # StdioServerParameters.env is merged over the SDK's small safe
        # default set; passing the full environment is what "the
        # upstream inherits the gateway's environment" means.
        env=dict(os.environ),
    )
    try:
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(
                read_stream,
                write_stream,
                message_handler=gateway.on_upstream_message,
                client_info=types.Implementation(
                    name="tokenslim-gateway", version=__version__
                ),
            ) as session:
                init_result = await session.initialize()
                gateway.bind_upstream(session, init_result)
                server = gateway.build_server()
                async with stdio_server() as (server_read, server_write):
                    await server.run(
                        server_read,
                        server_write,
                        gateway.initialization_options(server),
                    )
    except OSError as exc:
        print(
            f"tokenslim-gateway: error: could not start upstream "
            f"{upstream_cmd[0]!r}: {exc}",
            file=sys.stderr,
        )
        return 1
    if args.stats:
        print(gateway.stats.totals_line(), file=sys.stderr, flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    args, upstream_cmd = _parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return asyncio.run(_serve(args, upstream_cmd))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
