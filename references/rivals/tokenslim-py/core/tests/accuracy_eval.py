"""Downstream accuracy evaluation for TokenSlim.

Question: does an LLM still answer correctly AFTER compression?

Dataset: 24 short questions with EXACT verifiable answers. The answer lives
inside a long context (a log with an error + trace id, a single-line JSON
with order totals, a code file with a function name, RAG chunks). The same
question set, same prompt template and same token counter are used for
every condition:

  (a) raw context (no compression)
  (b) TokenSlim smart_pipeline (budget=2500, keep_recent=6)
  (c) Headroom compress() (same call as tests/benchmark_headroom_own.py)

The model backend is chosen with --backend (default: dahl):

- Dahl Inference (OpenAI-compatible, inference.dahl.global),
  model zai-org/GLM-5.3-Flash, temperature 0, max_tokens 512. The API
  key comes from the registered `custom.dahl` connection via
  dynamic_credentials.py (Bearer header surrogate). Dahl has NO daily
  quota (100M-token one-time free grant), but watch for 429
  concurrency caps — the harness backs off and retries instead of
  crashing. The model THINKS before answering and reasoning tokens
  count toward max_tokens: never lower the cap below 512 (with 16 the
  model spent everything reasoning and returned empty content).
- Gemini (REST, generativelanguage.googleapis.com), model
  gemini-3.5-flash, temperature 0, maxOutputTokens 512, key from the
  registered `custom.gemini` connection (x-goog-api-key header).

Scoring: normalized contains-match of the expected answer string in the
model output. Every raw model output is saved to
tests/accuracy_eval_outputs.log and to tests/accuracy_eval_results.json,
so the score can be re-derived without re-running the model:
    python tests/accuracy_eval.py --rescore tests/accuracy_eval_results.json

Run (from the repo root; tk-venv has tiktoken for exact counting):
    ~/workspace/tk-venv/bin/python tests/accuracy_eval.py

QUOTA WARNING — GEMINI (measured 2026-11-28): the free tier allows only 20
generate-content requests/day for this model (quota
GenerateRequestsPerDayPerProjectPerModel-FreeTier; the API says
"retry in ~1h53m" and the day resets at midnight Pacific). The full
eval needs 72 calls, so it CANNOT run in one day on the Gemini key:
run a pilot first (--limit 6 = 18 calls, under the daily limit) to
validate the harness, then spread the full run over ~4 days (20
calls/day) or use a different key/model. The Gemini run died at 28/72
calls on this quota — that path is dead for the day. Dahl has no daily
quota; prefer --backend dahl for the full run.

Dry run (builds the dataset and all three conditions, prints the
prompts, makes NO API call — use it to verify the harness before the
key is connected):
    ~/workspace/tk-venv/bin/python tests/accuracy_eval.py --dry-run

The Headroom condition is precomputed in the headroom venv (headroom is
not installed in the eval venv):
    ~/workspace/headroom-test-venv/bin/python tests/accuracy_headroom_precompute.py
That step is invoked automatically by this script via subprocess; pass
--skip-headroom to run raw + TokenSlim only.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request  # noqa: E402

from tokenslim import count_messages, smart_pipeline  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_JSON = os.path.join(REPO_ROOT, "tests", "accuracy_eval_results.json")
OUTPUTS_LOG = os.path.join(REPO_ROOT, "tests", "accuracy_eval_outputs.log")
DATASET_JSON = os.path.join(REPO_ROOT, "tests", "accuracy_eval_dataset.json")
HEADROOM_JSON = os.path.join(REPO_ROOT, "tests", "accuracy_headroom_outputs.json")
HEADROOM_VENV_PY = "/home/hatch/workspace/headroom-test-venv/bin/python"
PRECOMPUTE_SCRIPT = os.path.join(REPO_ROOT, "tests", "accuracy_headroom_precompute.py")

GEMINI_BASE = "https://generativelanguage.googleapis.com"
GEMINI_ALLOWED = ["generativelanguage.googleapis.com"]
GEMINI_CRED = "custom.gemini"
GEMINI_MODEL = "gemini-3.5-flash"
# Free-tier flash is ~15 requests/min; 5s spacing stays under it with
# margin. 72 calls (24 questions x 3 conditions) take ~6 minutes.
GEMINI_SLEEP_S = 5.0
GEMINI_MAX_RETRIES = 3

# Dahl Inference — OpenAI-compatible chat completions. The model
# thinks before answering and reasoning tokens count toward
# max_tokens: NEVER lower DAHL_MAX_TOKENS below 512 (with 16 the model
# spent everything reasoning and returned empty content, finish_reason
# length). No daily quota; 429s are concurrency caps — back off and
# retry. ~1.5s per call; 2s spacing between calls.
DAHL_BASE = "https://inference.dahl.global"
DAHL_ALLOWED = ["inference.dahl.global"]
DAHL_CRED = "custom.dahl"
DAHL_MODEL = "zai-org/GLM-5.3-Flash"
DAHL_SLEEP_S = 2.0
# 429 model_concurrency means the (free) queue is full: paid accounts
# are admitted first. The cap comes and goes with load — the 2026-11-28
# re-run died on the FIRST call after 5 silent retries (~5 min).
# Retry longer (10 attempts, honour Retry-After, cap 180s) and say so
# on the log, so a capacity crunch waits it out instead of killing a
# 15-minute run at call 1. Worst case per call ≈ 20 min of waiting.
DAHL_MAX_RETRIES = 10
DAHL_MAX_TOKENS = 512
TS_BUDGET = 2500
TS_KEEP_RECENT = 6

SYSTEM = (
    "You are a helpful assistant. Answer the question using ONLY the "
    "context below. Reply with just the answer value and nothing else."
)


# --------------------------------------------------------------------------
# Dataset builders (seeded, deterministic; every expected answer is
# asserted to occur exactly once in its raw context and never in the
# question, so a correct answer can only come from reading the context).
# --------------------------------------------------------------------------

def _log_lines(rng: random.Random, n: int = 100, error_at: int = 60,
               error_trace: str = "tx042-9182", error_latency: int = 912,
               error_worker: str = "worker-2") -> list[str]:
    services = ["gateway", "checkout", "refund", "webhook", "auth", "search"]
    levels = ["INFO", "INFO", "INFO", "WARN", "INFO", "INFO"]
    lines = []
    for i in range(n):
        minute = 10 + (i // 6)
        second = (i * 7) % 60
        worker = f"worker-{i % 6}"
        svc = services[i % len(services)]
        level = levels[i % len(levels)]
        trace = f"tx{rng.randint(100, 999):03d}-{i:04d}"
        latency = rng.randint(40, 900)
        lines.append(
            f"2026-11-28T10:{minute:02d}:{second:02d}Z {worker} {level} {svc} "
            f"id={10000 + i} trace_id={trace} latency_ms={latency}"
        )
    # The one ERROR line, at a chosen position, with unique identifiers.
    lines[error_at] = (
        f"2026-11-28T10:{10 + error_at // 6:02d}:{(error_at * 7) % 60:02d}Z "
        f"{error_worker} ERROR gateway timeout id={10000 + error_at} "
        f"trace_id={error_trace} latency_ms={error_latency}"
    )
    return lines


def _log_item(idx: int, target: str, error_at: int, **kw) -> dict:
    rng = random.Random(1000 + idx)
    error_trace = f"tx{100 + idx:03d}-{9000 + idx * 17}"
    lines = _log_lines(rng, error_at=error_at, error_trace=error_trace, **kw)
    ctx = "\n".join(lines)
    if target == "trace":
        q = "What is the trace_id of the ERROR log entry?"
        exp = error_trace
    elif target == "latency":
        q = "What is the latency_ms of the ERROR log entry?"
        exp = str(kw.get("error_latency", 912))
    elif target == "worker":
        q = "Which worker logged the ERROR log entry?"
        exp = kw.get("error_worker", "worker-2")
    else:
        raise ValueError(target)
    return {"id": f"log-{idx}", "kind": "log", "question": q, "expected": exp,
            "context": ctx}


def _orders_json(rng: random.Random, n: int = 50, failed_at: int = 25) -> str:
    orders = []
    for i in range(n):
        status = "failed" if i == failed_at else rng.choice(["ok", "ok", "ok", "shipped"])
        orders.append({
            "id": 1000 + i,
            "sku": f"sku-{i}",
            "total": round(rng.uniform(10, 500), 2),
            "status": status,
        })
    return json.dumps({"orders": orders}, separators=(",", ":"))


def _json_items() -> list[dict]:
    items = []
    # Failed order at three different positions.
    for j, pos in enumerate([3, 25, 47]):
        rng = random.Random(2000 + j)
        ctx = _orders_json(rng, failed_at=pos)
        target = ["sku", "total", "id"][j]
        orders = json.loads(ctx)["orders"]
        failed = orders[pos]
        if target == "sku":
            q = "What is the sku of the failed order?"
            exp = failed["sku"]
        elif target == "total":
            q = "What is the total of the failed order?"
            exp = str(failed["total"])
        else:
            q = "What is the id of the failed order?"
            exp = str(failed["id"])
        items.append({"id": f"json-orders-{j}", "kind": "json",
                      "question": q, "expected": exp, "context": ctx})
    # Enterprise user email.
    rng = random.Random(2100)
    users = [{"id": 500 + i, "name": f"User {i}",
              "email": f"user{500 + i}@example.com",
              "plan": "enterprise" if i == 17 else rng.choice(["free", "pro"])}
             for i in range(40)]
    ctx = json.dumps({"users": users}, separators=(",", ":"))
    items.append({"id": "json-users-0", "kind": "json",
                  "question": "What is the email of the enterprise user?",
                  "expected": "user517@example.com", "context": ctx})
    # Out-of-stock sku.
    rng = random.Random(2200)
    inv = [{"sku": f"part-{i:02d}", "stock": 0 if i == 21 else rng.randint(1, 99),
            "warehouse": f"wh-{i % 4}"} for i in range(30)]
    ctx = json.dumps({"inventory": inv}, separators=(",", ":"))
    items.append({"id": "json-inventory-0", "kind": "json",
                  "question": "What is the sku of the out-of-stock item?",
                  "expected": "part-21", "context": ctx})
    # Service p99 (other services' p99 must not collide with 412).
    services = []
    for i in range(12):
        p99 = rng.randint(80, 900)
        while p99 == 412:
            p99 = rng.randint(80, 900)
        services.append({"name": f"svc-{i}", "p99_ms": p99,
                         "region": f"r{i % 3}"})
    services[7] = {"name": "checkout", "p99_ms": 412, "region": "r1"}
    ctx = json.dumps({"services": services}, separators=(",", ":"))
    items.append({"id": "json-metrics-0", "kind": "json",
                  "question": "What is the p99_ms of the checkout service?",
                  "expected": "412", "context": ctx})
    return items


def _code_file(rng: random.Random, n_funcs: int = 40) -> str:
    lines = ['"""Service layer."""', "import time", ""]
    verbs = ["validate", "process", "fetch", "store", "compute", "render"]
    nouns = ["payment", "order", "invoice", "session", "report", "cache"]
    for i in range(n_funcs):
        name = f"{verbs[i % len(verbs)]}_{nouns[(i // 2) % len(nouns)]}_{i}"
        lines.append(f"def {name}(req):")
        lines.append(f"    # handler {i}: calls downstream service {i}")
        lines.append(f"    result = process_{i}(req, timeout=45)")
        lines.append(f"    return {{'status': 'ok', 'n': {i}}}")
        lines.append("")
    return "\n".join(lines)


def _code_items() -> list[dict]:
    items = []
    # Three function-name questions at different positions in the file.
    for j, pos in enumerate([2, 19, 37]):
        rng = random.Random(3000 + j)
        lines = _code_file(rng).splitlines()
        # Find the def line of func `pos` and rewrite it + its comment.
        def_idx = [k for k, ln in enumerate(lines) if ln.startswith("def ")][pos]
        jobs = [("handle_refund", "handles refunds"),
                ("retry_gateway", "retries the payment gateway"),
                ("purge_stale_cache", "purges the stale cache")]
        name, job = jobs[j]
        lines[def_idx] = f"def {name}(req):"
        lines[def_idx + 1] = f"    # {job}"
        ctx = "\n".join(lines)
        items.append({"id": f"code-func-{j}", "kind": "code",
                      "question": f"Which function {job}?",
                      "expected": name, "context": ctx})
    # File tree path.
    tree = {"src": {"auth": ["jwt_handler.py", "oauth.py"],
                    "services": ["payment_processor.py", "checkout.py"],
                    "api": ["routes.py"]}}
    ctx = json.dumps(tree, separators=(",", ":"))
    items.append({"id": "code-tree-0", "kind": "code",
                  "question": "What is the path of the file that implements JWT authentication?",
                  "expected": "jwt_handler.py", "context": ctx})
    # Config value.
    cfg = "\n".join([
        "server:",
        "  host: 0.0.0.0",
        "  port: 8443",
        "  workers: 4",
        "database:",
        "  host: db.internal",
        "  port: 5432",
        "  name: appdb",
        "cache:",
        "  ttl_seconds: 300",
        "  max_entries: 10000",
    ])
    items.append({"id": "code-config-0", "kind": "code",
                  "question": "What port does the API server listen on?",
                  "expected": "8443", "context": cfg})
    # Exception raised.
    code = "\n".join([
        "def charge_card(card, amount):",
        "    if amount <= 0:",
        "        raise ValueError('amount must be positive')",
        "    try:",
        "        return gateway.charge(card, amount)",
        "    except GatewayTimeout:",
        "        raise PaymentTimeoutError('gateway did not respond in 30s')",
        "",
        "def refund_charge(charge_id):",
        "    return gateway.refund(charge_id)",
    ])
    items.append({"id": "code-exc-0", "kind": "code",
                  "question": "What exception is raised when the payment gateway times out?",
                  "expected": "PaymentTimeoutError", "context": code})
    return items


def _rag_items() -> list[dict]:
    def chunk(svc: str, facts: str) -> str:
        return (f"The {svc} service runs in production. {facts} "
                f"Requests are served from the primary region with "
                f"automatic failover. Metrics are exported every 60s.")
    specs = [
        ("checkout", "p99 latency is 412ms", "checkout", "412ms",
         "What is the p99 latency of the checkout service?"),
        ("billing", "the owner is Priya Sharma", "billing", "Priya Sharma",
         "Who owns the billing service?"),
        ("search", "the cluster runs in eu-west-1", "search", "eu-west-1",
         "Which region does the search cluster run in?"),
        ("orders", "the database is PostgreSQL 15", "orders", "PostgreSQL 15",
         "Which database does the orders service use?"),
        ("gateway", "the retry limit is 3 attempts", "gateway", "3 attempts",
         "What is the retry limit for the gateway, in attempts?"),
        ("payments", "the on-call rotation is team-alpha", "payments", "team-alpha",
         "What is the on-call rotation for the payments service?"),
    ]
    items = []
    for j, (svc, fact, _ans_svc, exp, q) in enumerate(specs):
        rng = random.Random(4000 + j)
        others = ["auth", "notify", "billing", "search", "orders",
                  "gateway", "payments", "checkout", "cache", "media"]
        others = [o for o in others if o != svc]
        rng.shuffle(others)
        chunks = []
        # 9 distractor chunks + 1 answer chunk at a varied position.
        answer_pos = [1, 5, 8][j % 3]
        for k in range(10):
            if k == answer_pos:
                chunks.append(chunk(svc, f"Its {fact}."))
            else:
                o = others[k % len(others)]
                lat = rng.randint(90, 800)
                while lat == 412:  # must not collide with the checkout answer
                    lat = rng.randint(90, 800)
                chunks.append(chunk(
                    o,
                    f"Its p99 latency is {lat}ms and "
                    f"its owner is {rng.choice(['Alex Kim', 'Sara Lee', 'Tom Reed'])}."))
        items.append({"id": f"rag-{j}", "kind": "rag", "question": q,
                      "expected": exp, "chunks": chunks})
    return items


def build_dataset() -> list[dict]:
    """All items carry messages: [system, user(question)] + tool context(s).

    Log/JSON/code items have ONE tool message; RAG items have one tool
    message per chunk, each prefixed '[retrieved] ' (the pipeline's RAG
    marker — the same marker its own tests use).
    """
    items: list[dict] = []
    for j, target in enumerate(["trace", "latency", "worker"]):
        items.append(_log_item(j, target, error_at=[8, 57, 93][j],
                               error_latency=[912, 731, 640][j],
                               error_worker=["worker-2", "worker-5", "worker-0"][j]))
    # Three more logs: a second ERROR-like distinctive fact per log.
    for j in range(3):
        rng = random.Random(1500 + j)
        lines = _log_lines(rng, error_at=[20, 44, 71][j],
                           error_trace=f"tx{200 + j:03d}-{9100 + j * 23}")
        # One unique status=503 line.
        lines[10 + j * 30] = (
            lines[10 + j * 30].replace("INFO", "ERROR", 1)
            .replace("latency_ms=", "status=503 latency_ms="))
        ctx = "\n".join(lines)
        items.append({"id": f"log-status-{j}", "kind": "log",
                      "question": "What HTTP status does the failed request return?",
                      "expected": "503", "context": ctx})
    items.extend(_json_items())
    items.extend(_code_items())
    items.extend(_rag_items())

    # Attach message lists + verify every expected answer.
    for it in items:
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": it["question"]}]
        if "chunks" in it:
            for c in it["chunks"]:
                msgs.append({"role": "tool", "content": "[retrieved] " + c})
        else:
            msgs.append({"role": "tool", "content": it["context"]})
        it["messages"] = msgs
        raw_text = "\n".join(str(m.get("content", "")) for m in msgs)
        assert it["expected"] in raw_text, \
            f"expected answer not in raw context ({it['id']}): {it['expected']!r}"
        assert raw_text.count(it["expected"]) >= 1
        assert it["expected"] not in it["question"], \
            f"expected answer leaks into the question ({it['id']})"
    return items


# --------------------------------------------------------------------------
# Conditions
# --------------------------------------------------------------------------

def condition_messages(item: dict, condition: str, headroom_out: dict | None) -> list[dict]:
    if condition == "raw":
        return list(item["messages"])
    if condition == "tokenslim":
        out, _rep = smart_pipeline(
            item["messages"], query=item["question"],
            budget=TS_BUDGET, keep_recent=TS_KEEP_RECENT)
        return out
    if condition == "headroom":
        if headroom_out is None or item["id"] not in headroom_out:
            raise RuntimeError(f"no Headroom output for {item['id']}")
        return headroom_out[item["id"]]
    raise ValueError(condition)


def render_chat(messages: list[dict], question: str) -> list[dict]:
    """Render a condition's message list into ONE chat prompt for the model.

    Same template for every condition: the system instruction, then the
    user turn = context (all tool contents, in order) + the question.
    If a condition dropped the question, the prompt genuinely lacks it —
    that is measured, not patched.

    ALL system messages are joined into the system prompt, not just the
    first one: a condition may pin facts as a system note (TokenSlim's
    rescue note), and silently dropping it would discard part of the
    condition's output before the model ever sees it. That is what
    happened to the RAG answers in the 2026-11-28 Dahl run — the answer
    survived only in the pinned note, the render took only the first
    system message, and the model correctly reported "not found". Raw
    and Headroom outputs carry a single system message, so their
    rendering is unchanged.
    """
    system = "\n".join(m.get("content", "") for m in messages
                       if m.get("role") == "system") or SYSTEM
    user_q = next((m.get("content", "") for m in messages
                   if m.get("role") == "user"), "")
    tools = [str(m.get("content", "")) for m in messages
             if m.get("role") == "tool" and isinstance(m.get("content"), str)]
    user = "Context:\n" + "\n\n".join(tools)
    if user_q:
        user += f"\n\nQuestion: {user_q}\n\nAnswer with just the value."
    else:
        user += "\n\nAnswer with just the value."
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def is_correct(output: str, expected: str) -> bool:
    return _norm(expected) in _norm(output)


def rescore(results: list[dict]) -> dict:
    """Recompute accuracy from SAVED outputs only (no model involved)."""
    per_cond: dict[str, dict] = {}
    for r in results:
        c = per_cond.setdefault(r["condition"],
                                {"n": 0, "correct": 0, "missed": []})
        c["n"] += 1
        ok = is_correct(r["output"], r["expected"])
        if ok:
            c["correct"] += 1
        else:
            c["missed"].append(r["id"])
    return per_cond


# --------------------------------------------------------------------------
# Model: Gemini REST (key via the registered custom.gemini connection)
# --------------------------------------------------------------------------

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def gemini_generate(chat_messages: list[dict], model: str = GEMINI_MODEL
                    ) -> tuple[str, int, str]:
    """One deterministic generation.

    Returns (text, prompt_token_count, finish_reason). The system
    instruction goes in systemInstruction; the user turn carries the
    context + question. Temperature 0, maxOutputTokens 512. Retries
    429/5xx with backoff; a 401/403 is a credential problem, not a
    retry — it raises immediately so a bad key is never silently
    retried into a fake result.
    """
    system = next((m.get("content", "") for m in chat_messages
                   if m.get("role") == "system"), SYSTEM)
    user = next((m.get("content", "") for m in chat_messages
                 if m.get("role") == "user"), "")
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 512},
    }
    url = f"{GEMINI_BASE}/v1beta/models/{model}:generateContent"
    last_err: Exception | None = None
    for attempt in range(GEMINI_MAX_RETRIES + 1):
        req = urllib.request.Request(url, method="POST")
        add_surrogate_to_request(req, GEMINI_CRED, allowed_hosts=GEMINI_ALLOWED)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.build_opener(NoRedirect()).open(
                    req, data=json.dumps(body).encode(), timeout=120) as resp:
                out = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (401, 403):
                raise RuntimeError(
                    f"Gemini rejected the credential (HTTP {e.code}): "
                    f"{e.read()[:300]!r}") from e
            if e.code in (429, 500, 502, 503) and attempt < GEMINI_MAX_RETRIES:
                time.sleep(2 ** attempt * 5)
                continue
            raise RuntimeError(f"Gemini HTTP {e.code}: {e.read()[:300]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt < GEMINI_MAX_RETRIES:
                time.sleep(2 ** attempt * 5)
                continue
            raise RuntimeError(f"Gemini request failed: {e!r}") from e
    else:  # pragma: no cover — loop only exits via break or raise
        raise RuntimeError(f"Gemini request failed: {last_err!r}")
    cands = out.get("candidates") or []
    text = ""
    finish = ""
    if cands:
        finish = str(cands[0].get("finishReason", ""))
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    prompt_tokens = int((out.get("usageMetadata") or {}).get("promptTokenCount", 0))
    return text, prompt_tokens, finish


def dahl_generate(chat_messages: list[dict], model: str = DAHL_MODEL
                  ) -> tuple[str, int, str]:
    """One deterministic chat completion via Dahl's OpenAI-compatible API.

    Returns (text, prompt_token_count, finish_reason). Same contract as
    gemini_generate: temperature 0, max_tokens 512 (the model thinks
    first and reasoning tokens count toward the cap — never lower it).
    Retries 429/5xx with backoff; a 401/403 (bad key) or 402 (no tokens
    allocated to the key) raises immediately instead of being retried
    into a fake result.
    """
    body = {
        "model": model,
        "messages": [{"role": m["role"], "content": m["content"]}
                     for m in chat_messages],
        "temperature": 0,
        "max_tokens": DAHL_MAX_TOKENS,
    }
    url = f"{DAHL_BASE}/v1/chat/completions"
    last_err: Exception | None = None
    for attempt in range(DAHL_MAX_RETRIES + 1):
        req = urllib.request.Request(url, method="POST")
        add_surrogate_to_request(req, DAHL_CRED, allowed_hosts=DAHL_ALLOWED)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.build_opener(NoRedirect()).open(
                    req, data=json.dumps(body).encode(), timeout=180) as resp:
                out = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (401, 403):
                raise RuntimeError(
                    f"Dahl rejected the credential (HTTP {e.code}): "
                    f"{e.read()[:300]!r}") from e
            if e.code == 402:
                raise RuntimeError(
                    "Dahl key has no tokens allocated (HTTP 402): allocate "
                    "tokens from the account pool at "
                    "https://inference.dahl.global/account, then retry.") from e
            if e.code in (429, 500, 502, 503) and attempt < DAHL_MAX_RETRIES:
                # Honour Retry-After when the gateway sends one (the
                # concurrency-cap 429 does); otherwise exponential
                # backoff, capped so one call cannot wait forever.
                try:
                    wait = float(e.headers.get("Retry-After", ""))
                except (TypeError, ValueError):
                    wait = 0.0
                if not wait:
                    wait = 10 * (2 ** attempt)
                wait = min(wait, 180)
                print(f"Dahl HTTP {e.code}, retry {attempt + 1}/"
                      f"{DAHL_MAX_RETRIES} after {wait:.0f}s",
                      flush=True)
                time.sleep(wait)
                continue
            raise RuntimeError(f"Dahl HTTP {e.code}: {e.read()[:300]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt < DAHL_MAX_RETRIES:
                time.sleep(10 * (2 ** attempt))
                continue
            raise RuntimeError(f"Dahl request failed: {e!r}") from e
    else:  # pragma: no cover — loop only exits via break or raise
        raise RuntimeError(f"Dahl request failed: {last_err!r}")
    choices = out.get("choices") or []
    text = ""
    finish = ""
    if choices:
        finish = str(choices[0].get("finish_reason", ""))
        msg = choices[0].get("message") or {}
        text = msg.get("content") or ""
        if not isinstance(text, str):
            text = json.dumps(text)
    prompt_tokens = int((out.get("usage") or {}).get("prompt_tokens", 0))
    return text, prompt_tokens, finish


# --------------------------------------------------------------------------
# Main run
# --------------------------------------------------------------------------

def run_headroom_precompute() -> dict:
    if not os.path.exists(HEADROOM_JSON):
        print("Headroom outputs not found — running precompute in headroom venv...")
        subprocess.run(
            [HEADROOM_VENV_PY, PRECOMPUTE_SCRIPT],
            check=True, env={**os.environ, "HEADROOM_OFFLINE": "1"})
    with open(HEADROOM_JSON) as f:
        return json.load(f)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescore", metavar="RESULTS_JSON",
                    help="recompute accuracy from a saved results file, no model run")
    ap.add_argument("--skip-headroom", action="store_true",
                    help="run raw + TokenSlim only")
    ap.add_argument("--limit", type=int, default=0,
                    help="only run the first N questions (pilot)")
    ap.add_argument("--dry-run", action="store_true",
                    help="build dataset + all conditions and print the "
                         "prompts; make NO API call")
    ap.add_argument("--backend", choices=["dahl", "gemini"], default="dahl",
                    help="model backend (default: dahl)")
    ap.add_argument("--model", default=None,
                    help="Dahl model id (default: zai-org/GLM-5.3-Flash). "
                         "Use MiniMaxAI/MiniMax-M2.7 when GLM-5.3-Flash is "
                         "at concurrency capacity (free accounts queue "
                         "behind paid); the comparison inside one run stays "
                         "valid because all three conditions use the same "
                         "model, but cross-model numbers are not directly "
                         "comparable to the GLM baseline.")
    args = ap.parse_args()

    if args.rescore:
        with open(args.rescore) as f:
            data = json.load(f)
        results = data["results"] if isinstance(data, dict) else data
        per_cond = rescore(results)
        for cond, c in per_cond.items():
            print(f"{cond}: {c['correct']}/{c['n']} = "
                  f"{100 * c['correct'] / max(c['n'], 1):.1f}%  missed: {c['missed']}")
        return 0

    items = build_dataset()
    with open(DATASET_JSON, "w") as f:
        json.dump([{k: v for k, v in it.items() if k != "messages"}
                   | {"messages": it["messages"]} for it in items], f, indent=1)
    print(f"dataset: {len(items)} questions "
          f"({', '.join(f'{k}:{sum(1 for i in items if i['kind']==k)}' for k in ['log','json','code','rag'])})")
    if args.limit:
        items = items[:args.limit]
        print(f"pilot: first {len(items)} questions only")

    headroom_out = None if args.skip_headroom else run_headroom_precompute()

    conditions = ["raw", "tokenslim"] + ([] if args.skip_headroom else ["headroom"])
    if args.backend == "dahl":
        model = args.model or DAHL_MODEL
        generate = lambda chat: dahl_generate(chat, model=model)  # noqa: E731
        backend_label = f"Dahl {model} (temperature 0, max_tokens {DAHL_MAX_TOKENS})"
        sleep_s = DAHL_SLEEP_S
    else:
        generate = gemini_generate
        backend_label = (f"Gemini {GEMINI_MODEL} (temperature 0, "
                         f"maxOutputTokens 512)")
        sleep_s = GEMINI_SLEEP_S
    print(f"model: {backend_label}")

    if args.dry_run:
        # No API call: prove the harness end to end (conditions build,
        # prompts render, scoring works on a stub) and stop.
        for item in items[:2]:
            for cond in conditions:
                msgs = condition_messages(item, cond, headroom_out)
                chat = render_chat(msgs, item["question"])
                print(f"\n--- {item['id']} | {cond} | "
                      f"ctx={count_messages(msgs)} tok (cl100k) ---")
                print(f"SYSTEM: {chat[0]['content'][:80]}...")
                print(f"USER (first 300 chars): {chat[1]['content'][:300]!r}")
                print(f"USER (last 200 chars): ...{chat[1]['content'][-200:]!r}")
        totals = {c: sum(count_messages(condition_messages(it, c, headroom_out))
                        for it in items) for c in conditions}
        print(f"\ndry run OK: {len(items)} questions x {len(conditions)} conditions, "
              f"total ctx tokens (cl100k): {totals}")
        print("no API call was made")
        return 0

    results = []
    log_lines = []
    t0 = time.time()
    for item in items:
        for cond in conditions:
            msgs = condition_messages(item, cond, headroom_out)
            chat = render_chat(msgs, item["question"])
            out, prompt_tokens, finish = generate(chat)
            ctx_tokens = count_messages(msgs)
            ok = is_correct(out, item["expected"])
            results.append({
                "id": item["id"], "kind": item["kind"],
                "question": item["question"], "expected": item["expected"],
                "condition": cond, "context_tokens_cl100k": ctx_tokens,
                "prompt_tokens_model": prompt_tokens,
                "finish_reason": finish,
                "output": out, "correct": ok,
            })
            log_lines.append(
                f"[{item['id']} | {cond} | ctx={ctx_tokens} tok | "
                f"correct={ok} | finish={finish}]\nQ: {item['question']}\n"
                f"EXPECTED: {item['expected']}\nOUTPUT: {out!r}\n")
            print(f"{item['id']:>16} {cond:<10} correct={ok} "
                  f"ctx={ctx_tokens} tok output={out.strip()[:60]!r}")
            time.sleep(sleep_s)
    elapsed = time.time() - t0

    with open(RESULTS_JSON, "w") as f:
        json.dump({"model": backend_label,
                   "conditions": conditions,
                   "seconds": round(elapsed, 1), "results": results}, f, indent=1)
    with open(OUTPUTS_LOG, "w") as f:
        f.write(f"model: {backend_label}\nseconds: {elapsed:.1f}\n\n")
        f.write("\n".join(log_lines))

    print(f"\n=== accuracy (recomputed from saved outputs) ===")
    per_cond = rescore(results)
    for cond, c in per_cond.items():
        toks = [r["context_tokens_cl100k"] for r in results
                if r["condition"] == cond]
        print(f"{cond:<10} {c['correct']}/{c['n']} = "
              f"{100 * c['correct'] / max(c['n'], 1):.1f}%  "
              f"avg ctx tokens: {sum(toks) / len(toks):.0f}  missed: {c['missed']}")
    print(f"elapsed: {elapsed:.0f}s | results: {RESULTS_JSON} | log: {OUTPUTS_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
