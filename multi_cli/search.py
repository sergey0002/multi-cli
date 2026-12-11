"""search.py — пакетный поиск N паттернов одним проходом rg + BM25 реранк.

По умолчанию строит дерево папки→файлы со счётчиками совпадений (карта результата),
полные совпадения пишет в файл. `--flat` возвращает плоский список inline.

Entry point: python3 -m multi_cli.search
"""
import base64
import binascii
import fnmatch
import json
from datetime import date, datetime, timezone
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import cli as cli_mod
from . import config
from . import errlog
from . import hints
from . import rerank
from . import store

USAGE = """\
Usage: multi-search [--root DIR] --pattern STR [--pattern STR ...]
  [POSITIONAL_STR ...]   # positional = patterns (grep-compatible)
  [--include GLOB ...] [--exclude GLOB ...] [--max-per-file N] [--max-total N]
  [--results]  search spill files of past runs (stdout/stderr/view/errors)
  [--context N] [--after-context N] [--before-context N] [--truncate N]
  [--filter "|word|word"] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  [--rank {bm25|none}] [--tokenizer {word|code}] [--top-score] [--flat] [--strict-limits]
  [--output FILE] [--count] [--files-with-matches] [--only-matching]
Grep compatibility: -e PATTERN, -i, -w, -F, -x, -n(no-op), -c, -l, -o, -v,
  -r (root = cwd/directory), -A N, -B N, -C N, --exclude G, -H(no-op);
  long: --regexp, --ignore-case, --word-regexp, --fixed-strings,
  --whole-line, --count, --files-with-matches, --only-matching,
  --invert-match, --recursive. Partial compatibility: Rust regex in rg,
  grep -E in fallback; smart-case and limits, -h shows help.
  Not GNU grep: details and known limits in doc/state/13-reference-cases.md.
Exit: 0 matches present, 1 no matches, 2 argument error or no rg/grep.
"""

DEFAULT_MAX_PER_FILE = 5
DEFAULT_MAX_TOTAL = 100
DEFAULT_TRUNCATE = 300

# --- grep-совместимость ---
# короткие флаги со значением → длинный флаг спеки
_SHORT_VALUE = {"e": "--pattern", "A": "--after-context",
                "B": "--before-context", "C": "--context"}
# короткие булевые флаги; None = no-op (принимаем, ничего не меняем)
_SHORT_FLAG = {
    "i": "--ignore-case", "w": "--word-regexp", "F": "--fixed-strings",
    "x": "--whole-line", "o": "--only-matching", "c": "--count",
    "l": "--files-with-matches", "v": "--invert-match",
    "r": "--recursive", "R": "--recursive",
    "n": None, "H": None,
}
_LONG_MAP = {"--regexp": "--pattern"}


def _grep_compat(argv: list[str], spec: dict) -> list[str]:
    """Перевод grep-argv в спеку multi-search.

    Поддерживает: кластеры (-iw), приклеенные значения (-A2, -efoo),
    --flag=value, -e/-A/-B/-C со значением, no-op (-n/-H), -- и -h/--help.
    Неизвестный короткий флаг → ValueError (тот же формат, что у parse_argv).
    """
    value_longs = {
        f for f, c in spec.items()
        if c.get("type") in ("str", "int") and not c.get("flag")
    }
    out: list[str] = []
    i, n = 0, len(argv)
    while i < n:
        a = argv[i]
        if a in ("-h", "--help"):
            out.append(a)
            i += 1
            continue
        if a == "--":
            out.extend(argv[i:])
            return out
        if a.startswith("--"):
            if "=" in a:
                name, val = a.split("=", 1)
                name = _LONG_MAP.get(name, name)
                if name in spec:
                    if spec[name].get("type") == "flag":
                        raise ValueError(f"flag {name} does not accept a value")
                    out += [name, val]
                    i += 1
                    continue
            name = _LONG_MAP.get(a, a)
            out.append(name)
            # значение флага может начинаться с "-" → не сканируем его
            if name in value_longs and i + 1 < n:
                out.append(argv[i + 1])
                i += 1
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                ch = a[j]
                if ch in _SHORT_VALUE:
                    rest = a[j + 1:]
                    if rest:
                        out += [_SHORT_VALUE[ch], rest]
                    else:
                        if i + 1 >= n:
                            raise ValueError(f"missing value for -{ch}")
                        out += [_SHORT_VALUE[ch], argv[i + 1]]
                        i += 1
                    j = len(a)
                elif ch in _SHORT_FLAG:
                    lf = _SHORT_FLAG[ch]
                    if lf:
                        out.append(lf)
                    j += 1
                else:
                    raise ValueError(f"unknown flag: -{ch}")
            i += 1
            continue
        out.append(a)
        i += 1
    return out


EXCLUDE_GLOBS = [
    "!.tools/codeception/**",
    "!**/vendor/**",
    "!**/node_modules/**",
    "!**/bower_components/**",
    "!**/dist/**",
    "!**/build/**",
    "!**/.git/**",
    "!**/.venv/**",
    "!**/.venv-rivals/**",
    "!**/.rivals-src/**",
    # локальные клоны конкурентов для research (SOURCES.md), не код проекта
    "!**/references/rivals/**",
]
# spill-каталог инструмента не ищем сам у себя (кроме --results)
EXCLUDE_OWN = ["!cli-results/**"]
EXCLUDE_OWN_DIRS = ["cli-results"]
# Directory equivalents of the unconditional rg exclusions above.
FALLBACK_EXCLUDE_DIRS = ["vendor", "node_modules", "bower_components", "dist",
                         "build", ".git", ".venv", ".venv-rivals", ".rivals-src"]
# Path-level exclusions: grep's --exclude-dir works on basenames only, so a
# nested path is filtered after traversal (rg gets the exact glob above).
FALLBACK_EXCLUDE_PATHS = (os.path.join("references", "rivals"),)


def _outside_spill(path: str) -> bool:
    """Keep configured spill out of ordinary search, even under custom names."""
    try:
        return not Path(path).resolve().is_relative_to(store._root().resolve())
    except (OSError, RuntimeError):
        return True  # don't silently discard a result if it cannot be resolved


class SearchBackendError(Exception):
    """Backend rejected the pattern or could not complete the search."""


def _file_mtime_date(path: str) -> date:
    """Return a UTC date or a structured backend error, never a false match."""
    try:
        return datetime.fromtimestamp(os.stat(path).st_mtime, tz=timezone.utc).date()
    except (OSError, ValueError, OverflowError) as exc:
        raise SearchBackendError(f"file metadata unavailable: {path}: {exc}") from exc


