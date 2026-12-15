"""_engine.py — ядро обработки вывода (C1: process + pre).

Жизненный цикл строки (cmd):
  pre_rewrite (до subprocess) → subprocess → spill → process (пост):
  generic-конвейер → плагин/фильтр → preview → safe-list → recovery/sidecar
  → итоговый ratio-gate → view → metrics.

Гарантии: fail-open (исключение → errlog, raw сохранён; фильтр fail-closed),
идемпотентность, детерминизм (одинаковый вход → байт-в-байт).
"""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

from .. import errlog, store
from . import _critical, _dispatch, _generic, _pre, _treegroup

SAFE_PATTERNS = ("<system-reminder>", "<tool_use", "<antml:")

PROCESSED_KEY = "_mc_processed"


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _settings(cfg: dict, plugin: str) -> dict:
    """DEFAULT_CONFIG ← cfg ← cfg["plugins"][plugin] (C1.8, deep)."""
    from .. import config as _cfg_mod
    merged = _cfg_mod.deep_merge(_cfg_mod.DEFAULT_CONFIG, cfg)
    over = (cfg.get("plugins") or {}).get(plugin) or {}
    if isinstance(over, dict):
        merged.update(over)
    return merged


def _has_secret(text: str) -> bool:
    import re
    pats = (r"-----BEGIN [A-Z ]*PRIVATE KEY", r"AKIA[0-9A-Z]{16}",
            r"(?i)api[_-]?key\s*[:=]\s*\S+")
    return any(re.search(p, text) for p in pats)


def _safe_list(text: str) -> tuple[str, bool]:
    """Убрать маркеры агентов из view (секреты/рекурсия)."""
    hit = False
    out_lines = []
    for ln in text.split("\n"):
        if any(p in ln for p in SAFE_PATTERNS):
            hit = True
            continue
        out_lines.append(ln)
    return "\n".join(out_lines), hit


def _safe_list_keep_rows(text: str) -> tuple[str, bool]:
    """Neutralize unsafe markers without discarding entire list rows."""
    original = text
    for pattern in SAFE_PATTERNS:
        text = text.replace(pattern, "[unsafe marker removed]")
    return text, text != original


def _explicit_git_status_format(tokens: list[str]) -> bool:
    """An explicit format/branch/pathspec may not be porcelain v1."""
    for token in tokens[2:]:
        if (token in {"--", "--short", "--long", "--porcelain", "--branch"}
                or token.startswith("--porcelain=")
                or re.fullmatch(r"-[a-zA-Z]*[bs][a-zA-Z]*", token)):
            return True
    return False


def _unambiguous_search_groups(tokens: list[str], text: str, cmd: str) -> bool:
    """Only group the narrow, explicitly numbered and filename-prefixed form.

    Colon-delimited grep output has no general unambiguous filename boundary:
    both filenames and match text may contain colons. Do not infer provenance
    from text that could equally be a filename or a match. Unknown/valued
    switches and shell compounds are intentionally left ungrouped.
    """
    if (_pre.deny_reason(cmd) is not None or
            any(any(char in arg for char in "*?[]{}~") for arg in tokens[1:])):
        return False
    numbered = filename = False
    args = tokens[1:]
    index = 0
    separated = False
    while index < len(args):
        token = args[index]
        if token == "--":
            separated = True
            index += 1
            break
        if not token.startswith("-") or token == "-":
            break
        if token == "--line-number":
            numbered = True
        elif token == "--with-filename":
            filename = True
        elif (token.startswith("-") and len(token) > 1 and
              all(ch in ("inwFxvHs" + ("rREIS" if tokens[0] == "grep" else "S"))
                  for ch in token[1:])):
            numbered = numbered or "n" in token[1:]
            filename = filename or "H" in token[1:]
        else:
            return False
        index += 1
    # Switches after the pattern may still be parsed by grep/rg. Do not try
    # to distinguish them from operands unless -- has ended option parsing.
    if not separated and any(arg.startswith("-") for arg in args[index + 1:]):
        return False
    if not numbered or not filename or index >= len(args):
        return False
    # With recursive/directory inputs even a syntactically valid filename-like
    # line can be part of a single filename containing a newline. Restrict
    # grouping to explicit non-directory operands and require every label to
    # be one of those exact operands. This is not protection from filesystem
    # changes by other processes or a dishonest executable.
    operands = args[index + 1:]
    if not operands or any(path == "-" or ":" in path or Path(path).is_dir() for path in operands):
        return False
    lines = [line for line in text.split("\n") if line]
    allowed = set(operands)
    return bool(lines) and all(
        re.match(r"^[^:]+:[0-9]+:", line) and
        line.split(":", 1)[0] in allowed and
        len(re.findall(r"(?=:[0-9]+:)", line)) == 1
        for line in lines)


def _filter_lines(text: str, expr: str) -> tuple[str, dict]:
    """Строгий OR-фильтр |слово|слово одним проходом (formats §11)."""
    words = [w for w in expr.split("|") if w]
    lines = text.split("\n") if text else []
    if text.endswith("\n") and lines and lines[-1] == "":
        lines = lines[:-1]
    total = len(lines)
    if not words:
        return text, {"expr": expr, "matched": total, "total": total}
    kept = [ln for ln in lines if any(w in ln for w in words)]
    return "\n".join(kept), {
        "expr": expr, "matched": len(kept), "total": total,
    }


def _write_view(row: dict, text: str, plugin: str, fmt: str,
                based_on: str, applied: list[str]) -> dict:
    # 6.31: усечённый view обязан оставить ссылку на полный вывод —
    # маркер читается из текста, а не из applied (плагин мог добавить его сам).
    if "… [" in text or "omitted:" in text or "…[cut]" in text:
        row["_view_truncated"] = True
    meta = store.spill(row["id"], "view", text)
    return {
        "path": meta["path"],
        "bytes": meta["bytes"],
        "lines": meta["lines"],
        "sha256": meta["sha256"],
        "based_on": based_on,
        "plugin": plugin,
        "format": fmt,
        "applied": applied,
    }


