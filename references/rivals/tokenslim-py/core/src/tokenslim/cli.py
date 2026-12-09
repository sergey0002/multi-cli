"""CLI: tokenslim stats|compress|trim|audit"""

from __future__ import annotations

import argparse
import json
import sys

from . import (
    audit,
    compress,
    count_tokens,
    dump_compact,
    suggestions,
    truncate_lines,
    truncate_text,
)


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tokenslim", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("stats", help="count tokens in a file")
    p.add_argument("file")

    p = sub.add_parser("compress", help="compress a prompt file (LLMLingua-style)")
    p.add_argument("file")
    p.add_argument("--rate", type=float, default=0.7, help="target fraction kept")

    p = sub.add_parser("trim", help="head+tail truncate a bulky output/log")
    p.add_argument("file")
    p.add_argument("--max-tokens", type=int, default=400)
    p.add_argument("--lines", type=int, default=None, help="truncate by line count instead")

    p = sub.add_parser("audit", help="audit an OpenAI-style messages JSON file")
    p.add_argument("file")

    args = parser.parse_args(argv)

    if args.cmd == "stats":
        print(count_tokens(_read(args.file)))
    elif args.cmd == "compress":
        src = _read(args.file)
        out = compress(src, rate=args.rate)
        before, after = count_tokens(src), count_tokens(out)
        print(out)
        print("--- {} -> {} tokens (-{:.0f}%)".format(before, after, 100 * (before - after) / max(before, 1)), file=sys.stderr)
    elif args.cmd == "trim":
        src = _read(args.file)
        out = truncate_lines(src, args.lines) if args.lines else truncate_text(src, args.max_tokens)
        print(out)
        print("--- {} -> {} tokens".format(count_tokens(src), count_tokens(out)), file=sys.stderr)
    elif args.cmd == "audit":
        messages = json.loads(_read(args.file))
        if not isinstance(messages, list):
            print("error: expected a JSON array of messages", file=sys.stderr)
            return 2
        report = audit(messages)
        print(json.dumps(report, indent=2))
        print("\nSuggestions:", file=sys.stderr)
        for s in suggestions(report):
            print("- " + s, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