def _fallback_hidden_args(root: str, includes: list[str]) -> list[str]:
    """Prune hidden entries for the default search, without excluding root.

    Explicit include globs can enable hidden files in rg, so they retain their
    existing backend-specific behavior. A dot-named root cannot be pruned with
    grep's --exclude-dir: it would also suppress the explicit root itself.
    """
    if includes:
        return []
    args = ["--exclude=.*"]
    # grep applies --exclude-dir to *every* root path component, including
    # explicit hidden ancestors, "." and "..", not just descendants.
    if not any(part.startswith(".") for part in root.split(os.sep)):
        args.append("--exclude-dir=.*")
    return args


def _fallback_visible(path: str, root: str, includes: list[str]) -> bool:
    """Filter hidden descendants for the supported simple include globs.

    rg can enter a hidden directory explicitly matched by an include glob;
    a file-only glob like *.txt does not admit an unrelated hidden directory.
    Complex path, bracket, brace, negated and escaped globs remain backend
    specific. Filtering happens after traversal and is not access control.
    """
    parts = os.path.relpath(path, root).split(os.sep)
    if not includes:
        return not any(part.startswith(".") for part in parts)
    if any(not g or g.startswith("!") or any(c in g for c in "/[]{}\\")
           for g in includes):
        return True
    return all(part in (".", "..") or not part.startswith(".") or
               any(fnmatch.fnmatchcase(part, g) for g in includes)
               for part in parts[:-1])


def _fallback_system_visible(path: str) -> bool:
    """Apply built-in directory exclusions to all lexical path components.

    grep's --exclude-dir may not prune a root explicitly inside such a
    directory, whereas rg's **/name/** globs also match its returned path.
    Keep lexical components (including '..') to mirror rg glob matching.
    """
    parts = path.split(os.sep)[:-1]
    if any(part in FALLBACK_EXCLUDE_DIRS for part in parts):
        return False
    joined = os.sep + os.sep.join(parts) + os.sep
    return not any(os.sep + p + os.sep in joined for p in FALLBACK_EXCLUDE_PATHS)


def _fallback_user_dir_visible(path: str, root: str, excludes: tuple) -> bool:
    """Handle simple basename wildcard exclusions below the explicit root.

    rg excludes matching descendant directories even with !*.ext; grep's
    --exclude only filters files. Checking descendants after traversal avoids
    excluding a matching root that rg deliberately searches explicitly.
    Braces, escapes and character classes remain backend-specific.
    """
    parts = os.path.relpath(path, root).split(os.sep)[:-1]
    globs = [g for g in excludes if ("*" in g or "?" in g)
             and not any(ch in g for ch in "/[]{}\\")]
    if any(fnmatch.fnmatchcase(part, pattern)
           for part in parts for pattern in globs):
        return False
    # pre-existing rg options also add !glob/** when glob has no '*'; that
    # anchored rule can exclude an explicit relative root such as dir.tmp.
    lexical = path.split(os.sep)
    while lexical and lexical[0] == ".":
        lexical.pop(0)
    anchored = [g for g in globs if "*" not in g]
    return (os.path.isabs(path) or len(lexical) < 2 or
            not any(fnmatch.fnmatchcase(lexical[0], g) for g in anchored))


def _rg_text_field(value: dict, *, path: bool = False) -> str:
    """Decode rg JSON bytes; fail rather than misidentify non-UTF-8 paths."""
    if "text" in value:
        return value["text"]
    try:
        raw = base64.b64decode(value.get("bytes", ""), validate=True)
        return raw.decode("utf-8", errors="strict" if path else "replace")
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise SearchBackendError("non-UTF-8 or malformed backend path/data") from exc


def _valid_rg_text_field(value: object) -> bool:
    """Check rg's text/bytes JSON envelope before decoding it."""
    if not isinstance(value, dict) or (("text" in value) == ("bytes" in value)):
        return False
    content = value.get("text", value.get("bytes"))
    return isinstance(content, str) and not any(0xD800 <= ord(c) <= 0xDFFF for c in content)


def _valid_backend_path(path: str) -> str:
    if any(0xD800 <= ord(c) <= 0xDFFF for c in path):
        raise SearchBackendError("non-UTF-8 filename is not supported")
    return path


def _display_backend_text(text: str) -> str:
    return text.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")


def _find_rg() -> bool:
    return shutil.which("rg") is not None