def _errors_sidecar(row: dict, out_text: str, err_text: str,
                    max_inline: int, force_all_critical: bool = False,
                    show_info: bool = False) -> None:
    """C1.11: critical-строки → <id>.errors + row.errors + секция view."""
    plugin = (row.get("processing") or {}).get("plugin", "").split("->", 1)[0]
    # search-плагины: counts-first view не публикует строки совпадений, поэтому
    # sidecar хранит ВСЕ critical-строки оригинала, даже при успешном прогоне
    # (иначе строки теряются молча — ни во view, ни в sidecar).
    # treegroup (doc/plan/18-treegroup.md) схлопывает строки в счётчики по той же причине.
    preserve_matches = force_all_critical or plugin.startswith("search/")
    # §2.5: sidecar всегда индексирует полный набор критичных строк обоих
    # каналов; SUMMARY в view не дублирует уже представленные (см. injection).
    out_crit = _critical.find_critical(out_text)
    crit = out_crit + _critical.find_critical(err_text)
    # Keep each distinct line and the number of exact repetitions.
    counts: dict[str, int] = {}
    for ln in crit:
        counts[ln] = counts.get(ln, 0) + 1
    uniq = list(counts)
    if not uniq:
        plugin = (row.get("processing") or {}).get("plugin", "")
        if plugin.startswith(("test/", "lint/", "build/", "pkg/")):
            meta = store.spill(row["id"], "errors", "")
            row["errors"] = {"count": 0, "file": meta["path"]}
        return
    sidecar_lines = [f"{ln} ×{counts[ln]}" if counts[ln] > 1 else ln for ln in uniq]
    meta = store.spill(row["id"], "errors", "\n".join(sidecar_lines) + "\n")
    row["errors"] = {"count": len(uniq), "file": meta["path"]}
    if preserve_matches:
        # Matches are query results, not errors: never label them as an error
        # summary inside a counts-first view, just make them addressable.
        row["hint"] = (row.get("hint", "") +
                       f" critical match lines: {meta['path']}").strip()
        return
    inline = uniq[:max_inline]
    more = len(uniq) - len(inline)
    section = ["", f"SUMMARY: {len(uniq)} error line(s)"]
    section.extend(f"[{i + 1}] {ln}" for i, ln in enumerate(inline))
    if more > 0:
        section.append(f"… {more} more → {meta['path']}")
    section.append(
        f"all run errors: multi-search --results \"error\" "
        f"--root {store._root()} --include \"*.errors\""
    )
    row.setdefault("_errors_section", "\n".join(section))


def _process_read(row: dict, cfg: dict) -> dict:
    """Окно чтения → view с omitted-метками и next-window хинтом (C3.2).

    Флаг идемпотентности уже выставлен вызывающим process().
    """
    read = row.get("read") or {}
    if not read.get("path"):
        return row
    try:
        text = (_verified_spill_text(read) if read.get("sha256") else
                Path(read["path"]).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError, TypeError, KeyError):
        row["source_error"] = "read spill unavailable or changed; view not verified"
        raise
    total = int(row.get("total_lines") or 0)
    off = int(row.get("offset") or 1)
    lines = text.split("\n") if text else []
    if text.endswith("\n") and lines and lines[-1] == "":
        lines = lines[:-1]
    shown = len(lines)
    above = off - 1
    below = max(0, total - (above + shown))
    span = f"{off}-{off + shown - 1}" if shown else "none"
    header = (f"[view by read | lines {span} "
              f"of {total}; omitted {above} above / {below} below]")
    body = text
    pcfg = _settings(cfg, "read")
    _errors_sidecar(row, text, "",
                    int((pcfg.get("errors") or {}).get("max_inline", 10)))
    row.pop("_errors_section", None)
    filt = cfg.get("_filter") or pcfg.get("filter") or ""
    applied = ["read_window"]
    if pcfg.get("lossless"):
        applied.append("lossless")
    if filt:
        # The strict view contains only matching lines, not window headers.
        view_text, row["filter"] = _filter_lines(body, filt)
        applied.append("filter")
    else:
        if not pcfg.get("lossless") and shown > int(pcfg.get("preview_min_lines", 200)):
            pv = _generic.preview(body, pcfg)
            if pv is not None:
                body = pv
                applied.append("preview")
        view_text = header + "\n" + body
    # Read views are agent-facing too. Neutralize known markers without
    # dropping the surrounding source line; the byte-exact read spill remains
    # available. Reapply strict filters because replacing a marker may remove
    # the only match from a selected line.
    view_text, hit = _safe_list_keep_rows(view_text)
    if hit:
        applied.append("safe_list")
        if filt:
            view_text, final_filter = _filter_lines(view_text, filt)
            row["filter"]["matched"] = final_filter["matched"]
    meta = store.spill(row["id"], "view", view_text)
    row["view"] = {
        "path": meta["path"], "bytes": meta["bytes"],
        "lines": meta["lines"], "sha256": meta["sha256"],
        "based_on": read.get("sha256", ""),
        "plugin": "read", "format": "lines",
        "applied": applied,
    }
    if below > 0:
        nxt = off + shown
        lim = int(row.get("limit") or 100)
        import shlex
        suffix = " signatures" if row.get("symbols") is not None else ""
        file_arg = shlex.quote(row.get("file", "FILE"))
        window_spec = f"{file_arg} +{nxt} {lim}{suffix}"
        entry = shlex.quote(f"id=NEXT :: {window_spec}")
        row["hint"] = (row.get("hint", "") +
                       f" next window: --read {window_spec} (spec only); "
                       f"command example: multi-exec --read {entry} (id=NEXT placeholder)").strip()
    proc = row.setdefault(
        "processing",
        {"plugin": "read", "applied": [], "defaults_used": False,
         "ratio": 1.0, "state": "applied"},
    )
    proc["plugin"] = "read"
    raw_bytes = int(read.get("bytes", 0))
    _finish(row, proc, applied,
            ratio=(meta["bytes"] / raw_bytes if raw_bytes else 1.0), view=row["view"])
    return row


def process(row: dict, cfg: dict) -> dict:
    """Пост-обработка строки + публикация подсказок плагина (все пути)."""
    result = _process_impl(row, cfg)
    _attach_plugin_hint(result)
    return result


def _on_empty_policy(value) -> tuple[str | None, str | None]:
    """Разобрать ``on_empty`` → (policy, message) по 6.34.

    Строка-сообщение — легаси-форма ``{policy: message}``; строка-политика
    (ok|warn|error|original) означает пустой view без синтетики.
    """
    if isinstance(value, dict):
        policy = str(value.get("policy", "message") or "message")
        return policy, value.get("message")
    if not isinstance(value, str) or not value:
        return None, None
    if value in ("ok", "warn", "error", "original"):
        return value, None
    return "message", value


