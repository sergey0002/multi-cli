"""search.py — пакетный поиск N паттернов одним проходом rg + BM25 реранк.

По умолчанию строит дерево папки→файлы со счётчиками совпадений (карта результата),
полные совпадения пишет в файл. `--flat` возвращает плоский список inline.

Entry point: python3 -m multi_cli.search
"""
import json
import os
import shutil
import subprocess
import sys

from . import cli as cli_mod
from . import config
from . import errlog
from . import hints
from . import rerank
from . import store

USAGE = """\
Usage: multi-search --root DIR --pattern STR [--pattern STR ...]
  [--include GLOB ...] [--max-per-file N] [--max-total N]
  [--context N] [--truncate N] [--rank {bm25|none}]
  [--tokenizer {word|code}] [--top-score] [--flat] [--output FILE]
Exit: 0 есть совпадения, 1 нет совпадений, 2 ошибка аргументов или нет rg/grep.
"""

DEFAULT_MAX_PER_FILE = 5
DEFAULT_MAX_TOTAL = 100
DEFAULT_TRUNCATE = 300

EXCLUDE_GLOBS = [
    "!.tools/codeception/**",
    "!vendor/**",
    "!node_modules/**",
    "!bower_components/**",
    "!dist/**",
    "!build/**",
    "!.git/**",
]


def _find_rg() -> bool:
    return shutil.which("rg") is not None


def _rg_run(root: str, patterns: list[str], includes: list[str],
            max_per_file: int, context: int) -> list[dict]:
    """Запуск rg --json, парсинг в matches [{file, line, match}]."""
    args = [
        "rg", "-n", "--json", "--no-heading", "-S",
        "--max-count", str(max_per_file * 3),
    ]
    for g in includes:
        args += ["-g", g]
    for p in patterns:
        args += ["-e", p]
    if context > 0:
        args += ["-C", str(context)]
    args += ["--no-ignore-vcs"]
    for g in EXCLUDE_GLOBS:
        args += ["-g", g]
    args.append(root)

    p = subprocess.run(args, capture_output=True, text=True,
                       errors="replace")
    matches: list[dict] = []
    for line in p.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") != "match":
            continue
        data = ev.get("data", {})
        path = data.get("path", {}).get("text", "")
        ln = data.get("line_number", 0)
        txt = data.get("lines", {}).get("text", "").rstrip("\n")
        matches.append({"file": path, "line": ln, "match": txt})
    return matches


def _grep_run(root: str, patterns: list[str], includes: list[str]) -> list[dict]:
    """grep -rn fallback. Возвращает [{file, line, match}].

    Паттерны трактуются как ERE-regex (как в rg): `foo|bar` = альтернация.
    Несколько --pattern OR-ятся через группировку.
    """
    alt = "|".join(f"({p})" for p in patterns)
    args = ["grep", "-rn", "-I", "-E", alt]
    for g in includes:
        args.append(f"--include={g}")
    args.append(root)

    p = subprocess.run(args, capture_output=True, text=True,
                       errors="replace")
    matches: list[dict] = []
    for line in p.stdout.splitlines():
        if not line:
            continue
        idx = line.rfind(":")
        if idx < 0:
            continue
        txt = line[idx + 1:]
        head = line[:idx]
        idx2 = head.rfind(":")
        if idx2 < 0:
            continue
        path = head[:idx2]
        try:
            ln = int(head[idx2 + 1:])
        except ValueError:
            continue
        matches.append({"file": path, "line": ln, "match": txt})
    return matches


def _apply_limits(ranked: list[dict], max_per_file: int, max_total: int,
                  truncate: int) -> tuple[list[dict], int]:
    """Лимиты: max_per_file на файл, max_total всего. Возвращает (shown, skipped)."""
    shown: list[dict] = []
    per_file: dict[str, int] = {}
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
            m["match"] = cli_mod.truncate(m["match"], truncate)
        shown.append(m)
        per_file[f] = per_file.get(f, 0) + 1
    return shown, skipped