def _rg_run(root: str, patterns: list[str], includes: list[str],
            max_per_file: int | None, context: int, *, after: int = 0,
            before: int = 0, excludes: tuple = (),
            icase: bool = False, word: bool = False, fixed: bool = False,
            whole: bool = False, invert: bool = False,
            results: bool = False, submatches: bool = False,
            file_paths: list[str] | None = None,
            strict_events: bool = False) -> list[dict]:
    """Запуск rg --json, парсинг в matches [{file, line, match, ...}].

    -v обрабатывается самим rg до применения лимита совпадений.
    Контекст (-A/-B/-C): события context прикрепляются к match
    как ctx_before/ctx_after.
    """
    args = ["rg", "-n", "--json", "--no-heading", "-S"]
    if max_per_file is not None:
        args += ["--max-count", str(max_per_file * 3)]
    if icase:
        args.append("-i")
    if word:
        args.append("-w")
    if fixed:
        args.append("-F")
    if whole:
        args.append("-x")
    if invert:
        args.append("-v")
    for g in includes:
        args += ["-g", g]
    for g in excludes:
        args += ["-g", f"!{g}"]
        if "*" not in g and "/" not in g:
            args += ["-g", f"!{g}/**"]
    pats = list(patterns)
    for p_ in pats:
        args += ["-e", p_]
    if context > 0:
        args += ["-C", str(context)]
    if after > 0:
        args += ["-A", str(after)]
    if before > 0:
        args += ["-B", str(before)]
    args += ["--no-ignore-vcs"]
    for g in EXCLUDE_GLOBS:
        args += ["-g", g]
    if not results:
        for g in EXCLUDE_OWN:
            args += ["-g", g]
    args += ["--", *(file_paths if file_paths is not None else [root])]

    try:
        p_ = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                            errors="strict" if strict_events else "replace")
    except UnicodeDecodeError as exc:
        raise SearchBackendError("invalid UTF-8 in rg process output") from exc
    if p_.returncode not in (0, 1):
        raise SearchBackendError(p_.stderr.strip() or f"rg exited {p_.returncode}")
    matches: list[dict] = []
    ctx_map: dict[str, dict[int, str]] = {}
    seen_summary = False
    for line in p_.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as exc:
            if strict_events:
                raise SearchBackendError("malformed rg JSON event") from exc
            continue
        if strict_events and (not isinstance(ev, dict) or not isinstance(ev.get("type"), str)):
            raise SearchBackendError("malformed rg JSON event")
        etype = ev.get("type")
        if strict_events and seen_summary:
            raise SearchBackendError("rg summary must be the last event")
        if strict_events and etype == "summary":
            data = ev.get("data")
            stats = data.get("stats") if isinstance(data, dict) else None
            count = stats.get("matched_lines") if isinstance(stats, dict) else None
            if (isinstance(count, bool) or not isinstance(count, int)
                    or count < 0 or count != len(matches)):
                raise SearchBackendError("malformed or inconsistent rg summary")
            seen_summary = True
        if etype not in ("match", "context"):
            continue
        data = ev.get("data", {})
        if strict_events:
            if (not isinstance(data, dict) or not _valid_rg_text_field(data.get("path"))
                    or not _valid_rg_text_field(data.get("lines"))
                    or isinstance(data.get("line_number"), bool)
                    or not isinstance(data.get("line_number"), int)
                    or data["line_number"] < 1):
                raise SearchBackendError("malformed rg JSON event")
            if etype == "match" and submatches:
                parts = data.get("submatches")
                if not isinstance(parts, list) or any(
                    not isinstance(item, dict) or not _valid_rg_text_field(item.get("match"))
                    for item in parts
                ):
                    raise SearchBackendError("malformed rg JSON submatches")
        path = _rg_text_field(data.get("path", {}), path=True)
        if strict_events and (not path or "\0" in path):
            raise SearchBackendError("malformed rg JSON path")
        ln = data.get("line_number", 0)
        txt = _rg_text_field(data.get("lines", {})).rstrip("\n")
        ctx_map.setdefault(path, {})[ln] = txt
        if etype == "context":
            continue
        match = {"file": path, "line": ln, "match": txt}
        if submatches:
            parts = []
            for item in data.get("submatches", []):
                part = _rg_text_field(item.get("match", {}))
                if part:
                    parts.append(part)
            match["_submatches"] = parts
        matches.append(match)

    if strict_events and not seen_summary:
        raise SearchBackendError("missing rg summary")
    _attach_context(matches, ctx_map, context, after, before)
    return matches if results else [m for m in matches if _outside_spill(m["file"])]


def _attach_context(matches: list[dict], ctx_map: dict, context: int,
                    after: int, before: int) -> None:
    eff_a = max(after, context)
    eff_b = max(before, context)
    if (eff_a or eff_b) and ctx_map:
        for m in matches:
            fm = ctx_map.get(m["file"], {})
            if eff_b:
                b = [{"line": k, "text": fm[k]}
                     for k in range(m["line"] - eff_b, m["line"])
                     if k in fm]
                if b:
                    m["ctx_before"] = b
            if eff_a:
                a = [{"line": k, "text": fm[k]}
                     for k in range(m["line"] + 1, m["line"] + 1 + eff_a)
                     if k in fm]
                if a:
                    m["ctx_after"] = a


def _grep_run(root: str, patterns: list[str], includes: list[str], *,
              icase: bool = False, word: bool = False, fixed: bool = False,
              whole: bool = False, invert: bool = False,
              excludes: tuple = (), results: bool = False,
              only_matching: bool = False, context: int = 0,
              after: int = 0, before: int = 0,
              file_paths: list[str] | None = None,
              strict_output: bool = False) -> list[dict]:
    """grep -rn fallback. Возвращает [{file, line, match}].

    Паттерны — ERE (или -F fixed-строки), несколько -e OR-ятся.
    -v/-i/-w/-x/-F и контекст передаются в grep напрямую.
    """
    args = ["grep", "-rn", "-I", "-H", "-Z"]
    args.append("-F" if fixed else "-E")
    # Caseless patterns (digits/punctuation) do not disable smart-case for
    # another lowercase pattern. This lexical approximation still cannot
    # reproduce rg's regex-AST handling for every escape or Unicode class.
    no_upper = bool(patterns) and all(p.lower() == p for p in patterns)
    if icase or no_upper:
        args.append("-i")
    if word:
        args.append("-w")
    if whole:
        args.append("-x")
    if invert:
        args.append("-v")
    if only_matching:
        args.append("-o")
    if not only_matching:
        if max(context, after):
            args += ["-A", str(max(context, after))]
        if max(context, before):
            args += ["-B", str(max(context, before))]
        args.append("--no-group-separator")
    # GNU grep resolves include/exclude by the last matching rule, as rg's
    # glob flags do. Explicit exclusions must take precedence over includes.
    for g in includes:
        args.append(f"--include={g}")
    for g in excludes:
        if "*" not in g and "?" not in g and "/" not in g:
            args.append(f"--exclude-dir={g}")   # каталоги вида `sub`
        args.append(f"--exclude={g}")
    if file_paths is None:
        args.extend(_fallback_hidden_args(root, includes))
    for d in FALLBACK_EXCLUDE_DIRS:
        args.append(f"--exclude-dir={d}")
    if not results:
        for d in EXCLUDE_OWN_DIRS:
            args.append(f"--exclude-dir={d}")
    for p_ in patterns:
        args += ["-e", p_]
    args += ["--", *(file_paths if file_paths is not None else [root])]

    p = subprocess.run(args, capture_output=True, text=True,
                       errors="surrogateescape")
    if p.returncode not in (0, 1):
        raise SearchBackendError(_display_backend_text(p.stderr).strip() or f"grep exited {p.returncode}")
    matches: list[dict] = []
    ctx_map: dict[str, dict[int, str]] = {}
    # GNU grep -Z emits filename NUL line-number separator text newline.
    # Split on NUL first: a filename may itself contain newlines or colons.
    fields = p.stdout.split("\0")
    path = fields[0]
    for field in fields[1:]:
        payload, terminator, next_path = field.partition("\n")
        parsed = re.match(r"^([0-9]+)([:-])(.*)$", payload)
        if strict_output and (not path or not terminator or not parsed or int(parsed[1]) < 1):
            raise SearchBackendError("malformed grep output")
        if (parsed and (file_paths is not None or _fallback_visible(path, root, includes))
                and _fallback_system_visible(path)
                and _fallback_user_dir_visible(path, root, excludes)):
            ln, separator, txt = int(parsed[1]), parsed[2], _display_backend_text(parsed[3])
            _valid_backend_path(path)
            ctx_map.setdefault(path, {})[ln] = txt
            if separator == ":":
                matches.append({"file": path, "line": ln, "match": txt})
        # Some GNU grep versions emit one extra, unnumbered empty line per
        # match for -w -x -o. It is not part of the next NUL-terminated path.
        # Anchor on the caller's root so newlines in filenames remain intact.
        if only_matching and word and whole and next_path.startswith("\n" + root):
            next_path = next_path[1:]
        path = next_path
    # GNU grep can emit one final unnumbered blank line with -w -x -o.
    # Apart from that documented quirk, a remaining pathname is a truncated
    # record; reject it rather than return a partial set of matches.
    if strict_output and path and not (only_matching and word and whole and path == "\n"):
        raise SearchBackendError("malformed grep output")
    _attach_context(matches, ctx_map, context, after, before)
    return matches if results else [m for m in matches if _outside_spill(m["file"])]