def _original_meta(row: dict, plugin_doc) -> dict:
    """Ссылка на оригинал (6.28): отдельное поле, вне ``view``."""
    from .. import store
    streams = getattr(plugin_doc, "streams", "stdout")
    channel = {"stderr": "stderr"}.get(streams, "stdout")
    meta = (row.get(channel) or {}) if streams != "both" else {}
    text = plugin_doc.original or ""
    if meta and meta.get("path") and meta.get("sha256"):
        lines = meta.get("lines", text.count("\n") + (
            1 if text and not text.endswith("\n") else 0))
        return {"path": meta["path"], "bytes": meta.get("bytes", len(text.encode())),
                "lines": lines, "sha256": meta["sha256"],
                "based_on": meta.get("sha256"), "chars": len(text)}
    ref = store.spill(str(row.get("id", "")), "original", text)
    ref["based_on"] = ref.get("sha256")
    ref["chars"] = len(text)
    return ref


def _attach_plugin_hint(row: dict) -> dict:
    """Подсказка плагина публикуется для КАЖДОГО исхода (ok тоже).

    Для успешных строк предпочтительнее ``hint_ok``: он говорит агенту, что
    читать вывод не нужно. Без него остаётся общий ``hint``.
    """
    if row.get("_mc_hint_attached"):
        return row
    row["_mc_hint_attached"] = True
    cmd = row.get("cmd") or row.get("cmd_executed") or ""
    if not cmd:
        return row
    from . import _pyplugin
    try:
        _pyplugin._ensure_loaded()
        tokens = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
        argv, _wraps = _dispatch.unwrap_wrappers(tokens)
        cls = _pyplugin.match(tuple(argv))
    except Exception:
        return row  # fail-open: подсказка — необязательная надстройка
    if cls is None:
        _append_truncated_path(row)
        return row
    proc_state = (row.get("processing") or {}).get("state")
    ok = (proc_state not in ("skipped_no_answer", "failed_fail_open",
                             "empty_error", "skipped_requirement")
          and row.get("status") == "ok" and row.get("exit", 0) == 0
          and (row.get("processing") or {}).get("verdict") != "failed"
          and not row.get("timeout")
          and not any(str(a).startswith("refuse:")
                      for a in ((row.get("processing") or {}).get("applied") or []))
          # A piped command can exit 0 while the output still reports failures:
          # never claim "nothing to read" when the sidecar found critical lines.
          and not int((row.get("errors") or {}).get("count") or 0))
    text = getattr(cls, "hint_ok", None) if ok else None
    text = text or getattr(cls, "hint", None) or ""
    # 4.12: диагностика движка (усечённый view, pipeline) идёт до подсказки
    # плагина. Pipeline скрывает exit и полный поток уже на shell-уровне.
    _append_truncated_path(row)
    if "|" in tokens or "|&" in tokens:
        row["hint"] = (row.get("hint", "") +
                       " pipeline: shell exit is last stage; separate --cmd keeps"
                       " each exit and verdict").strip()
    if isinstance(text, str) and text.strip():
        row["hint"] = (row.get("hint", "") + " " + text.strip()).strip()
    return row


def _append_truncated_path(row: dict) -> None:
    """6.31/6.37: усечённый view без ссылки в hint получает stdout.path.

    Иначе агент видит «… [N omitted]» и не знает, где взять остаток;
    относится и к generic-строкам без плагина (preview режет длинный вывод).
    """
    if not row.get("_view_truncated"):
        return
    if any(marker in row.get("hint", "")
           for marker in ("stdout.path", "--read", "--expand", "stderr.path", "failures:")):
        return
    parts = []
    errors_file = (row.get("errors") or {}).get("file", "")
    if errors_file:
        # Усечённый view: ближайший полный список — failures-sidecar, плюс полный stdout.
        parts.append(f"failures: {errors_file}")
    path = (row.get("stdout") or {}).get("path", "")
    if path:
        parts.append(f"full output: {path}")
    if parts:
        row["hint"] = (row.get("hint", "") + " " + " ".join(parts)).strip()


def _process_impl(row: dict, cfg: dict) -> dict:
    """Пост-обработка строки: generic + плагин + view + метрики."""
    if row.get(PROCESSED_KEY):
        return row  # идемпотентность (opencode)
    row[PROCESSED_KEY] = True

    if "stdout" not in row and "read" not in row:
        return row
    if "stdout" not in row:
        try:
            return _process_read(row, cfg)
        except Exception as exc:
            proc = row.setdefault("processing", {"plugin": "read", "applied": []})
            read = row.get("read") or {}
            return _fail_open(row, cfg, proc, exc, read.get("path", ""),
                              read.get("sha256", ""))

    stdout_meta = row.get("stdout") or {}
    stderr_meta = row.get("stderr") or {}
    stdout_path = stdout_meta.get("path", "")
    based_on = stdout_meta.get("sha256", "")
    proc = row.setdefault(
        "processing",
        {"plugin": "generic", "applied": [], "defaults_used": False,
         "ratio": 1.0, "state": "applied"},
    )
    applied: list[str] = proc.setdefault("applied", [])

    try:
        # A hashed spill must not be treated as empty or trusted after it was
        # deleted or overwritten. Legacy metadata without hashes remains
        # best-effort for compatibility. Source bytes are read once so the
        # treegroup index can address byte ranges of the same snapshot.
        if based_on:
            orig, source_bytes = _verified_spill(stdout_meta)
        else:
            orig, source_bytes = _read(stdout_path), None
        err_text = (_verified_spill_text(stderr_meta) if stderr_meta.get("sha256")
                    else _read(stderr_meta.get("path", "")))
    except (OSError, ValueError, TypeError, KeyError) as e:
        row["source_error"] = "command spill unavailable or changed; view not verified"
        return _fail_open(row, cfg, proc, e, stdout_path, based_on)

    try:
        return _process_inner(row, cfg, orig, err_text, based_on, proc, applied,
                              source_bytes)
    except Exception as e:  # fail-open: НИКОГДА не ронять агента
        return _fail_open(row, cfg, proc, e, stdout_path, based_on)


