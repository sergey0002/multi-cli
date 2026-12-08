"""_metrics.py — агрегаты плагинов и метрики экономии.

- append_metric: JSON-Lines в <day>/_metrics.jsonl (без содержимого вывода)
- aggregate: _meta.plugins из rows
- gain: tokens_est (bytes/4) по каналам, экономия vs view, опц. $ по tiers
"""
import datetime
import json
from pathlib import Path

from .. import store


def tokens_est(n_bytes: int) -> int:
    return max(0, int(n_bytes) // 4)


def append_metric(record: dict) -> None:
    """Дописать запись в _metrics.jsonl (молча при ошибке записи)."""
    try:
        path = store.day_dir() / "_metrics.jsonl"
        rec = dict(record)
        rec.setdefault(
            "ts",
            datetime.datetime.now(datetime.timezone.utc).isoformat(),
        )
        store.append_private(path, json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def aggregate(rows: list[dict]) -> dict:
    """_meta.plugins: {name: {count, tokens_est, tokens_saved}}."""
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
        if view:
            saved = int(raw.get("bytes", 0)) - int(view.get("bytes", 0))
            slot["tokens_saved"] += tokens_est(max(0, saved))
    return agg


def gain(rows: list[dict], cfg: dict) -> dict:
    """Сводка экономии: {raw_tokens, view_tokens, saved, pct, usd?}."""
    raw_tokens = 0
    view_tokens = 0
    for r in rows:
        raw = tokens_est(int((r.get("stdout") or r.get("read") or {}).get("bytes", 0)))
        raw += tokens_est(int((r.get("stderr") or {}).get("bytes", 0)))
        raw_tokens += raw
        if r.get("view"):
            view_tokens += tokens_est(int(r["view"].get("bytes", 0)))
        else:
            view_tokens += raw  # no view: the original is the effective output
    saved = max(0, raw_tokens - view_tokens)
    out = {
        "raw_tokens": raw_tokens,
        "view_tokens": view_tokens,
        "saved": saved,
        "pct": round(100.0 * saved / raw_tokens, 1) if raw_tokens else 0.0,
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
            total += tokens_est(int(meta.get("bytes", 0)))
    return total


def emitted_tokens(row: dict) -> int:
    """Токены фактически опубликованной строки (JSON row)."""
    return tokens_est(len(json.dumps(row, ensure_ascii=False)))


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


def append_emit_metrics(rows: list[dict], published: list[dict],
                        meta_bytes: int = 0) -> None:
    """Записать emit-метрики (kind=emit/batch) в _metrics.jsonl."""
    if len(rows) != len(published):
        return
    total_baseline = 0
    total_emitted = 0
    for full, pub in zip(rows, published):
        baseline = baseline_tokens(full)
        emitted = emitted_tokens(pub)
        total_baseline += baseline
        total_emitted += emitted
        append_metric({
            "kind": "emit",
            "id": full.get("id"),
            "tokens_baseline": baseline,
            "tokens_emitted": emitted,
            "net_saved": baseline - emitted,
        })
    batch_emitted = total_emitted + tokens_est(int(meta_bytes or 0))
    append_metric({
        "kind": "batch",
        "rows": len(rows),
        "tokens_baseline": total_baseline,
        "tokens_emitted": batch_emitted,
        "net_saved": total_baseline - batch_emitted,
    })