def _count_files(root: str, includes: list[str], excludes: tuple,
                 results: bool, use_rg: bool,
                 file_paths: list[str] | None = None) -> list[str]:
    """Enumerate searched files for grep-style zero counts, using backend globs."""
    if use_rg:
        args = ["rg", "--files", "--null", "--no-ignore-vcs"]
        for glob in includes:
            args += ["-g", glob]
        for glob in excludes:
            args += ["-g", f"!{glob}"]
            if "*" not in glob and "/" not in glob:
                args += ["-g", f"!{glob}/**"]
        for glob in EXCLUDE_GLOBS + ([] if results else EXCLUDE_OWN):
            args += ["-g", glob]
        args += ["--", *(file_paths if file_paths is not None else [root])]
    else:
        # -c with a universal expression emits an entry even for empty files.
        args = ["grep", "-r", "-I", "-H", "-Z", "-c", "-e", ".*"]
        for glob in includes:
            args.append(f"--include={glob}")
        for glob in excludes:
            if "*" not in glob and "?" not in glob and "/" not in glob:
                args.append(f"--exclude-dir={glob}")
            args.append(f"--exclude={glob}")
        if file_paths is None:
            args.extend(_fallback_hidden_args(root, includes))
        for directory in FALLBACK_EXCLUDE_DIRS + ([] if results else EXCLUDE_OWN_DIRS):
            args.append(f"--exclude-dir={directory}")
        args += ["--", *(file_paths if file_paths is not None else [root])]
    proc = subprocess.run(args, capture_output=True, text=True, errors="surrogateescape")
    if proc.returncode not in (0, 1):
        raise SearchBackendError(_display_backend_text(proc.stderr).strip() or f"file enumeration exited {proc.returncode}")
    if use_rg:
        # rg --files --null must terminate every nonempty pathname. Silently
        # accepting a truncated tail would publish an incomplete zero-count
        # listing even when all matching files were present in the prefix.
        fields = proc.stdout.split("\0")
        if proc.stdout and (fields[-1] or any(not path for path in fields[:-1])):
            raise SearchBackendError("malformed file enumeration from rg")
        paths = fields[:-1]
    else:
        # grep -Z -c emits path NUL ASCII-count LF. Pathnames can themselves
        # contain newlines, so parse from the current position, not by line.
        paths = []
        pos = 0
        record = re.compile(r"([^\0]+)\0[0-9]+\n")
        while pos < len(proc.stdout):
            match = record.match(proc.stdout, pos)
            if match is None:
                raise SearchBackendError("malformed file enumeration from grep")
            paths.append(match.group(1))
            pos = match.end()
    if not use_rg:
        paths = [path for path in paths if (file_paths is not None or _fallback_visible(path, root, includes))
                 and _fallback_system_visible(path)
                 and _fallback_user_dir_visible(path, root, excludes)]
    paths = [_valid_backend_path(path) for path in paths]
    return paths if results else [path for path in paths if _outside_spill(path)]


def _summary_budget(rows: list[dict], max_output: int, strict: bool,
                    output: str, kind: str) -> tuple[list[dict], bool, dict | None]:
    """Apply the JSONL budget; strict summary modes spill the full rows."""
    prefix, truncated = cli_mod._jsonl_prefix(rows, max_output)
    if strict and truncated:
        full = _write_matches_to_file(rows, _default_output(output, kind))
        return [], True, full
    return rows[:len(prefix)], truncated, None


def _apply_limits(ranked: list[dict], max_per_file: int, max_total: int,
                  truncate: int, *, filter_words: list[str] | None = None,
                  stats: dict | None = None) -> tuple[list[dict], int]:
    """Лимиты: max_per_file на файл, max_total всего. Возвращает (shown, skipped)."""
    shown: list[dict] = []
    per_file: dict[str, int] = {}
    if stats is None:
        stats = {}
    skipped = 0
    for m in ranked:
        f = m["file"]
        if per_file.get(f, 0) >= max_per_file:
            skipped += 1
            continue
        if len(shown) >= max_total:
            skipped += 1
            continue
        m = dict(m)
        if len(m["match"]) > truncate:
            # A strict filter applies to the displayed source text, not to a
            # synthetic cut marker. If truncation removes all matching words,
            # omit this inline row and keep the complete match in the spill.
            visible = m["match"][:max(0, truncate - len(cli_mod.CUT_MARKER))]
            if filter_words and not any(word in visible for word in filter_words):
                skipped += 1
                stats["filter_truncated"] = stats.get("filter_truncated", 0) + 1
                continue
            m["match"] = cli_mod.truncate(m["match"], truncate)
        for key in ("ctx_before", "ctx_after"):
            if m.get(key):
                m[key] = [
                    {**c, "text": (cli_mod.truncate(c["text"], truncate)
                                   if len(c["text"]) > truncate
                                   else c["text"])}
                    for c in m[key]
                ]
        shown.append(m)
        per_file[f] = per_file.get(f, 0) + 1
    return shown, skipped