def _verified_spill(meta: dict) -> tuple[str, bytes]:
    """Verified spill bytes plus the universally normalized text of the same read."""
    raw = Path(meta["path"]).read_bytes()
    if meta.get("sha256") and hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("source changed")
    return io.StringIO(raw.decode("utf-8", errors="replace"), newline=None).read(), raw


def _verified_spill_text(meta: dict) -> str:
    """Read a spill for fallback diagnostics, rejecting changed bytes when hashed."""
    return _verified_spill(meta)[0]


def _fail_open(row, cfg, proc, exc, source_path, based_on):
    """Keep raw on errors, but never silently replace a strict view with raw."""
    errlog.log("engine", "fail_open", f"{type(exc).__name__}: {exc}",
               id=row.get("id"), plugin=proc.get("plugin"))
    proc["state"] = "failed_fail_open"
    applied = proc.setdefault("applied", [])
    applied.append("fail_open")
    row.pop("view", None)
    row.pop("_errors_section", None)
    channel = ("stdout" if "stdout" in row
               else "read" if "read" in row else None)
    if channel:
        # A failure may occur before or after an existing sidecar was written.
        # Rebuild only from verified available channels, or report that the
        # sidecar is unreliable; never let this secondary failure mask raw.
        row.pop("errors", None)
        try:
            out_text = _verified_spill_text(row.get(channel) or {})
            err_text = (_verified_spill_text(row.get("stderr") or {})
                        if channel == "stdout" else "")
            _errors_sidecar(row, out_text, err_text, 0,
                            show_info=cfg.get("info_messages") is True)
            row.pop("_errors_section", None)
        except Exception:
            row.pop("errors", None)
            row.pop("_errors_section", None)
            row["sidecar_error"] = "error sidecar unavailable; see raw stdout and stderr"
    overrides = cfg.get("plugins") or {}
    plugin = proc.get("plugin", "generic").split("->", 1)[0]
    per_plugin = overrides.get(plugin, {}) if isinstance(overrides, dict) else {}
    per_plugin = per_plugin if isinstance(per_plugin, dict) else {}
    expr = (row.get("filter_expr") or cfg.get("_filter") or per_plugin.get("filter")
            or cfg.get("filter"))
    if expr:
        try:
            raw = Path(source_path).read_bytes()
            if based_on and hashlib.sha256(raw).hexdigest() != based_on:
                raise ValueError("source changed")
            # Match Path.read_text's universal-newline behavior.
            original = io.StringIO(raw.decode("utf-8", errors="replace"), newline=None).read()
            filtered, info = _filter_lines(original, expr)
            filtered, _ = _safe_list(filtered)
            _, after_safe_list = _filter_lines(filtered, expr)
            info["matched"] = after_safe_list["matched"]
            row["filter"] = info
            applied.append("filter_fallback")
            row["view"] = _write_view(row, filtered, proc.get("plugin", "generic"),
                                      "lines", based_on, list(applied))
        except Exception:
            row["filter_error"] = "filtered view unavailable; raw is unfiltered"
    return row