def _build_tree(matches: list[dict], root: str,
                max_files_per_dir: int) -> tuple[dict, list[dict]]:
    """Дерево папки→файлы со счётчиками.

    Каждый узел содержит count совпадений; папки — сумму по файлам.
    Если файлов в папке > max_files_per_dir, в дереве остаются первые N
    (по count desc), остальные возвращаются как overflow для файла.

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
        # сортировка файлов по count desc
        fnames = sorted(files, key=lambda k: (-files[k]["count"], k))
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
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(content)
    raw = content.encode("utf-8")
    import hashlib
    return {
        "path": p,
        "bytes": len(raw),
        "lines": len(lines),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def main(argv: list[str]) -> int:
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
        "--output": {"type": "str", "default": ""},
        "--json": {"type": "flag"},
    }

    try:
        values, positional = cli_mod.parse_argv(argv, spec)
    except ValueError as e:
        msg = str(e)
        hint = _flag_error_hint(msg)
        return cli_mod.fail(msg, hint=hint, tool="search")

    if positional == ["__help__"]:
        sys.stderr.write(USAGE)
        return 2

    root = values["--root"]
    patterns = values["--pattern"]
    includes = values["--include"]

    cfg = config.load_config()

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
    if use_rg:
        matches = _rg_run(root, patterns, includes,
                          values["--max-per-file"], values["--context"])
    else:
        if shutil.which("grep") is None:
            return cli_mod.fail(
                "neither rg nor grep available",
                hint=hints.error_hint("search", "neither_engine"),
                tool="search",
        )
        sys.stderr.write("note: rg not found, using grep fallback (slower)\n")
        matches = _grep_run(root, patterns, includes)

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
        out = json.dumps({"_meta": meta}, ensure_ascii=False)
        sys.stdout.write(out + "\n")
        return 1

    rank_mode = values["--rank"]
    if rank_mode == "bm25":
        ranked = rerank.bm25_rank(matches, patterns, values["--tokenizer"])
    else:
        ranked = list(matches)

    total_matches = len(ranked)
    max_output = cfg.get("max_output", 500000)

    # flat-режим: плоский список inline (старое поведение)
    if values["--flat"]:
        shown, skipped = _apply_limits(
            ranked, values["--max-per-file"], values["--max-total"],
            values["--truncate"],
        )
        files_count = len({m["file"] for m in shown})
        flat_hint = hints.hint("search", "hint_flat",
                               shown=len(shown), total=total_matches)
        tip = hints.info_hint("view_file")
        meta = {
            "patterns": len(patterns),
            "files": files_count,
            "shown": len(shown),
            "total": total_matches,
            "skipped": skipped,
            "rank": rank_mode,
            "matches_file": _write_matches_to_file(
                shown, _default_output(values["--output"], "matches")),
            "hint": f"{flat_hint} {tip}" if tip else flat_hint,
        }
        if values["--top-score"] and rank_mode == "bm25":
            stats = rerank.score_stats(shown)
            if stats:
                meta["scores"] = stats
        return cli_mod.emit_jsonl(list(shown), meta, max_output)

    # дерево (по умолчанию)
    max_files = cfg.get("max_files_per_dir", 10)
    tree, overflow = _build_tree(ranked, root, max_files)

    # полные совпадения и overflow — в файлы (ranked: с score, если bm25)
    matches_file = _write_matches_to_file(
        ranked, _default_output(values["--output"], "matches"))
    meta = {
        "patterns": len(patterns),
        "files": sum(len(d["files"]) for d in tree["dirs"].values()),
        "dirs": len(tree["dirs"]),
        "total": tree["total"],
        "rank": rank_mode,
        "tree": tree,
        "matches_file": matches_file,
    }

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

    return cli_mod.emit_jsonl([], meta, max_output)


def _default_output(requested: str, kind: str) -> str:
    """Путь вывода: явный --output или spill cli-results/<day>/<kind>.jsonl."""
    if requested:
        return requested
    return str(store.result_path(f"{kind}.jsonl"))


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