def _build_tree(matches: list[dict], root: str,
                max_files_per_dir: int) -> tuple[dict, list[dict]]:
    """Дерево папки→файлы со счётчиками.

    Каждый узел содержит count совпадений; папки — сумму по файлам.
    Если файлов в папке > max_files_per_dir, в дереве остаются первые N
    (по лучшему score, затем count и имени; без score — по count и имени),
    остальные возвращаются как overflow для файла.

    Возвращает (tree, overflow_matches):
      tree = {"total": N, "dirs": {
          "lib/Order": {"count": 5, "files_total": 2, "files": {
              "lib/Order/A.py": {"count": 3, "best_score": 3.8}}},
          ...}}
    """
    root_norm = os.path.normpath(root)

    # агрегируем: dir -> file -> {count,best_score}
    agg: dict[str, dict[str, dict]] = {}
    for m in matches:
        fpath = m["file"]
        rel = os.path.relpath(os.path.normpath(fpath), root_norm)
        d = os.path.dirname(rel) or "."
        fentry = agg.setdefault(d, {}).setdefault(
            fpath, {"count": 0, "best_score": None}
        )
        fentry["count"] += 1
        score = m.get("score")
        if score is not None:
            prev = fentry["best_score"]
            fentry["best_score"] = score if prev is None else max(prev, score)

    dirs_out: dict[str, dict] = {}
    overflow_files: set[str] = set()
    total = 0
    for d in sorted(agg):
        files = agg[d]
        files_total = len(files)
        total += sum(f["count"] for f in files.values())
        # BM25 scores individual matches, so the best match is the file's
        # relevance. Without scores (including --rank none / filters), retain
        # counts-first ordering. Explicit ties are stable across backends.
        def file_rank(path: str) -> tuple[bool, float, int, str]:
            score = files[path]["best_score"]
            return (score is None, -(score if score is not None else 0.0),
                    -files[path]["count"], path)
        fnames = sorted(files, key=file_rank)
        shown_names = fnames[:max_files_per_dir]
        hidden = fnames[max_files_per_dir:]
        overflow_files.update(hidden)
        files_out = {}
        for f in shown_names:
            info = {"count": files[f]["count"]}
            if files[f]["best_score"] is not None:
                info["best_score"] = files[f]["best_score"]
            files_out[f] = info
        dir_count = sum(files[f]["count"] for f in fnames)
        entry = {
            "count": dir_count,
            "files_total": files_total,
            "files": files_out,
        }
        if hidden:
            entry["files_overflow"] = len(hidden)
        dirs_out[d] = entry

    overflow_matches = [m for m in matches if m["file"] in overflow_files]
    return {"total": total, "dirs": dirs_out}, overflow_matches