def _process_inner(row, cfg, orig, err_text, based_on, proc, applied,
                   source_bytes=None):
    cmd = row.get("cmd") or row.get("cmd_executed") or ""
    stdout_path = (row.get("stdout") or {}).get("path", "")
    from . import _pyplugin
    _pyplugin._ensure_loaded()
    _tokens = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
    _match_argv, _wraps = _dispatch.unwrap_wrappers(_tokens)
    cls = _pyplugin.match(tuple(_match_argv))
    plugin = cls.name if cls is not None else "generic"
    proc["plugin"] = plugin
    pcfg = _settings(cfg, plugin)
    filt = row.get("filter_expr") or cfg.get("_filter") or pcfg.get("filter") or ""
    tokens = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
    status_format = (plugin == "git/status" and _explicit_git_status_format(tokens))
    preserve_list_rows = (not filt and
                          (plugin in ("gh/run", "gh/pr") or status_format))
    if status_format and not filt:
        applied.append("preserve_status_format")
    # NUL-delimited command output is not line-oriented (e.g. git status -z).
    # Preserve the exact stdout spill instead of emitting a truncated/decoded
    # view. An explicitly requested text filter still uses the existing path.
    if "\x00" in orig and not filt:
        applied.append("nul_stdout_passthrough")
        proc["state"] = "skipped_nul_stdout"
        _errors_sidecar(row, orig.replace("\x00", "\n"), err_text, 0,
                        show_info=cfg.get("info_messages") is True)
        row.pop("_errors_section", None)
        row["hint"] = (row.get("hint", "") +
                       " NUL-delimited stdout: stdout.path, --expand --bytes").strip()
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row

    # per-plugin caps — атрибуты класса плагина (cap-классы на плагин).
    if cls is not None:
        for k in ("preview_min_lines", "preview_head", "preview_tail",
                  "min_input_length", "min_input_tokens", "ratio_gate",
                  "recover_critical_lines", "noise_lines", "json_compact", "ansi"):
            value = getattr(cls, k, None)
            if value is not None:
                pcfg[k] = value

    # --- атрибуты плагина (C1.12): объявлены → отражаем в applied ---
    attrs = row.get("attrs") or {}
    if attrs and cls is not None:
        decl = getattr(cls, "attributes", None) or {}
        for k in sorted(attrs):
            if k in decl:
                applied.append(f"attr:{k}")

    text = orig
    # --- generic-конвейер ---
    if pcfg.get("ansi", True):
        t2 = _generic.ansi_strip(text)
        if t2 != text:
            applied.append("ansi_strip")
        text = t2

    # Complete JSON output is data, even for failed commands or
    # plugins that normally transform logs. Never run line-oriented operations,
    # recovery or summary on it unless the user explicitly requested a filter.
    json_passthrough = (_generic.is_json(text)
                        and not filt)
    # Even if earlier noise filtering drops a marker line, falling back to raw
    # would expose it again. JSON passthrough keeps its existing data contract.
    unsafe_source = not json_passthrough and any(p in orig for p in SAFE_PATTERNS)

    # --- protected (секреты): только generic-safe view, без lossy-шагов ---
    redacts = bool(cls is not None and getattr(cls, "redacts_secrets", False))
    # Do not bypass a plugin's explicit redaction pipeline: existing
    # third-party plugins may rely on it when a strict filter is requested.
    # This declaration is not itself a guarantee of effective redaction.
    strict_source_filter = bool(filt and not redacts)
    protected = _has_secret(text) and not redacts
    if protected:
        proc["state"] = "skipped_protected"
        applied.append("protected")

    # If summarizing lockfile blocks, preserve the rest of the diff rather than
    # passing it through generic noise and line truncation stages.
    summarized_diff = None
    if (plugin == "git/diff" and not pcfg.get("lossless") and not protected
            and not filt):
        from . import _git
        candidate = _git.summarize_lockfiles(text)
        if candidate != text:
            summarized_diff = candidate

    if pcfg.get("lossless"):
        applied.append("lossless")
    elif not protected and not strict_source_filter:
        # Ordinarily an explicit strict filter is applied to source lines;
        # declared redactors retain their existing processing pipeline.
        t2 = text if json_passthrough or preserve_list_rows or summarized_diff is not None else _generic.noise_filter(text, pcfg.get("noise_lines"))
        if t2 != text:
            applied.append("noise_filter")
        text = t2
        t2 = _generic.json_compact(text, pcfg.get("json_compact", True))
        if t2 != text:
            applied.append("json_compact")
            text = t2

    # Count occurrences, not only distinct sidecar entries: repeated errors
    # must not evade the inline cap. JSON, protected and lossless stay intact.
    inline_cap = max(0, int((pcfg.get("errors") or {}).get("max_inline", 10)))
    cap_candidate = (not filt and not preserve_list_rows
                     and row.get("status") in ("error", "timeout")
                     and not protected and not pcfg.get("lossless")
                     and not json_passthrough)
    excess_errors = (cap_candidate and
                     len(_critical.find_critical(orig) + _critical.find_critical(err_text)) > inline_cap)

    # --- min_input_tokens (deprecated: min_input_length): короткий вывод не трогаем ---
    from .. import config as _config, tokens as _tokens
    min_tokens = _config.token_limit(pcfg, "min_input_tokens",
                                     "min_input_length", 0)
    if (min_tokens and _tokens.count(text) < min_tokens
            and not filt and not unsafe_source and not excess_errors):
        applied.append("min_input_length")
        _errors_sidecar(row, orig, err_text,
                        int((pcfg.get("errors") or {}).get("max_inline", 10)),
                        show_info=cfg.get("info_messages") is True)
        row.pop("_errors_section", None)
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row

    if summarized_diff is not None:
        text = summarized_diff
        applied.append("lockfile_summary")

    # --- treegroup (doc/plan/18-treegroup.md): иерархическая группировка строк источника ---
    tg_spec, tg_reason = _treegroup.resolve(cls, row.get("attrs") or {}, pcfg)
    tg_nodes = None
    if tg_spec is None:
        if tg_reason != "not_requested":
            applied.append(f"treegroup_disabled:{tg_reason}")
    else:
        blockers = []
        if filt:
            blockers.append("filter")
        elif protected:
            blockers.append("protected")
        elif pcfg.get("lossless"):
            blockers.append("lossless")
        elif json_passthrough:
            blockers.append("json")
        elif preserve_list_rows:
            blockers.append("preserve_rows")
        elif summarized_diff is not None:
            blockers.append("lockfile_summary")
        elif unsafe_source:
            blockers.append("unsafe_source")
        elif source_bytes is None:
            blockers.append("no_source")
        elif not orig.strip():
            blockers.append("empty")
        if blockers:
            applied.append(f"treegroup_disabled:{blockers[0]}")
        else:
            try:
                tree_text, tg_nodes, tg_used, tg_capped = _treegroup.build(
                    source_bytes, tg_spec,
                    pointer=f"{store.storage_id(row['id'])}.groups",
                    truncate=_config.token_limit(
                        pcfg, "truncate_line_tokens", "truncate_line", 75),
                    clean=_generic.ansi_strip if pcfg.get("ansi", True) else None)
            except Exception:
                tg_nodes = None
                applied.append("treegroup_disabled:error")
            else:
                text = tree_text
                applied.append("treegroup")
                applied.extend(f"treegroup:level{n}" for n in sorted(tg_used))
                if tg_capped:
                    applied.append("treegroup_capped")
                row["_explicit_view"] = True

    # --- Python-плагин (план 20 §2.3, план 21 A3): стадия обработки ---
    plugin_doc = None
    if (not pcfg.get("lossless") and not protected and not strict_source_filter
            and not json_passthrough and not preserve_list_rows and summarized_diff is None
            and tg_nodes is None):
        from . import _pyplugin
        text_before_plugin = text
        _tokens = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
        _match_argv, _wraps = _dispatch.unwrap_wrappers(_tokens)
        for _wrap in _wraps:
            applied.append(f"unwrap:{_wrap}")
        _applied_before = len(applied)
        plugin_doc = _pyplugin.apply(
            _pyplugin.build_doc(row, text, orig, err_text, cfg, pcfg,
                                match_argv=tuple(_match_argv)),
            cfg, pcfg, applied, match_argv=tuple(_match_argv))
        if plugin_doc is not None:
            text = plugin_doc.text
            proc["plugin"] = plugin_doc.provenance.get("plugin", proc["plugin"])
            if plugin_doc.provenance.get("caption"):
                proc["caption"] = plugin_doc.provenance["caption"]
            applied.extend(plugin_doc.provenance.get("markers", []))
            if pcfg.get("budget_tokens"):
                fitted = plugin_doc.fit(text)
                if fitted != text:
                    text = fitted
                    applied.append("budget_fit")
            # on_empty (6.2, 6.34): пустой stdout при успехе — политика плагина.
            policy, message = _on_empty_policy(
                plugin_doc.provenance.get("on_empty"))
            if (policy and not text.strip() and row.get("status") == "ok"
                    and row.get("exit") == 0 and not row.get("timeout")
                    and not row.get("output_incomplete")
                    and plugin_doc.kind != "refuse"):
                if policy == "message" and message:
                    text = str(message)
                    applied.append("on_empty")
                elif policy == "error":
                    # verdict: failed, state=empty_error, exit не меняется (6.2)
                    proc["state"] = "empty_error"
                    proc["verdict"] = "failed"
                    applied.append("on_empty:error")
                elif policy == "original":
                    applied.append("on_empty:original")
                    plugin_doc.with_original()
                    proc["state"] = "original_only"
                elif policy == "ok":
                    applied.append("on_empty:ok")
                else:                       # warn — пустой view + hint
                    applied.append("on_empty:warn")
                row["_explicit_view"] = True
            # Явное решение — только при always_view / on_empty / original:
            # обычный digest плагина проходит через ratio-gate.
            if (plugin_doc.provenance.get("always_view")
                    or "on_empty" in applied
                    or any(a.startswith("on_empty:") for a in applied)
                    or plugin_doc.original is not None):
                row["_explicit_view"] = True
            if plugin_doc.original is not None:
                row["original"] = _original_meta(row, plugin_doc)
        elif any(a.startswith("plugin_error:") for a in applied[_applied_before:]):
            # §6.9: падение transform — журнал + явное состояние, текст generic.
            errlog.log("engine", "plugin_error",
                       str(applied[_applied_before:]), id=row.get("id"),
                       plugin=proc.get("plugin"))
            proc["state"] = "failed_fail_open"
        elif any(a == "skipped_plugin_input" for a in applied[_applied_before:]):
            # §6.24: плагин не смог ответить из-за лимита входа — явный отказ.
            proc["state"] = "skipped_no_answer"
            row["hint"] = (row.get("hint", "")
                           + " answer unavailable: options: --detail preview, --read <stdout.path>").strip()
            # §2.5: sidecar индексирует критические строки и на пути отказа.
            _errors_sidecar(row, orig, err_text, inline_cap,
                            show_info=cfg.get("info_messages") is True)
            row.pop("_errors_section", None)
            _finish(row, proc, applied, ratio=1.0, view=None)
            return row
    elif (preserve_list_rows or summarized_diff is not None) and cls is not None and getattr(cls, "answers", None):
        # preserve-rows: digest строк — форма ответа, но verdict (§6.20) строим.
        from . import _answers as _answers_mod
        from . import _pyplugin
        _bdoc = _pyplugin.build_doc(row, text, orig, err_text, cfg, pcfg,
                                    match_argv=tuple(_match_argv))
        if _answers_mod.build(str(cls.answers), _bdoc, str(cls.name)):
            proc["verdict"] = _bdoc.verdict
            proc["counts"] = _bdoc.answer_counts

    # --- filter (C1.12) ---
    if filt:
        text, finfo = _filter_lines(text, filt)
        row["filter"] = finfo
        applied.append("filter")

    # Declared redactors keep their existing chain semantics, but a chain
    # cannot introduce a line that fails the explicit strict predicate.
    if filt and redacts:
        text, final_filter = _filter_lines(text, filt)
        row["filter"]["matched"] = final_filter["matched"]

    # --- preview (до ratio-gate: именно он уменьшает) ---
    preview_ok = not (cls is not None and getattr(cls, "preview", None) is False)
    if (preview_ok and summarized_diff is None and not filt and not protected and not json_passthrough and not preserve_list_rows
            and "… [" not in text and not pcfg.get("lossless") and tg_nodes is None):
        pv = _generic.preview(text, pcfg, path=stdout_path)
        if pv is not None:
            text = pv
            applied.append("preview")

    if cls is not None and getattr(cls, "always_view", False):
        row["_explicit_view"] = True
    # Use the byte-exact spill size: decoding with replacement and newline
    # normalization can otherwise inflate or shrink the denominator.
    orig_bytes = int((row.get("stdout") or {}).get("bytes", len(orig.encode())))

    # --- safe-list ---
    if json_passthrough:
        text, hit = _safe_list_keep_rows(text)
    elif preserve_list_rows:
        text, hit = _safe_list_keep_rows(text)
    else:
        text, hit = _safe_list(text)
    if hit:
        applied.append("safe_list")
    if filt and hit:
        # The safe-list may remove complete selected lines. Preserve the
        # source total, but report the number actually present in the view.
        _, visible_filter = _filter_lines(text, filt)
        row["filter"]["matched"] = visible_filter["matched"]

    # Rust compiler diagnostics live on stderr, including source locations and
    # code lines that a critical-keyword-only summary cannot reconstruct.
    # Preserve those diagnostics for the two known compiler commands; stderr
    # remains separately available as the byte-exact spill. Do not weaken a
    # strict filter, protected output, lossless mode or a JSON representation.
    diagnostic_plugin = (plugin in ("build/cargo-build", "lint/clippy")
                         or (plugin == "generic" and not orig.strip()
                             and len(err_text.encode("utf-8")) <= 16384))
    if (diagnostic_plugin
            and row.get("status") == "error" and err_text.strip()
            and not filt and not protected and not _has_secret(err_text)
            and not pcfg.get("lossless") and not _generic.is_json(orig)):
        diagnostic = _generic.ansi_strip(err_text) if pcfg.get("ansi", True) else err_text
        if plugin in ("build/cargo-build", "lint/clippy"):
            # Cargo emits compile progress and diagnostic blocks on stderr.
            # Remove only known progress prefixes, never source/code lines.
            diagnostic = _generic.noise_filter(diagnostic, [
                r"^\s+(?:Compiling|Checking|Finished|Blocking|Downloading|Downloaded|Updating) ",
            ])
        # streams="both": плагин уже включил stderr в текст — повторная вставка
        # раздувала бы view (та же ошибка дважды, 6.20/6.23). Добавляются
        # только строки, которых в тексте нет.
        missing = [ln for ln in diagnostic.splitlines()
                   if ln.strip() and ln not in text]
        if missing:
            block = "\n".join(missing)
            if diagnostic.endswith("\n"):
                block += "\n"
            if orig.strip() or text.strip():
                text = text.rstrip("\n") + "\n[multi-cli] stderr:\n" + block
            else:
                # Пустой stdout: view = stderr без маркера (не раздуваем, B4).
                text = block
            applied.append("stderr_diagnostics")

    # Write the complete sidecar before deciding what to display inline.
    _errors_sidecar(row, orig, err_text, inline_cap,
                    force_all_critical=tg_nodes is not None,
                    show_info=cfg.get("info_messages") is True)
    # Remove recognizable critical lines from the transformed view, not just
    # byte-identical source lines: ANSI removal, truncation and dedup may have
    # changed them. The complete original diagnostics remain in the sidecar.
    # Protected/lossless and JSON views must not undergo this lossy step.
    cap_errors = excess_errors and not _generic.is_json(text)
    if cap_errors:
        text = "\n".join(line for line in text.split("\n")
                         if not _critical.is_critical(line))
        applied.append("errors_inline_cap")

    # --- critical recovery (handles_failure exempt) ---
    handles = bool(cls is not None and getattr(cls, "handles_failure", False))
    if not filt and not preserve_list_rows and not json_passthrough and not cap_errors and not handles and proc["state"] == "applied":
        # Do not restore agent-control markers that safe-list just removed.
        safe_orig, _ = _safe_list(orig)
        t2 = _critical.recovery_append(
            text, safe_orig, int(pcfg.get("recover_critical_lines", 20)))
        if t2 != text:
            applied.append("critical_recovery")
            text = t2

    # --- errors sidecar summary (C1.11) ---
    if "_errors_section" in row:
        section = row.pop("_errors_section")
        # A strict filter must not reintroduce unmatched source lines or
        # summary text. The complete critical sidecar remains addressable.
        if not filt and not json_passthrough and not preserve_list_rows:
            # B4/E4: секция дублирует уже видимые critical-строки — не раздуваем
            # view (sidecar остаётся адресуемым через row.errors).
            if (_critical.missing_critical(text, orig)
                    or _critical.missing_critical(text, err_text)):
                text = text.rstrip("\n") + "\n" + section + "\n"
                applied.append("errors_section")
            else:
                applied.append("errors_section_skipped")

    # Recovery and error summaries can introduce raw source text after the
    # first safe-list pass. Reapply it before publication; retain an empty
    # view instead of silently exposing raw when every line was removed.
    if not json_passthrough:
        if preserve_list_rows:
            text, final_hit = _safe_list_keep_rows(text)
        else:
            text, final_hit = _safe_list(text)
        if final_hit and not hit:
            applied.append("safe_list")
        hit = hit or final_hit

    # An applied filter with no matches is a meaningful empty view; omitting it
    # would cause callers to fall back to unfiltered stdout.
    if (not text.strip() and not filt and not hit and not unsafe_source
            and proc["state"] != "empty_error"
            and not (plugin_doc is not None and plugin_doc.kind == "refuse")
            and not (plugin_doc is not None and plugin_doc.verdict == "failed"
                     and plugin_doc.items)
            and not any(a == "on_empty:warn" for a in applied)
            and not (plugin_doc is not None and plugin_doc.original is not None)):
        proc["state"] = "skipped_not_smaller"
        if plugin_doc is not None and plugin_doc.verdict is not None:
            proc["verdict"] = plugin_doc.verdict
            if isinstance(plugin_doc.answer_counts, dict):
                proc["counts"] = plugin_doc.answer_counts
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row

    # Gate the completed candidate, not the intermediate text: recovery,
    # diagnostics and summaries can grow it, while safe-list can shrink it.
    # An error cap must not fall back to an unbounded raw view.
    ratio = len(text.encode()) / orig_bytes if orig_bytes else 1.0
    if (not redacts and not protected and not filt and not cap_errors and not hit and not unsafe_source and not pcfg.get("lossless")
            and not row.get("_explicit_view") and orig_bytes
            and not (plugin_doc is not None
                     and plugin_doc.provenance.get("answers"))
            and ratio >= float(pcfg.get("ratio_gate", 0.9))
            and proc["state"] == "applied"):
        proc["state"] = "skipped_not_smaller"
        applied.append("ratio_gate")
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row

    fmt = (getattr(cls, "view_format", None) or "lines") if cls is not None else "lines"
    # --- контракт ответа (6.17–6.26): view.format=answer ---
    if plugin_doc is not None:
        if (plugin_doc.verdict is not None
                and plugin_doc.provenance.get("answer_only", True)
                # on_empty message уже дал самодостаточный текст (6.34)
                and not any(a == "on_empty" for a in applied)):
            answer_cfg = pcfg.get("answer") or {}
            # Списочные slug: items — и есть ответ, поэтому лимит выше
            # (усечение помечается omitted + where, 6.19–6.23).
            digest_text = text
            _sidecar = (row.get("errors") or {}).get("file")
            if _sidecar and plugin_doc.where_refs and "errors" in plugin_doc.where_refs:
                plugin_doc.where_refs["errors"] = _sidecar
            answer_text = plugin_doc.render_answer(
                max_items=int(answer_cfg.get("max_items", 20) or 20),
                max_lines=int(answer_cfg.get("max_lines", 40) or 40))
            # 6.20/6.23: ответ не должен проигрывать digest'у по содержанию.
            # Если digest компактнее (группировка, полные пути), публикуем его:
            # больший ответ заменил бы более полный текст усечённым.
            # 6.19 ограничивает строку 200 символами: длинный факт (путь,
            # URL) был бы усечён — тогда digest полнее ответа.
            loses_facts = (any(len(str(item)) > 120
                               for item in (plugin_doc.items or []))
                           or any(re.search(r"(?i)\b(error|fatal|panic|exception|traceback)\b", ln)
                                  and "AssertionError" not in ln
                                  and "could not compile" not in ln
                                  and "Traceback (most recent call last)" not in ln
                                  and not ln.strip().startswith(
                                      ("SUMMARY:", "[", "all run errors:"))
                                  and not re.match(r"^.+ \(\d+\)$", ln.strip())
                                  and not ("generated" in ln and "warning" in ln)
                                  and ln.strip() not in answer_text
                                  for ln in _critical.find_critical(digest_text)))
            if (not loses_facts
                    and len(answer_text.encode("utf-8", errors="replace")) <= len(
                        digest_text.encode("utf-8", errors="replace"))):
                text, _ = _safe_list_keep_rows(answer_text)
                fmt = "answer"
            else:
                applied.append("answer_kept_digest")
            # Вердикт — всегда в row: даже когда digest компактнее ответа,
            # агент видит решение без чтения view (6.20), кроме on_empty:error.
            if proc["state"] != "empty_error":
                proc["verdict"] = plugin_doc.verdict
            if isinstance(plugin_doc.answer_counts, dict):
                proc["counts"] = plugin_doc.answer_counts
        elif plugin_doc.verdict is not None:
            # digest после replace() или on_empty-сообщение: вердикт — в row (§6.20).
            if proc["state"] != "empty_error":
                proc["verdict"] = plugin_doc.verdict
            if isinstance(plugin_doc.answer_counts, dict):
                proc["counts"] = plugin_doc.answer_counts
        elif plugin_doc.kind == "refuse":
            # Явный отказ (6.27): публикуется original, answer не строится.
            applied.append("refuse:" + str(getattr(plugin_doc, "refuse_reason", "")))
            proc["state"] = "skipped_no_answer"
            row["hint"] = (row.get("hint", "")
                           + " answer unavailable: options: --detail preview, --read <stdout.path>").strip()
            _finish(row, proc, applied, ratio=1.0, view=None)
            return row
        elif (plugin_doc.verdict is None
              and plugin_doc.provenance.get("content_delivery")):
            # Digest — форма ответа для content delivery (6.24): не отказ.
            applied.append("answer_kept_digest")
            proc["verdict"] = "ok" if row.get("exit", 0) == 0 else "failed"
            if isinstance(plugin_doc.answer_counts, dict):
                proc["counts"] = plugin_doc.answer_counts
        elif plugin_doc.verdict is None and plugin_doc.provenance.get("answers"):
            # Плагин объявил вопрос, но не ответил — view не публикуется (6.24).
            proc["state"] = "skipped_no_answer"
            row["hint"] = (
                row.get("hint", "")
                + " answer unavailable: options: --detail preview, --read <stdout.path>"
            ).strip()
            _finish(row, proc, applied, ratio=1.0, view=None)
            return row
    # An explicit line filter or an invalid JSON candidate must not be
    # advertised as a complete JSON document by a plugin.
    if filt or (fmt == "json" and not _generic.is_json(text)):
        fmt = "lines"
    if tg_nodes is not None:
        fmt = "tree"
    # --- байтовый gate плагина (B4/E4): digest не раздувает маленький вывод ---
    if (plugin_doc is not None and orig_bytes
            and not plugin_doc.provenance.get("always_view")
            and "on_empty" not in applied
            and "failure_retention" not in applied
            and not plugin_doc.provenance.get("keep_raw")
            and plugin_doc.original is None
            and len(text.encode("utf-8")) > orig_bytes):
        proc["state"] = "skipped_not_smaller"
        applied.append("answer_byte_gate" if fmt == "answer" else "plugin_byte_gate")
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row
    if (plugin_doc is not None and plugin_doc.original is not None
            and not text.strip()):
        proc["state"] = "original_only"
        _finish(row, proc, applied, ratio=1.0, view=None)
        return row
    view_meta = _write_view(row, text, proc["plugin"], fmt,
                            based_on, list(applied))
    row["view"] = view_meta
    if tg_nodes is not None and source_bytes is not None:
        # Byte ranges of the same verified snapshot; expansion re-verifies the
        # source hash before slicing (doc/plan/18-treegroup.md §18.3).
        groups_meta = store.spill(
            row["id"], "groups",
            _treegroup.serialize(tg_nodes, source_bytes, based_on))
        row["groups"] = {key: groups_meta[key]
                         for key in ("path", "bytes", "lines", "sha256")}
    _finish(row, proc, applied, ratio=ratio, view=view_meta)
    return row


