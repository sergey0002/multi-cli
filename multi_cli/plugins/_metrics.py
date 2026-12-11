"""_metrics.py — агрегаты плагинов, запись и чтение метрик.

Запись (append-only, без содержимого вывода) в <root>/_metrics/YYYY-MM-DD.jsonl:
- record_row        — одна строка на позицию exec (cmd/read/dedup-ref/--raw);
- record_expand     — --expand / --symbols;
- append_emit_metrics — emit/batch для опубликованного вывода;
- record_search     — один запуск multi-search;
- record_hook       — pre/post хук агента;
- record_bench      — multi-bench.

Чтение:
- read_records — все файлы метрик (новый путь + легаси <day>/_metrics.jsonl);
- normalize    — приводит легаси-записи к схеме v2;
- summarize    — байты → токены (деление на 4 один раз), вызовы, полнота.

Токены: tokens_est(n) = n // 4. «Кэшированные токены» — это spill-дедуп
(dup_of), а не кэш промптов модели.
"""
import datetime
import json
import uuid
from pathlib import Path

from .. import session as _session
from .. import store
from .. import tokens as _tokens


def tokens_est(n_bytes: int) -> int:
    """Эвристика ``bytes // 4`` — для совместимости с историческими отчётами."""
    return max(0, int(n_bytes) // 4)


def tokens_count(text: str, sha256: str | None = None) -> int:
    """Точный счёт токенов (план 19); без tiktoken — та же эвристика."""
    return _tokens.count(text, sha256)


def tokens_source() -> str:
    return _tokens.source()


def _channel_text(meta) -> tuple[str, str] | None:
    """Текст канала и sha256 spill'а (ключ кэша), если файл читается."""
    if not isinstance(meta, dict) or not meta.get("path"):
        return None
    size = int(meta.get("bytes", 0) or 0)
    if size <= 0 or size > 8_000_000:
        return None
    try:
        raw = Path(meta["path"]).read_bytes()
    except OSError:
        return None
    return raw.decode("utf-8", errors="replace"), str(meta.get("sha256") or "")


def _count_channel(meta) -> int:
    """Токены канала: точно по файлу, иначе ``bytes // 4``."""
    try:
        size = int((meta or {}).get("bytes", 0) or 0)
    except (TypeError, ValueError):
        return 0
    pair = _channel_text(meta)
    if pair is None:
        return tokens_est(size)
    return tokens_count(pair[0], pair[1] or None)


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _enabled(cfg: dict | None) -> bool:
    if not isinstance(cfg, dict):
        return True
    metrics = cfg.get("metrics")
    if not isinstance(metrics, dict):
        return True
    return metrics.get("enabled", True) is not False


def _identity(cfg: dict | None, payload=None) -> dict:
    cfg = cfg if isinstance(cfg, dict) else {}
    ident = cfg.get("_session")
    if not isinstance(ident, dict):
        ident = _session.detect(payload=payload)
    batch_id = cfg.get("_batch_id")
    if not isinstance(batch_id, str) or not batch_id:
        batch_id = "adhoc-" + uuid.uuid4().hex
    return {"batch_id": batch_id, **ident}


def append_metric(record: dict) -> None:
    """Дописать запись в файл метрик дня (молча при ошибке записи)."""
    try:
        path = store.metrics_path()
        rec = dict(record)
        rec.setdefault("ts", _now())
        store.append_private(path, json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _channel_bytes(row: dict, channel: str) -> int:
    meta = row.get(channel)
    if not isinstance(meta, dict):
        return 0
    try:
        return int(meta.get("bytes", 0) or 0)
    except (TypeError, ValueError):
        return 0


def record_row(row: dict, cfg: dict | None = None, source: str = "cmd") -> None:
    """Записать метрику одной позиции (любой путь: cmd/read/dedup/--raw)."""
    if not _enabled(cfg):
        return
    proc = row.get("processing") or {}
    view = row.get("view") if isinstance(row.get("view"), dict) else {}
    errors = row.get("errors") if isinstance(row.get("errors"), dict) else {}
    channels = {name: _channel_bytes(row, name)
                for name in ("stdout", "stderr", "read", "binary")}
    raw_primary = channels["stdout"] or channels["read"]
    view_bytes = int(view.get("bytes", 0) or 0)
    dup_of = None
    for name in ("stdout", "read"):
        meta = row.get(name)
        if isinstance(meta, dict) and meta.get("dup_of"):
            dup_of = meta["dup_of"]
            break
    append_metric({
        "kind": "row",
        "v": 2,
        "id": row.get("id"),
        **_identity(cfg),
        "source": source,
        "plugin": proc.get("plugin"),
        "state": proc.get("state"),
        "status": row.get("status"),
        "exit": row.get("exit"),
        "ms": row.get("ms", 0),
        "bytes": {**channels, "view": view_bytes,
                  "errors_lines": int(errors.get("count", 0) or 0)},
        "dup_of": dup_of,
        "view_based_on": view.get("based_on"),
        # legacy-поля: на них завязаны существующие тесты и аудиты
        "tokens_est": tokens_est(raw_primary),
        "tokens_saved": (max(0, tokens_est(raw_primary) - tokens_est(view_bytes))
                         if view else 0),
        # план 19: точный счёт и источник (tiktoken | heuristic)
        "tokens_count": _count_channel(row.get("stdout") or row.get("read") or {}),
        "tokens_source": tokens_source(),
    })


def record_expand(id_: str, channel: str, bytes_emitted: int,
                  view: bool = False, cfg: dict | None = None,
                  kind: str = "expand") -> None:
    """Записать метрику --expand / --symbols (реально записанные байты)."""
    if not _enabled(cfg):
        return
    append_metric({
        "kind": kind,
        "v": 2,
        "id": id_,
        **_identity(cfg),
        "channel": channel,
        "view": bool(view),
        "bytes_emitted": int(bytes_emitted or 0),
    })


def aggregate(rows: list[dict]) -> dict:
    """_meta.plugins: {name: {count, tokens_est, tokens_count, tokens_saved}}."""
    agg: dict[str, dict] = {}
    for r in rows:
        proc = r.get("processing") or {}
        name = proc.get("plugin") or "generic"
        slot = agg.setdefault(
            name, {"count": 0, "tokens_est": 0, "tokens_saved": 0}
        )
        slot["count"] += 1
        raw = r.get("stdout") or r.get("read") or {}
        view = r.get("view") or {}
        slot["tokens_est"] += tokens_est(int(raw.get("bytes", 0)))
        slot["tokens_count"] = slot.get("tokens_count", 0) + _count_channel(raw)
        if view:
            saved = int(raw.get("bytes", 0)) - int(view.get("bytes", 0))
            slot["tokens_saved"] += tokens_est(max(0, saved))
    return agg


def gain(rows: list[dict], cfg: dict) -> dict:
    """Сводка экономии: {raw_tokens, view_tokens, saved, pct, source, usd?}."""
    raw_tokens = 0
    view_tokens = 0
    for r in rows:
        raw = _count_channel(r.get("stdout") or r.get("read") or {})
        raw += _count_channel(r.get("stderr") or {})
        raw_tokens += raw
        if r.get("view"):
            view_tokens += _count_channel(r["view"])
        else:
            view_tokens += raw  # no view: the original is the effective output
    saved = max(0, raw_tokens - view_tokens)
    out = {
        "raw_tokens": raw_tokens,
        "view_tokens": view_tokens,
        "saved": saved,
        "pct": round(100.0 * saved / raw_tokens, 1) if raw_tokens else 0.0,
        "source": tokens_source(),
    }
    tiers = ((cfg.get("economics") or {}).get("tiers")) or {}
    rate = tiers.get("default")
    if isinstance(rate, (int, float)) and rate > 0:
        out["usd"] = round(saved * float(rate) / 1_000_000, 6)
    return out


def baseline_tokens(row: dict) -> int:
    """Токены сырых каналов строки — цена «вывода без обёртки»."""
    total = 0
    for channel in ("stdout", "stderr", "read", "binary"):
        meta = row.get(channel)
        if isinstance(meta, dict):
            total += _count_channel(meta)
    return total


def emitted_tokens(row: dict) -> int:
    """Токены фактически опубликованной строки (JSON row)."""
    return tokens_count(json.dumps(row, ensure_ascii=False))


def emitted_gain(rows: list[dict], published: list[dict]) -> dict:
    """Честная экономия контекста: baseline − опубликованный JSON.

    `net_saved` может быть отрицательным: обёртка дороже сырого вывода.
    """
    baseline = sum(baseline_tokens(r) for r in rows)
    emitted = sum(emitted_tokens(r) for r in published)
    return {
        "baseline_tokens": baseline,
        "emitted_tokens": emitted,
        "net_saved": baseline - emitted,
    }


def _legacy_baseline(row: dict) -> int:
    """Историческая цена строки: сумма байт каналов, делённая на 4."""
    return tokens_est(sum(_channel_bytes(row, name)
                          for name in ("stdout", "stderr", "read", "binary")))


def _legacy_emitted(row: dict) -> int:
    """Историческая цена публикации: байты JSON-строки, делённые на 4."""
    return tokens_est(len(json.dumps(row, ensure_ascii=False).encode("utf-8")))


def append_emit_metrics(rows: list[dict], published: list[dict],
                        meta_bytes: int = 0, cfg: dict | None = None,
                        emitted_bytes: int | None = None,
                        output_truncated: bool = False) -> None:
    """Записать emit-метрики (kind=emit/batch) в файл метрик дня.

    Legacy-поля (`tokens_*`, `bytes_*`) остаются в старых единицах (bytes//4):
    старые отчёты читаются, новые поля `tokens_count_*` добавлены, не заменены.
    """
    if len(rows) != len(published):
        return
    if not _enabled(cfg):
        return
    ident = _identity(cfg)
    total_baseline = 0      # legacy: bytes // 4
    total_emitted = 0       # legacy: bytes // 4
    count_baseline = 0      # точный счёт (план 19)
    count_emitted = 0
    for full, pub in zip(rows, published):
        baseline = baseline_tokens(full)
        emitted = emitted_tokens(pub)
        legacy_baseline = _legacy_baseline(full)
        legacy_emitted = _legacy_emitted(pub)
        total_baseline += legacy_baseline
        total_emitted += legacy_emitted
        count_baseline += baseline
        count_emitted += emitted
        append_metric({
            "kind": "emit",
            "v": 2,
            **ident,
            "id": full.get("id"),
            "tokens_baseline": legacy_baseline,
            "tokens_emitted": legacy_emitted,
            "net_saved": legacy_baseline - legacy_emitted,
            # план 19: точный счёт (tiktoken | heuristic)
            "tokens_count_baseline": baseline,
            "tokens_count_emitted": emitted,
            "net_saved_count": baseline - emitted,
            "tokens_source": tokens_source(),
        })
    batch_emitted = (total_emitted + tokens_est(int(meta_bytes or 0))
                     if emitted_bytes is None
                     else tokens_est(int(emitted_bytes)))
    append_metric({
        "kind": "batch",
        "v": 2,
        **ident,
        "rows": len(rows),
        "rows_by_source": _rows_by_source(rows),
        "rows_by_state": _rows_by_state(rows),
        "bytes_baseline": total_baseline * 4,
        "bytes_emitted_rows": total_emitted * 4,
        "bytes_emitted": (batch_emitted * 4 if emitted_bytes is None
                          else int(emitted_bytes)),
        # план 19: точный счёт по строкам (без учёта _meta)
        "tokens_count_baseline": count_baseline,
        "tokens_count_emitted_rows": count_emitted,
        "tokens_source": tokens_source(),
        "meta_bytes": int(meta_bytes or 0),
        "output_truncated": bool(output_truncated),
        "tokens_baseline": total_baseline,
        "tokens_emitted": batch_emitted,
        "net_saved": total_baseline - batch_emitted,
    })


def _rows_by_source(rows: list[dict]) -> dict:
    out = {"cmd": 0, "read": 0}
    for row in rows:
        key = "read" if "read" in row and "stdout" not in row else "cmd"
        out[key] += 1
    return out


def _rows_by_state(rows: list[dict]) -> dict:
    out = {"ok": 0, "error": 0, "timeout": 0, "skipped": 0,
           "duplicate": 0, "raw": 0}
    for row in rows:
        status = row.get("status")
        proc = row.get("processing") or {}
        state = proc.get("state")
        if status == "ok":
            out["ok"] += 1
        elif status == "timeout":
            out["timeout"] += 1
        elif status == "skipped":
            out["skipped"] += 1
        else:
            out["error"] += 1
        if state == "skipped_duplicate":
            out["duplicate"] += 1
        elif state == "raw_bypass":
            out["raw"] += 1
    return out


def record_search(stats: dict, rc: int, cfg: dict | None = None) -> None:
    """Записать метрику одного запуска multi-search (stats заполняет search)."""
    if not stats or not _enabled(cfg):
        return
    baseline = int(stats.get("bytes_baseline", 0) or 0)
    emitted = int(stats.get("bytes_emitted", 0) or 0)
    append_metric({
        "kind": "search",
        "v": 2,
        **_identity(cfg),
        "mode": stats.get("mode"),
        "root": stats.get("root"),
        "patterns": int(stats.get("patterns", 0) or 0),
        "files": int(stats.get("files", 0) or 0),
        "matches_total": int(stats.get("matches_total", 0) or 0),
        "matches_shown": int(stats.get("matches_shown", 0) or 0),
        "truncated": bool(stats.get("truncated")),
        "filter": bool(stats.get("filter")),
        "baseline_kind": stats.get("baseline_kind", "reconstructed_grep"),
        "bytes_baseline": baseline,
        "bytes_emitted": emitted,
        "matches_file_bytes": int(stats.get("matches_file_bytes", 0) or 0),
        "overflow_file_bytes": int(stats.get("overflow_file_bytes", 0) or 0),
        "rc": int(rc),
        "tokens_baseline": tokens_est(baseline),
        "tokens_emitted": tokens_est(emitted),
        "net_saved": tokens_est(baseline) - tokens_est(emitted),
        "tokens_count_emitted": _exact_emitted(stats, emitted),
        "tokens_source": tokens_source(),
    })


def _exact_emitted(stats: dict | None, emitted_bytes: int) -> int:
    """Точный счёт опубликованного текста, если emit его посчитал."""
    value = (stats or {}).get("tokens_emitted")
    return int(value) if isinstance(value, int) else tokens_est(emitted_bytes)


def record_hook(event: str, cfg: dict | None = None, payload=None,
                bytes_baseline: int = 0, bytes_emitted: int = 0,
                plugin: str | None = None, state: str | None = None,
                status: str | None = None, exit_code=None,
                view: bool = False, deny_reason: str | None = None,
                tokens_count_baseline: int | None = None,
                tokens_count_emitted: int | None = None) -> None:
    """Записать метрику хука агента (pre: причина отказа; post: вывод)."""
    if not _enabled(cfg):
        return
    baseline = int(bytes_baseline or 0)
    emitted = int(bytes_emitted or 0)
    exact_baseline = (tokens_count_baseline if isinstance(tokens_count_baseline, int)
                      else tokens_est(baseline))
    exact_emitted = (tokens_count_emitted if isinstance(tokens_count_emitted, int)
                     else tokens_est(emitted))
    append_metric({
        "kind": "hook",
        "v": 2,
        **_identity(cfg, payload),
        "event": event,
        "plugin": plugin,
        "state": state,
        "status": status,
        "exit": exit_code,
        "view": bool(view),
        "deny_reason": deny_reason,
        "bytes_baseline": baseline,
        "bytes_emitted": emitted,
        "tokens_baseline": tokens_est(baseline),
        "tokens_emitted": tokens_est(emitted),
        "net_saved": tokens_est(baseline) - tokens_est(emitted),
        "tokens_count_baseline": exact_baseline,
        "tokens_count_emitted": exact_emitted,
        "net_saved_count": exact_baseline - exact_emitted,
        "tokens_source": tokens_source(),
    })


def record_bench(mode: str, report: dict, emitted_bytes: int,
                 cfg: dict | None = None,
                 emitted_tokens: int | None = None) -> None:
    """Записать метрику запуска multi-bench (tasks или --ab)."""
    if not _enabled(cfg) or not isinstance(report, dict):
        return
    baseline = int(report.get("tokens_raw", 0) or 0) * 4
    emitted = int(emitted_bytes or 0)
    exact_emitted = (int(emitted_tokens) if isinstance(emitted_tokens, int)
                     else tokens_est(emitted))
    append_metric({
        "kind": "bench",
        "v": 2,
        **_identity(cfg),
        "mode": mode,
        "tasks": int(report.get("tasks", 0) or 0),
        "runs": int(report.get("runs", 1) or 1),
        "trials": int(report.get("trials", report.get("tasks", 0)) or 0),
        "passed": int(report.get("passed", 0) or 0),
        "tool_calls": int(report.get("tool_calls", 0) or 0),
        "tokens_raw": int(report.get("tokens_raw", 0) or 0),
        "tokens_used": int(report.get("tokens_used", 0) or 0),
        "bytes_baseline": baseline,
        "bytes_emitted": emitted,
        "net_saved": tokens_est(baseline) - tokens_est(emitted),
        "tokens_count_emitted": exact_emitted,
        "tokens_source": tokens_source(),
    })


# ---------- чтение ----------

def _iter_metric_files(root: Path | None = None):
    base = root or store._root()
    new = base / "_metrics"
    if new.is_dir():
        for path in sorted(new.glob("*.jsonl")):
            yield path, path.stem
    for path in sorted(base.glob("*/_metrics.jsonl")):
        yield path, path.parent.name


def read_records(days: list[str] | None = None,
                 root: Path | None = None) -> tuple[list[dict], dict]:
    """Прочитать записи метрик. Возвращает (records, stats)."""
    records: list[dict] = []
    unparsable = 0
    files = 0
    for path, day in _iter_metric_files(root):
        if days is not None and day not in days:
            continue
        files += 1
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            unparsable += 1
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                unparsable += 1
                continue
            if not isinstance(value, dict):
                unparsable += 1
                continue
            value.setdefault("day", day)
            records.append(value)
    return records, {"files": files, "unparsable_lines": unparsable}


def normalize(record: dict) -> dict:
    """Привести запись (в т.ч. легаси без kind/bytes) к схеме v2."""
    out = dict(record)
    out.setdefault("kind", "row")
    out.setdefault("batch_id", None)
    if out["kind"] == "row" and not isinstance(out.get("bytes"), dict):
        raw = int(out.get("tokens_est", 0) or 0) * 4
        saved = int(out.get("tokens_saved", 0) or 0) * 4
        out["bytes"] = {"stdout": raw, "stderr": 0, "read": 0, "binary": 0,
                        "view": max(0, raw - saved) if saved else 0}
    for key, legacy in (("bytes_baseline", "tokens_baseline"),
                        ("bytes_emitted", "tokens_emitted")):
        if not isinstance(out.get(key), int) and isinstance(out.get(legacy), int):
            out[key] = out[legacy] * 4
    return out


def _b(record: dict, key: str) -> int:
    value = record.get(key)
    return int(value) if isinstance(value, int) else 0


def summarize(records: list[dict], stats: dict | None = None) -> dict:
    """Сводка: токены (из байт), вызовы, разбивка по источникам, полнота."""
    norm = [normalize(r) for r in records]
    by_kind: dict[str, list[dict]] = {}
    for rec in norm:
        by_kind.setdefault(rec["kind"], []).append(rec)

    baseline_bytes = 0
    emitted_bytes = 0
    for kind in ("batch", "search", "hook", "bench"):
        for rec in by_kind.get(kind, []):
            baseline_bytes += _b(rec, "bytes_baseline")
            emitted_bytes += _b(rec, "bytes_emitted")

    rows = by_kind.get("row", [])
    view_saved_bytes = 0
    cached_bytes = 0
    for rec in rows:
        channels = rec.get("bytes") or {}
        raw = int(channels.get("stdout", 0) or 0) + int(channels.get("read", 0) or 0)
        view = int(channels.get("view", 0) or 0)
        if view:
            view_saved_bytes += max(0, raw - view)
        if rec.get("dup_of"):
            cached_bytes += raw

    negative_bytes = 0
    rows_negative = 0
    for rec in by_kind.get("emit", []):
        net = _b(rec, "bytes_baseline") - _b(rec, "bytes_emitted")
        if net < 0:
            rows_negative += 1
            negative_bytes += -net

    calls_baseline = sum(_b(rec, "rows") for rec in by_kind.get("batch", []))
    for kind in ("search", "hook", "bench"):
        calls_baseline += len(by_kind.get(kind, []))
    calls_actual = (len(by_kind.get("batch", []))
                    + len(by_kind.get("expand", []))
                    + len(by_kind.get("symbols", []))
                    + len(by_kind.get("search", []))
                    + len(by_kind.get("hook", []))
                    + len(by_kind.get("bench", [])))

    expected: dict[str, int] = {}
    for rec in by_kind.get("batch", []):
        bid = rec.get("batch_id")
        if isinstance(bid, str) and bid:
            expected[bid] = expected.get(bid, 0) + _b(rec, "rows")
    actual: dict[str, int] = {}
    for rec in rows:
        bid = rec.get("batch_id")
        if isinstance(bid, str) and bid:
            actual[bid] = actual.get(bid, 0) + 1
    missing_rows = sum(max(0, count - actual.get(bid, 0))
                       for bid, count in expected.items())

    stats = stats or {}
    completeness = {
        "missing_rows": missing_rows,
        "unparsable_lines": int(stats.get("unparsable_lines", 0) or 0),
        "legacy_records": sum(1 for r in records if "v" not in r),
        "files": int(stats.get("files", 0) or 0),
    }
    completeness["partial"] = bool(
        completeness["missing_rows"] or completeness["unparsable_lines"])

    net_bytes = baseline_bytes - emitted_bytes

    # план 19: точный счёт есть только в записях, где текст был доступен;
    # в старых отчётах этих полей нет — тогда counts остаются 0 (см. флаг).
    count_baseline = 0
    count_emitted = 0
    exact_records = 0
    sources: set[str] = set()
    for rec in norm:
        source = rec.get("tokens_source")
        if isinstance(source, str) and source:
            sources.add(source)
        if isinstance(rec.get("tokens_count_baseline"), int):
            exact_records += 1
            count_baseline += int(rec["tokens_count_baseline"])
        if isinstance(rec.get("tokens_count_emitted"), int):
            count_emitted += int(rec["tokens_count_emitted"])
    return {
        # план 19: точные токены (tiktoken) рядом с историческими bytes//4
        "tokens_count_baseline": count_baseline,
        "tokens_count_emitted": count_emitted,
        "net_saved_count": count_baseline - count_emitted,
        "tokens_exact_records": exact_records,
        "tokens_source": _source_summary(sources),
        "sources": sorted(by_kind),
        "records": len(norm),
        "batches": len(by_kind.get("batch", [])),
        "rows": len(rows),
        "expands": len(by_kind.get("expand", [])) + len(by_kind.get("symbols", [])),
        "searches": len(by_kind.get("search", [])),
        "hooks": len(by_kind.get("hook", [])),
        "bench_runs": len(by_kind.get("bench", [])),
        "calls_baseline": calls_baseline,
        "calls_actual": calls_actual,
        "calls_saved": calls_baseline - calls_actual,
        "bytes_baseline": baseline_bytes,
        "bytes_emitted": emitted_bytes,
        "tokens_baseline": tokens_est(baseline_bytes),
        "tokens_emitted": tokens_est(emitted_bytes),
        "net_saved": tokens_est(baseline_bytes) - tokens_est(emitted_bytes),
        "net_saved_pct": (round(100.0 * net_bytes / baseline_bytes, 1)
                          if baseline_bytes else 0.0),
        "tokens_view_saved": tokens_est(view_saved_bytes),
        "tokens_cached": tokens_est(cached_bytes),
        "tokens_wasted": tokens_est(negative_bytes),
        "rows_negative": rows_negative,
        "completeness": completeness,
    }


def _source_summary(sources: set[str]) -> str:
    """Источники счёта в наборе записей: один, «mixed» или пусто."""
    if not sources:
        return ""
    if len(sources) == 1:
        return next(iter(sources))
    return "mixed"


def group_by(records: list[dict], key: str) -> dict:
    """Сгруппировать сводки по полю записи (plugin/state/batch/session/…)."""
    buckets: dict[str, list[dict]] = {}
    for rec in records:
        norm = normalize(rec)
        if key == "source":
            value = norm.get("source") or norm.get("kind")
        else:
            value = norm.get(key)
        buckets.setdefault(str(value), []).append(norm)
    return {name: summarize(items) for name, items in sorted(buckets.items())}