def _write_matches_to_file(shown: list[dict], path: str) -> dict:
    """Записать детальные совпадения (JSON-Lines) в файл.

    Возвращает {path, bytes, lines, sha256}.
    """
    lines = [json.dumps(m, ensure_ascii=False) for m in shown]
    content = "\n".join(lines)
    if content:
        content += "\n"
    p = os.path.abspath(path)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    raw = content.encode("utf-8")
    # Publish a complete file in one replacement; never follow the final
    # component if it is a symlink and don't destroy an older result on error.
    store._atomic_write(Path(p), raw)
    import hashlib
    return {
        "path": p,
        "bytes": len(raw),
        "lines": len(lines),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _baseline_bytes(matches: list[dict]) -> int:
    """Размер «голого» вывода grep для всех совпадений (file:line:text)."""
    total = 0
    for m in matches:
        total += len(f"{m.get('file', '')}:{m.get('line', '')}:{m.get('match', '')}") + 1
        for key in ("ctx_before", "ctx_after"):
            for line in m.get(key) or []:
                text = line.get("text") if isinstance(line, dict) else line
                total += len(str(text)) + 1
    return total


def _meta_clean(meta: dict) -> dict:
    """§4.19.2: нулевой skipped не публикуется; режимные счётчики — всегда."""
    return {k: v for k, v in meta.items()
            if not (k == "skipped" and v == 0)}


def _publish_note(stats: dict | None, mode: str, matches: list[dict],
                  meta: dict | None = None) -> None:
    """Заполнить stats публикации: baseline — реконструированный вывод grep."""
    if stats is None:
        return
    stats["mode"] = mode
    stats["bytes_baseline"] = _baseline_bytes(matches)
    stats["matches_total"] = len(matches)
    stats["baseline_kind"] = "reconstructed_grep"
    if meta is not None:
        stats["matches_shown"] = int(meta.get("shown", 0) or 0)
        stats["files"] = int(meta.get("files", 0) or 0)
        stats["truncated"] = bool(meta.get("truncated"))
        for key in ("matches_file", "overflow_file"):
            entry = meta.get(key)
            if isinstance(entry, dict):
                stats[f"{key}_bytes"] = int(entry.get("bytes", 0) or 0)


def _main(argv: list[str], stats: dict | None = None) -> int:
    spec = {
        "--root": {"type": "str", "default": ""},
        "--pattern": {"type": "str", "multi": True},
        "--include": {"type": "str", "multi": True},
        "--max-per-file": {"type": "int", "default": DEFAULT_MAX_PER_FILE},
        "--max-total": {"type": "int", "default": DEFAULT_MAX_TOTAL},
        "--context": {"type": "int", "default": 0},
        "--truncate": {"type": "int", "default": DEFAULT_TRUNCATE},
        "--rank": {"type": "str", "default": "bm25"},
        "--tokenizer": {"type": "str", "default": "word"},
        "--top-score": {"type": "flag"},
        "--flat": {"type": "flag"},
        "--strict-limits": {"type": "flag"},
        "--output": {"type": "str", "default": ""},
        "--json": {"type": "flag"},
        "--results": {"type": "flag"},
        "--filter": {"type": "str", "default": ""},
        "--since": {"type": "str", "default": ""},
        "--until": {"type": "str", "default": ""},
        # grep-совместимость
        "--ignore-case": {"type": "flag"},
        "--word-regexp": {"type": "flag"},
        "--fixed-strings": {"type": "flag"},
        "--whole-line": {"type": "flag"},
        "--only-matching": {"type": "flag"},
        "--count": {"type": "flag"},
        "--files-with-matches": {"type": "flag"},
        "--invert-match": {"type": "flag"},
        "--after-context": {"type": "int", "default": 0},
        "--before-context": {"type": "int", "default": 0},
        "--exclude": {"type": "str", "multi": True},
        "--recursive": {"type": "flag"},
    }

    try:
        argv = _grep_compat(argv, spec)
        values, positional = cli_mod.parse_argv(argv, spec)
    except ValueError as e:
        msg = str(e)
        hint = _flag_error_hint(msg)
        return cli_mod.fail(msg, hint=hint, tool="search")

    if positional == ["__help__"]:
        sys.stdout.write(USAGE)
        return 0

    for flag in ("--max-per-file", "--max-total", "--context", "--after-context",
                 "--before-context", "--truncate"):
        if values[flag] < 0:
            return cli_mod.fail(f"{flag} must be nonnegative", tool="search")

    dates = {}
    for flag in ("--since", "--until"):
        value = values[flag]
        if value:
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError("expected YYYY-MM-DD")
                dates[flag] = date.fromisoformat(value)
            except ValueError:
                return cli_mod.fail(f"{flag} must be a valid YYYY-MM-DD date", tool="search")
    if len(dates) == 2 and dates["--since"] > dates["--until"]:
        return cli_mod.fail("--since must not be after --until", tool="search")

    root = values["--root"]
    patterns = list(values["--pattern"])
    includes = list(values["--include"])
    explicit_files: list[str] | None = None

    # позиционные аргументы (grep-семантика): паттерны и/или пути поиска
    pos = [x for x in positional if x != "__help__"]
    if pos:
        paths: list[str] = []
        # With -r and an explicit -e/--pattern, positional operands are
        # paths even when they do not exist. Otherwise a typo can silently
        # become another pattern and broaden the search to the whole cwd.
        if (patterns and not root and
                (values["--recursive"] or all(os.path.exists(x) for x in pos))):
            paths = pos
        elif values["--recursive"] and len(pos) >= 2:
            patterns.append(pos[0])
            paths = pos[1:]
        elif (not root and len(pos) >= 2
                and all(os.path.exists(x) for x in pos[1:])):
            patterns.append(pos[0])
            paths = pos[1:]
        else:
            patterns.extend(pos)
        if paths:
            if root:
                return cli_mod.fail(
                    "--root conflicts with path arguments",
                    hint="options: --root DIR, positional paths",
                    tool="search",
                )
            if len(paths) > 1:
                dirs = {os.path.dirname(os.path.abspath(x))
                        for x in paths}
                if not (all(os.path.isfile(x) for x in paths)
                        and len(dirs) == 1):
                    return cli_mod.fail(
                        "multiple search paths not supported",
                        hint="option: --root DIR (one root) or --include for files",
                        tool="search",
                    )
                root = dirs.pop()
                explicit_files = list(dict.fromkeys(os.path.abspath(x) for x in paths))
            else:
                p0 = paths[0]
                if os.path.isdir(p0):
                    root = p0
                else:
                    root = os.path.dirname(os.path.abspath(p0)) or "."
                    explicit_files = [os.path.abspath(p0)]
            if explicit_files is not None:
                if includes or values["--exclude"] or values["--results"]:
                    return cli_mod.fail(
                        "positional files cannot be combined with --include, --exclude or --results",
                        hint="options: --root with glob filters; exact files alone",
                        tool="search")
                # Explicit backend files ignore rg globs. Enforce the same
                # system and spill exclusions before passing paths directly.
                if any(not _fallback_system_visible(p) or not _outside_spill(p)
                       for p in explicit_files):
                    return cli_mod.fail("positional file is excluded from ordinary search", tool="search")
    # grep -r без каталога → текущий каталог
    if values["--recursive"] and not root:
        root = os.getcwd()

    # C6.2: --results — искать по spill-файлам прошлых прогонов
    if values["--results"]:
        if not root:
            from . import store as _st
            root = str(_st._root())
        if not includes:
            includes = ["*.stdout", "*.stderr", "*.view", "*.errors", "*.groups"]

    cfg = config.load_config()
    # Reject malformed safety budgets before invoking the backend or writing
    # result files. bool is an int subclass but is not a meaningful limit.
    for key in ("max_output", "max_files_per_dir"):
        value = cfg.get(key, config.DEFAULT_CONFIG[key])
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return cli_mod.fail(f"{key} must be a nonnegative integer", tool="search")
    max_output = cfg.get("max_output", 500000)

    if not root:
        return cli_mod.fail(
            "missing --root",
            hint=hints.error_hint("search", "missing_root"),
            tool="search",
        )
    if not patterns:
        return cli_mod.fail(
            "missing --pattern",
            hint=hints.error_hint("search", "missing_pattern"),
            tool="search",
        )
    if not os.path.isdir(root):
        return cli_mod.fail(
            f"root not found: {root}",
            hint=hints.error_hint("search", "root_not_found", root=root),
            tool="search",
        )
    if root == "." and not includes:
        return cli_mod.fail(
            "refusing repo root without --include",
            hint=hints.error_hint("search", "repo_root_no_include"),
            tool="search",
        )
    if values["--rank"] not in ("bm25", "none"):
        return cli_mod.fail(
            f"bad --rank: {values['--rank']}",
            hint=hints.error_hint("search", "bad_rank", value=values["--rank"]),
            tool="search",
        )
    if values["--tokenizer"] not in ("word", "code"):
        return cli_mod.fail(
            f"bad --tokenizer: {values['--tokenizer']}",
            hint=hints.error_hint("search", "bad_tokenizer",
                                  value=values["--tokenizer"]),
            tool="search",
        )

    use_rg = _find_rg()
    after = max(0, values["--after-context"])
    before = max(0, values["--before-context"])
    context = max(0, values["--context"])
    try:
        if use_rg:
            # Fetch all matches before ranking and applying display limits.
            # A backend max-count silently corrupts totals and the spill file.
            matches = _rg_run(root, patterns, includes, None, context,
                              after=after, before=before,
                              excludes=tuple(values["--exclude"]),
                              icase=values["--ignore-case"],
                              word=values["--word-regexp"],
                              fixed=values["--fixed-strings"],
                              whole=values["--whole-line"],
                              invert=values["--invert-match"],
                              results=values["--results"], file_paths=explicit_files,
                              strict_events=True,
                              submatches=(values["--only-matching"]
                                          and not values["--invert-match"]
                                          and not values["--count"]
                                          and not values["--files-with-matches"]))
        else:
            if shutil.which("grep") is None:
                return cli_mod.fail(
                    "neither rg nor grep available",
                    hint=hints.error_hint("search", "neither_engine"),
                    tool="search",
                )
            sys.stderr.write("note: rg not found, using grep fallback (slower)\n")
            matches = _grep_run(root, patterns, includes,
                                icase=values["--ignore-case"],
                                word=values["--word-regexp"],
                                fixed=values["--fixed-strings"],
                                whole=values["--whole-line"],
                                invert=values["--invert-match"],
                                excludes=tuple(values["--exclude"]),
                                results=values["--results"],
                                context=context, after=after, before=before,
                                file_paths=explicit_files, strict_output=True)

    except SearchBackendError as e:
        return cli_mod.fail(f"search backend: {e}", tool="search")

    if dates:
        # Calendar dates are inclusive and interpreted in UTC. Cache one stat
        # per file; a disappearing/inaccessible match is an error, not a false hit.
        try:
            file_dates = {path: _file_mtime_date(path)
                          for path in {m["file"] for m in matches}}
        except SearchBackendError as e:
            return cli_mod.fail(f"search backend: {e}", tool="search")
        matches = [m for m in matches
                   if ("--since" not in dates or file_dates[m["file"]] >= dates["--since"])
                   and ("--until" not in dates or file_dates[m["file"]] <= dates["--until"])]
    filter_expr = values["--filter"]
    filter_info = None
    if filter_expr:
        words = [word for word in filter_expr.split("|") if word]
        total = len(matches)
        matches = [m for m in matches if not words or any(word in m["match"] for word in words)]
        # Context lines need not satisfy the strict filter; never expose them.
        for match in matches:
            match.pop("ctx_before", None)
            match.pop("ctx_after", None)
        filter_info = {"expr": filter_expr, "matched": len(matches), "total": total}
        if (values["--only-matching"] and not values["--count"]
                and not values["--files-with-matches"]):
            # Source-line filtering precedes -o extraction. Expose both units:
            # selected lines above and candidate/emitted fragments below.
            filter_info.update({"output_matched": 0, "output_total": 0})

    if stats is not None:
        stats.update({"root": root, "patterns": len(patterns),
                      "filter": bool(filter_expr)})

    if values["--count"] and not values["--files-with-matches"]:
        try:
            files = _count_files(root, includes, tuple(values["--exclude"]),
                                 values["--results"], use_rg, file_paths=explicit_files)
            # Match collection and zero-count enumeration are separate
            # passes even without dates. Never silently reintroduce a file
            # that disappeared (or was excluded) between those passes.
            matching_paths = set(file_dates) if dates else {m["file"] for m in matches}
            missing_paths = matching_paths.difference(files)
            if missing_paths:
                path = min(missing_paths)
                raise SearchBackendError(f"matching file absent from count enumeration: {path}")
            if dates:
                count_dates = {path: _file_mtime_date(path) for path in files}
                for path, matched_date in file_dates.items():
                    if count_dates[path] != matched_date:
                        raise SearchBackendError(f"file modification date changed during count: {path}")
                files = [path for path in files if
                         ("--since" not in dates or count_dates[path] >= dates["--since"])
                         and ("--until" not in dates or count_dates[path] <= dates["--until"])]
        except SearchBackendError as e:
            return cli_mod.fail(f"search backend: {e}", tool="search")
        counts = {path: 0 for path in files}
        for match in matches:
            counts[match["file"]] = counts.get(match["file"], 0) + 1
        rows = [{"file": path, "count": count} for path, count in
                sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        total = sum(counts.values())
        files_count = len(rows)
        rows, budget_truncated, results_file = _summary_budget(
            rows, max_output, values["--strict-limits"], values["--output"], "counts")
        meta = {"mode": "count", "patterns": len(patterns), "files": files_count,
                "total": total, "shown": len(rows), "rank": "none",
                "truncated": budget_truncated,
                "hint": "grep -c: match counts per file"}
        if results_file is not None:
            meta["results_file"] = results_file
            meta["hint"] += "; full summary: results_file.path"
        if filter_info is not None:
            meta["filter"] = filter_info
        _publish_note(stats, "count", matches, meta)
        cli_mod.emit_jsonl(rows, _meta_clean(meta), max_output, keep_defaults=False, stats=stats)
        return 0 if total else 1

    if not matches:
        errlog.log("search", "no_matches", "0 hits",
                   root=root, patterns=patterns)
        meta = {
            "patterns": len(patterns),
            "files": 0,
            "shown": 0,
            "total": 0,
            "rank": values["--rank"],
            "hint": hints.hint("search", "hint_empty"),
        }
        if filter_info is not None:
            meta["filter"] = filter_info
        meta = _meta_clean(meta)
        out = json.dumps({"_meta": meta}, ensure_ascii=False)
        sys.stdout.write(out + "\n")
        _publish_note(stats, "empty", [], meta)
        if stats is not None:
            stats["bytes_emitted"] = len(out) + 1
        return 1

    # grep -c: счётчики по файлам; grep -l: только имена файлов
    if values["--files-with-matches"]:
        files = sorted({m["file"] for m in matches})
        rows = [{"file": f} for f in files]
        rows, budget_truncated, results_file = _summary_budget(
            rows, max_output, values["--strict-limits"], values["--output"], "files")
        meta = {
            "mode": "files-with-matches",
            "patterns": len(patterns),
            "files": len(files),
            "total": len(matches),
            "shown": len(rows),
            "truncated": budget_truncated,
            "rank": "none",
            "hint": "grep -l: files with matches only",
        }
        if results_file is not None:
            meta["results_file"] = results_file
            meta["hint"] += "; full list: results_file.path"
        if filter_info is not None:
            meta["filter"] = filter_info
        _publish_note(stats, "files-with-matches", matches, meta)
        cli_mod.emit_jsonl(rows, _meta_clean(meta), max_output, keep_defaults=False, stats=stats)
        return 0  # matches exist even if the output budget hides every row

    if values["--only-matching"]:
        if values["--invert-match"]:
            # grep -v -o selects lines but emits no substrings.
            matches = []
        elif use_rg:
            pieces = []
            for m in matches:
                for part in m.pop("_submatches", []):
                    pieces.append({**m, "match": part})
            matches = pieces
        else:
            contexts = {(m["file"], m["line"]): m for m in matches}
            try:
                matches = _grep_run(root, patterns, includes,
                                    icase=values["--ignore-case"],
                                    word=values["--word-regexp"],
                                    fixed=values["--fixed-strings"],
                                    whole=values["--whole-line"],
                                    excludes=tuple(values["--exclude"]),
                                    results=values["--results"], only_matching=True,
                                    file_paths=explicit_files, strict_output=True)
            except SearchBackendError as e:
                return cli_mod.fail(f"search backend: {e}", tool="search")
            matches = [m for m in matches if (m["file"], m["line"]) in contexts]
            for match in matches:
                original = contexts.get((match["file"], match["line"]), {})
                for key in ("ctx_before", "ctx_after"):
                    if key in original:
                        match[key] = original[key]
        if filter_expr:
            words = [word for word in filter_expr.split("|") if word]
            filter_info["output_total"] = len(matches)
            matches = [m for m in matches if not words or any(word in m["match"] for word in words)]
            filter_info["output_matched"] = len(matches)
        if not matches:
            meta = {"mode": "only-matching", "patterns": len(patterns), "files": 0, "shown": 0,
                    "total": 0, "rank": "none",
                    "hint": "selected lines contain no non-empty substrings"}
            if filter_info is not None:
                meta["filter"] = filter_info
            _publish_note(stats, "only-matching", matches, meta)
            cli_mod.emit_jsonl([], _meta_clean(meta), max_output, keep_defaults=False, stats=stats)
            return 0

    rank_mode = "none" if filter_expr else values["--rank"]
    if rank_mode == "bm25":
        ranked = rerank.bm25_rank(matches, patterns, values["--tokenizer"])
    else:
        ranked = list(matches)

    total_matches = len(ranked)
    filter_words = [word for word in filter_expr.split("|") if word] if filter_expr else []

    if values["--strict-limits"]:
        limit_stats = {}
        # Even when no row is dropped, a shortened match or context is a
        # partial result and must not be presented inline in strict mode.
        if values["--flat"]:
            limited, skipped = _apply_limits(ranked, values["--max-per-file"],
                                             values["--max-total"], values["--truncate"],
                                             filter_words=filter_words, stats=limit_stats)
            budget_prefix, budget_truncated = cli_mod._jsonl_prefix(limited, max_output)
            skipped += len(limited) - len(budget_prefix)
            truncated = limited != ranked or budget_truncated
        else:
            # The tree is an aggregate: its own per-directory file cap can
            # hide files even when the total match limit is not exceeded.
            _, overflow = _build_tree(ranked, root, cfg.get("max_files_per_dir", 10))
            truncated = total_matches > values["--max-total"] or bool(overflow)
            skipped = total_matches if truncated else 0
        if truncated:
            full = _write_matches_to_file(ranked, _default_output(values["--output"], "matches"))
            meta = {"mode": "strict-limits", "patterns": len(patterns), "total": total_matches,
                    "shown": 0, "skipped": skipped, "truncated": True,
                    "rank": rank_mode, "matches_file": full,
                    "hint": "narrow options: --include, --pattern, smaller --root; full matches: matches_file.path"}
            if filter_info is not None:
                meta["filter"] = filter_info
            if limit_stats.get("filter_truncated"):
                meta["filter_truncated"] = limit_stats["filter_truncated"]
            _publish_note(stats, "strict-limits", ranked, meta)
            cli_mod.emit_jsonl([], _meta_clean(meta), max_output, keep_defaults=False, stats=stats)
            return 0

    # flat-режим: плоский список inline (старое поведение)
    if values["--flat"]:
        limit_stats = {}
        shown, skipped = _apply_limits(
            ranked, values["--max-per-file"], values["--max-total"],
            values["--truncate"], filter_words=filter_words, stats=limit_stats,
        )
        budget_prefix, budget_truncated = cli_mod._jsonl_prefix(shown, max_output)
        skipped += len(shown) - len(budget_prefix)
        shown = shown[:len(budget_prefix)]
        files_count = len({m["file"] for m in shown})
        flat_hint = hints.hint("search", "hint_flat",
                               shown=len(shown), total=total_matches)
        tip = hints.info_hint("view_file")
        meta = {
            "mode": "flat",
            "patterns": len(patterns),
            "files": files_count,
            "shown": len(shown),
            "total": total_matches,
            "skipped": skipped,
            "rank": rank_mode,
            "matches_file": _write_matches_to_file(
                ranked, _default_output(values["--output"], "matches")),
            "hint": f"{flat_hint} {tip}" if tip else flat_hint,
        }
        if filter_info is not None:
            meta["filter"] = filter_info
        if limit_stats.get("filter_truncated"):
            meta["filter_truncated"] = limit_stats["filter_truncated"]
        if budget_truncated or limit_stats.get("filter_truncated"):
            meta["truncated"] = True
        if values["--top-score"] and rank_mode == "bm25":
            stats = rerank.score_stats(shown)
            if stats:
                meta["scores"] = stats
        _publish_note(stats, "flat", ranked, meta)
        cli_mod.emit_jsonl(list(shown), _meta_clean(meta), max_output, keep_defaults=False, stats=stats)
        # Matches exist even when display limits or strict filtering suppress
        # every inline row; the complete results are in matches_file.
        return 0

    # дерево (по умолчанию)
    max_files = cfg.get("max_files_per_dir", 10)
    tree, overflow = _build_tree(ranked, root, max_files)

    # полные совпадения и overflow — в файлы (ranked: с score, если bm25)
    matches_file = _write_matches_to_file(
        ranked, _default_output(values["--output"], "matches"))
    meta = {
        "mode": "tree",
        "patterns": len(patterns),
        "files": sum(len(d["files"]) for d in tree["dirs"].values()),
        "dirs": len(tree["dirs"]),
        "total": tree["total"],
        "rank": rank_mode,
        "tree": tree,
        "matches_file": matches_file,
    }

    if filter_info is not None:
        meta["filter"] = filter_info
    if overflow:
        overflow_file = _write_matches_to_file(
            overflow, _default_output("", "overflow"))
        meta["overflow_file"] = overflow_file
        meta["hint"] = hints.hint(
            "search", "hint_tree_overflow",
            total=tree["total"],
            files=meta["files"],
            dirs=meta["dirs"],
            max_files=max_files,
        )
    else:
        meta["hint"] = hints.hint(
            "search", "hint_tree",
            total=tree["total"], files=meta["files"], dirs=meta["dirs"],
        )
    tip = hints.info_hint("view_file")
    if tip:
        meta["hint"] = f"{meta['hint']} {tip}"

    if values["--top-score"] and rank_mode == "bm25":
        stats = rerank.score_stats(ranked)
        if stats:
            meta["scores"] = stats

    _publish_note(stats, "tree", ranked, meta)
    return cli_mod.emit_jsonl([], _meta_clean(meta), max_output, keep_defaults=False, stats=stats)


def main(argv: list[str]) -> int:
    stats: dict = {}
    try:
        rc = _main(argv, stats)
    except OSError as exc:
        rc = cli_mod.fail(f"search I/O: {exc}", tool="search")
    from .plugins import _metrics
    _metrics.record_search(stats, rc)
    return rc


def _default_output(requested: str, kind: str) -> str:
    """Use a fresh spill path per result; explicit --output remains caller-owned."""
    if requested:
        return requested
    return str(store.day_dir() / f"{kind}-{uuid.uuid4().hex}.jsonl")


def _flag_error_hint(msg: str) -> str:
    """Подсказка для ошибок парсера флагов."""
    import re
    m = re.search(r'unknown flag: (\S+)', msg)
    if m:
        return hints.error_hint("search", "unknown_flag", flag=m.group(1))
    m = re.search(r'missing value for (\S+)', msg)
    if m:
        return hints.error_hint("search", "missing_value", flag=m.group(1))
    m = re.search(r'bad int for (\S+): (\S+)', msg)
    if m:
        return hints.error_hint("search", "bad_int",
                                flag=m.group(1), value=m.group(2))
    return ""


def main_entry():
    """Точка входа для console_scripts."""
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))