def _finish(row, proc, applied, ratio, view) -> None:
    proc["applied"] = applied
    raw_b = int((row.get("stdout") or row.get("read") or {}).get("bytes", 0))
    # Report the final published view ratio when available.
    if view and raw_b:
        ratio = int(view.get("bytes", 0)) / raw_b
    proc["ratio"] = round(ratio, 3)
    proc.setdefault("state", "applied")
    # Метрики строки пишет multi_cli.exec (единая точка для всех путей:
    # cmd/read/dedup-ref/--raw), а не движок: иначе дубли и --raw молчат.


def pre_rewrite(cmd: str, cfg: dict) -> dict:
    """Фаза pre: подбор плагина + rewrite дефолтных аргументов (C1.2)."""
    from . import _pre, _pyplugin
    _pyplugin._ensure_loaded()
    _tokens = _dispatch.normalize_tokens(_dispatch.tokenize(cmd))
    _match_argv, _wraps = _dispatch.unwrap_wrappers(_tokens)
    cls = _pyplugin.match(tuple(_match_argv))
    plugin = cls.name if cls is not None else "generic"
    # defaults — атрибут класса; синтетический словарь для чистой логики _pre.
    pre_plugin = None
    defaults = getattr(cls, "defaults", None) if cls is not None else None
    env = getattr(cls, "env", None) if cls is not None else None
    inject = getattr(cls, "inject", None) if cls is not None else None
    if defaults or env or inject:
        pre_plugin = {"name": cls.name, "defaults": defaults or {},
                      "env": env or {}, "inject": inject or {}}
    dated_cmd = cmd
    date_applied = []
    dates = cfg.get("_date_epochs") or {}
    # Only rewrite a simple literal git log command. The CLI rejects other
    # commands with date filters; compounds/expansions must retain their meaning.
    if dates and plugin == "git/log":
        import re
        match = re.match(r"^(\s*(?:[^\s]+/)?git\s+log)(?=\s|$)", cmd)
        tokens = _dispatch.tokenize(cmd)
        date_options = {"--since", "--since-as-filter", "--after", "--until",
                        "--before", "--max-age", "--min-age"}
        has_dates = any(t.split("=", 1)[0] in date_options for t in tokens[2:])
        if match and not _pre.deny_reason(cmd) and not has_dates:
            # --since can prune traversal at an old commit even if an older
            # ancestor has a newer timestamp. Filter instead of pruning history.
            flags = " ".join(f"--{option}=@{dates[key]}" for key, option in
                             (("since", "since-as-filter"), ("until", "until"))
                             if key in dates)
            dated_cmd = cmd[:match.end()] + " " + flags + cmd[match.end():]
            date_applied = [f"attr:{key}" for key in ("since", "until") if key in dates]
        else:
            date_applied = ["skipped_attr:date_conflict_or_unsafe"]
    out, applied = _pre.rewrite(dated_cmd, pre_plugin)
    applied = date_applied + applied
    return {
        "exec": out,
        "applied": applied,
        "plugin": plugin,
        "defaults_used": bool(
            pre_plugin and (pre_plugin.get("defaults") or {}).get("args")
            and any(a.startswith("defaults:") for a in applied)
        ),
    }


__all__ = ["process", "pre_rewrite", "SAFE_PATTERNS"]
