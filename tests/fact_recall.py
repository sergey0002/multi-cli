"""Check critical-line recall for one stdout/stderr pair and optional view.

Usage: python -m tests.fact_recall ORIGIN [VIEW] [--stderr FILE]
       [--sidecar FILE] [--success]
When VIEW ends in .view, the adjacent .errors file is used if it exists unless
--sidecar is supplied. Pass --stderr when the sidecar includes stderr, and
--success when the originating command succeeded. Results are heuristic and
files are not authenticated. Exit 0 = no missing critical lines, 1 = missing,
2 = invalid input or an unreadable explicitly requested file.
"""
import argparse
import sys
from pathlib import Path

from multi_cli.plugins import _critical


def missing_critical(view_text: str, orig_text: str) -> list[str]:
    """Critical-строки оригинала, отсутствующие в view."""
    return _critical.missing_critical(view_text, orig_text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="original stdout file")
    parser.add_argument("view", nargs="?", help="processed view file")
    parser.add_argument("--stderr", help="original stderr file")
    parser.add_argument("--sidecar", help="error sidecar file")
    parser.add_argument("--success", action="store_true", help="origin command succeeded")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    try:
        def read(path: str | Path) -> str:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        origin = read(args.origin)
        view = read(args.view) if args.view else ""
        stderr = read(args.stderr) if args.stderr else ""
        if args.sidecar:
            sidecar = read(args.sidecar)
        elif args.view and Path(args.view).suffix == ".view":
            adjacent = Path(args.view).with_suffix(".errors")
            sidecar = read(adjacent) if adjacent.exists() else ""
        else:
            sidecar = ""
    except OSError as exc:
        print(f"fact-recall input error: {exc}", file=sys.stderr)
        return 2
    missing = _critical.missing_critical_with_sidecar(view, origin, stderr, sidecar, args.success)
    if not missing:
        print("ok: all critical lines present")
        return 0
    for line in missing:
        print(f"LOST: {line}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
