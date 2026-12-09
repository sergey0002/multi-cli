#!/usr/bin/env python3
"""Adversarial probes for TokenSlim (round 1 of the fix-test loop).

Each case plants a fact in NEW territory (not the 24 accuracy questions),
runs the relevant pipeline stage, and checks the fact survives by text
presence. Statuses: PASS / FAIL / OBSERVE (contradictions/ambiguities
are recorded, not forced).

Run: ~/workspace/tk-venv/bin/python tests/test_adversarial.py
Exit 0 = all PASS (OBSERVE cases never fail the run).
"""
import json
import re
import sys
from collections import Counter

sys.path.insert(0, "/home/hatch/workspace/tokenslim/tokenslim/src")
from tokenslim.counter import count_messages, count_tokens
from tokenslim.compactor import compact_history
from tokenslim.smart import (fact_aware_summary, rank_chunks, smart_pipeline,
                             smart_truncate, _is_status_code,
                             _ledger_candidates, _representative)

RESULTS = []


def check(name, kind, text_out, facts, raw_tokens, note=""):
    out_tokens = count_tokens(text_out)
    missing = [f for f in facts if f not in text_out]
    status = "PASS" if not missing else "FAIL"
    RESULTS.append((name, kind, raw_tokens, out_tokens, status, missing, note))
    print(f"[{status}] {name}: {raw_tokens}->{out_tokens} tok "
          f"({round(100*(1-out_tokens/max(raw_tokens,1)),1)}% saved)"
          + (f" MISSING {missing}" if missing else "")
          + (f" | {note}" if note else ""))


def observe(name, kind, text_out, raw_tokens, note=""):
    out_tokens = count_tokens(text_out)
    RESULTS.append((name, kind, raw_tokens, out_tokens, "OBSERVE", [], note))
    print(f"[OBSERVE] {name}: {raw_tokens}->{out_tokens} tok | {note}")


def trunc_case(name, text, facts, query="", max_tokens=400):
    out = smart_truncate(text, max_tokens=max_tokens, query=query)
    check(name, "truncate", out, facts, count_tokens(text))



def main() -> int:
    """Run all adversarial probes. Returns 1 if any FAIL, else 0."""
    # --- T01: JSON-lines log, ERROR buried in the middle ---------------------------
    lines = []
    for i in range(200):
        lines.append(json.dumps({"ts": f"2026-11-28T10:{i%60:02d}:00Z", "level": "INFO",
                                 "msg": f"heartbeat ok seq={i}", "host": "worker-3"}))
    lines[137] = json.dumps({"ts": "2026-11-28T10:17:00Z", "level": "ERROR",
                             "msg": "payment declined for order 4812", "trace_id": "tx-9f31",
                             "host": "worker-3"})
    trunc_case("T01 jsonl-log ERROR mid", "\n".join(lines),
               ["tx-9f31", "4812"], query="What failed for order 4812?")

    # --- T02: syslog, accepted-key line buried --------------------------------------
    lines = []
    for i in range(150):
        lines.append(f"Nov 28 10:{i%60:02d}:00 host sshd[1234]: Failed password for root from 192.0.2.{i%9+1} port 22")
    lines[88] = "Nov 28 10:28:00 host sshd[1234]: Accepted publickey for deploy from 10.0.0.7 port 22 ssh2"
    trunc_case("T02 syslog accepted-key", "\n".join(lines), ["10.0.0.7"],
               query="Which IP logged in as deploy?")

    # --- T03: key=value log ----------------------------------------------------------
    lines = []
    for i in range(120):
        lines.append(f"ts=2026-11-28T10:00:{i%60:02d}Z level=INFO user=user{i%20} action=view page=/home")
    lines[73] = "ts=2026-11-28T10:01:13Z level=INFO user=kamal action=grant role=admin scope=all"
    trunc_case("T03 kv-log grant", "\n".join(lines), ["kamal", "role=admin"],
               query="Who was granted the admin role?")

    # --- T04: stack trace buried -----------------------------------------------------
    lines = []
    for i in range(100):
        lines.append(f"2026-11-28 10:00:{i%60:02d} INFO worker heartbeat seq={i}")
    lines[55:58] = ["Traceback (most recent call last):",
                    '  File "app.py", line 42, in charge',
                    "ValueError: invalid literal for int() with base 10: 'abc'"]
    trunc_case("T04 stack trace mid", "\n".join(lines),
               ["ValueError", "'abc'"], query="What exception was raised?")

    # --- T05: no signal words at all, one distinctive line ---------------------------
    lines = [f"INFO heartbeat ok seq={i}" for i in range(200)]
    lines[120] = "INFO config reloaded, new timeout is 45s"
    trunc_case("T05 no-signal distinctive line", "\n".join(lines), ["45s"],
               query="What is the new timeout?")

    # --- T06: one 8000-char line, needle in the middle --------------------------------
    vals = ",".join(f"v{i}={i*7}" for i in range(400))
    line = vals[:4000] + ",needle=ZX-9981," + vals[4000:]
    trunc_case("T06 single long line needle", line, ["ZX-9981"],
               query="What is the needle value?")

    # --- T07: unicode log ---------------------------------------------------------------
    lines = []
    for i in range(120):
        lines.append(f"2026-11-28 10:00:{i%60:02d} INFO 用户 {i} 操作成功")
    lines[61] = "2026-11-28 10:01:01 ERROR 用户ID=U-7712 状态=失败 原因=余额不足"
    lines[62] = "2026-11-28 10:01:02 INFO تنبيه: المستخدم U-7712 يحتاج إلى مراجعة"
    trunc_case("T07 unicode log", "\n".join(lines), ["U-7712"],
               query="Which user failed?")

    # --- T08: duplicate spam + one different line ---------------------------------------
    lines = ["INFO ping ok"] * 300
    lines[200] = "INFO deploy finished, version 2.14.1"
    trunc_case("T08 dup spam + version", "\n".join(lines), ["2.14.1"],
               query="Which version was deployed?")

    # --- T09: contradictory values (observe which wins) ----------------------------------
    lines = [f"INFO heartbeat ok seq={i}" for i in range(60)]
    lines[20] = "INFO price set to 19.99"
    lines[50] = "INFO price set to 24.99"
    out = smart_truncate("\n".join(lines), max_tokens=400, query="What is the price?")
    observe("T09 contradictory prices", "truncate", out, count_tokens("\n".join(lines)),
            note="19.99 kept: %s | 24.99 kept: %s" % ("19.99" in out, "24.99" in out))

    # --- T10: empty / whitespace inputs ---------------------------------------------------
    for label, txt in [("empty", ""), ("whitespace", "   \n\n  \t\n"), ("one-line", "hello")]:
        try:
            out = smart_truncate(txt, max_tokens=400)
            check(f"T10 {label} no-crash", "truncate", out, [], count_tokens(txt))
        except Exception as e:  # noqa: BLE001
            RESULTS.append((f"T10 {label} no-crash", "truncate", 0, 0, "FAIL", [repr(e)], ""))
            print(f"[FAIL] T10 {label} no-crash: raised {e!r}")

    # --- T11: huge prose string inside JSON, code in the middle ---------------------------
    prose = ("The quarterly report covers sales, marketing, and support. " * 60
             + "CONFIRMATION CODE: 884213. Please keep this code safe. "
             + "Further details follow in the appendix section. " * 60)
    obj = {"id": "rep-2026-q4", "author": "ops", "note": prose,
           "tags": ["quarterly", "sales", "internal"]}
    trunc_case("T11 code inside huge JSON string", json.dumps(obj), ["884213"],
               query="What is the confirmation code?", max_tokens=400)

    # --- T12: minified single-line JS -------------------------------------------------------
    js = ";".join(f"var a{i}={i}" for i in range(300))
    js = js[:3000] + ';const API_URL="https://api.example.com/v2";' + js[3000:]
    trunc_case("T12 minified JS URL", js, ["https://api.example.com/v2"],
               query="What is the API URL?")

    # --- T13: assignments only, no def/class -------------------------------------------------
    lines = [f"x{i} = {i}" for i in range(100)]
    lines[63] = 'secret_key = "abc123"'
    trunc_case("T13 assignments-only secret", "\n".join(lines), ["abc123"],
               query="What is the secret key?")

    # --- T14: long function, answer in a comment on line 100 ----------------------------------
    lines = ["def process_order(order):"]
    for i in range(150):
        lines.append(f"    step_{i} = order.get('field_{i}', 0)  # validate input {i}")
    lines[100] = "    # NOTE: the retry limit is 7 attempts before giving up"
    lines.append("    return True")
    trunc_case("T14 comment inside long fn", "\n".join(lines), ["7 attempts"],
               query="How many retry attempts?")

    # --- T15: many similar def names, one distinctive -----------------------------------------
    lines = []
    for i in range(50):
        lines.append(f"def handle_{i}(x):")
        lines.append(f"    return x + {i}")
    lines.append("def handle_refund(x):")
    lines.append("    return refund_payment(x)")
    trunc_case("T15 similar def names", "\n".join(lines), ["handle_refund"],
               query="Which function handles refunds?")
    trunc_case("T15b similar def names no-query", "\n".join(lines), ["handle_refund"])

    # --- T16: answer in a docstring ---------------------------------------------------------------
    lines = ["def get_api_key():",
             '    """Return the live API key for the billing service.',
             "    The key is: sk-live-9X2K",
             '    """',
             "    return KEY"]
    for i in range(60):
        lines.append(f"def helper_{i}(x):")
        lines.append(f"    return x * {i}")
    trunc_case("T16 docstring key", "\n".join(lines), ["sk-live-9X2K"],
               query="What is the live API key?")

    # --- T17: nested JSON 4 levels ---------------------------------------------------------------
    obj = {"level1": {"level2": {"level3": {"level4": {"target_key": "needle-value-42",
           "junk": "x" * 200}, "sibling": "y" * 300}, "other": "z" * 300}, "top": "w" * 300}}
    trunc_case("T17 nested JSON deep", json.dumps(obj), ["needle-value-42"],
               query="What is the target key?", max_tokens=400)

    # --- T18: array of objects, middle row only one suspended ---------------------------------------
    rows = [{"id": i, "email": f"user{i}@example.com", "status": "active",
             "plan": "basic"} for i in range(40)]
    rows[25] = {"id": 25, "email": "middle.user@example.com", "status": "suspended",
                "plan": "pro"}
    trunc_case("T18 middle row suspended", json.dumps(rows), ["middle.user@example.com"],
               query="What is the email of the suspended user?", max_tokens=400)

    # --- T19: generic keys, target row distinguished only by an extra key -------------------------
    rows = [{"data": {"value": f"VAL-{i:04d}", "note": f"routine entry number {i} for the daily report"}} for i in range(60)]
    rows[37] = {"data": {"value": "SECRET-77", "flag": "urgent", "note": "routine entry number 37 for the daily report"}}
    trunc_case("T19 generic-key secret", json.dumps(rows), ["SECRET-77"],
               query="What is the secret value?", max_tokens=400)

    # --- T19b: generic keys, target row has NO distinguishing signal (limitation probe) --------------
    rows = [{"data": {"value": f"VAL-{i:04d}", "note": f"routine entry number {i} for the daily report"}} for i in range(60)]
    rows[37] = {"data": {"value": "SECRET-77", "note": "routine entry number 37 for the daily report"}}
    out = smart_truncate(json.dumps(rows), max_tokens=400, query="What is the secret value?")
    observe("T19b no-signal row", "truncate", out, count_tokens(json.dumps(rows)),
            note="SECRET-77 kept: %s (arbitrary middle row, no signal — likely limitation)"
            % ("SECRET-77" in out))

    # --- T20: array of strings -----------------------------------------------------------------------
    arr = [f"note {i}: routine entry in the daily operations log, nothing special" for i in range(80)]
    arr[47] = "the password is hunter2, do not share"
    trunc_case("T20 array of strings", json.dumps(arr), ["hunter2"],
               query="What is the password?", max_tokens=400)

    # --- R21: RAG distractors ---------------------------------------------------------------------------
    chunks = ["[retrieved] Database connection timeouts happen when the pool is exhausted. "
              "Check pool settings and retry." for _ in range(10)]
    chunks.append("[retrieved] To fix database connection timeouts, increase the pool "
                  "size to 25 and restart the service.")
    verb, comp = rank_chunks(chunks, "How do I fix database connection timeouts?")
    check("R21 RAG distractors", "rank", "\n".join(verb), ["25"], count_tokens("\n".join(chunks)),
          note=f"verbatim={len(verb)}")

    # --- R22: near-duplicate chunks, date disambiguates --------------------------------------------------
    chunks = [
        "[retrieved] The timeout is 30 seconds. (doc updated 2026-11-01)",
        "[retrieved] The timeout is 45 seconds. (doc updated 2026-11-28)",
        "[retrieved] Timeouts are configured in settings.yaml under network.",
    ]
    verb, comp = rank_chunks(chunks, "What is the timeout in the latest doc from 2026-11-28?")
    check("R22 RAG near-dup date", "rank", "\n".join(verb), ["45 seconds"],
          count_tokens("\n".join(chunks)))

    # --- R23: synonym answer, zero word overlap -------------------------------------------------------------
    # Measured at PIPELINE level, not verbatim-only: non-verbatim chunks are
    # compressed, not deleted, so the honest question is whether the answer
    # survives anywhere the model sees — not whether rank_chunks promoted it.
    chunks = [
        "[retrieved] Password rules: at least 12 characters, one digit, one symbol.",
        "[retrieved] Reset links expire after 30 minutes for security.",
        "[retrieved] To change your credentials, visit Settings, then Security, "
        "and choose a new passphrase.",
        "[retrieved] Locked accounts are unlocked by an admin after verification.",
    ]
    _q = "How do I reset my password?"
    _pmsgs = [{"role": "user", "content": _q}] + [{"role": "tool", "content": c} for c in chunks]
    _pout, _pstats = smart_pipeline(_pmsgs, query=_q, budget=4000)
    check("R23 RAG synonym answer", "pipeline", json.dumps(_pout, ensure_ascii=False),
          ["new passphrase"], count_tokens("\n".join(chunks)),
          note="answer must survive verbatim-or-compressed")

    # --- R24: answer chunk is longest, low overlap -----------------------------------------------------------
    chunks = [
        "[retrieved] Retry the request.",
        "[retrieved] The error code is 503.",
        "[retrieved] When the payment gateway returns error 502, the checkout service "
        "must fall back to the secondary gateway at gw2.example.com, retry twice with "
        "backoff, and log the incident with the order id.",
    ]
    verb, comp = rank_chunks(chunks, "Where does checkout fall back when the gateway fails?")
    check("R24 RAG long answer chunk", "rank", "\n".join(verb), ["gw2.example.com"],
          count_tokens("\n".join(chunks)))

    # --- P25: 40-turn history, facts planted early --------------------------------------------------------------
    msgs = []
    for i in range(20):
        msgs.append({"role": "user", "content": f"Question {i}: what is the status of task {i}?"})
        msgs.append({"role": "assistant", "content": f"Task {i} is on track. Details in ticket T-{100+i}."})
    msgs[2] = {"role": "assistant", "content": "We chose MiniMax-M2.7 as the eval model for accuracy."}
    msgs[9] = {"role": "assistant", "content": "The Dahl GLM endpoint returned 429 at 14:02, retry after a minute."}
    msgs[19] = {"role": "assistant", "content": "The budget for the demo is $120 per month."}
    out, stats = smart_pipeline(msgs, budget=600, keep_recent=2)
    check("P25 40-turn history", "pipeline", json.dumps(out, ensure_ascii=False),
          ["MiniMax-M2.7", "429", "$120"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- P26: old tool output, no signal words -------------------------------------------------------------------
    msgs = [
        {"role": "user", "content": "Check the quota."},
        {"role": "tool", "content": "The daily quota is 500 requests. Usage resets at midnight."},
    ]
    for i in range(12):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the API?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the API with details and more text to fill the context window."})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    check("P26 no-signal tool fact", "pipeline", json.dumps(out, ensure_ascii=False),
          ["500 requests"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- P27: empty / whitespace messages in pipeline --------------------------------------------------------------
    msgs = [
        {"role": "user", "content": "Hello?"},
        {"role": "assistant", "content": "   "},
        {"role": "user", "content": ""},
        {"role": "assistant", "content": "The answer is 42."},
    ]
    try:
        out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
        check("P27 empty msgs no-crash", "pipeline", json.dumps(out, ensure_ascii=False),
              ["42"], count_tokens(json.dumps(msgs, ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001
        RESULTS.append(("P27 empty msgs no-crash", "pipeline", 0, 0, "FAIL", [repr(e)], ""))
        print(f"[FAIL] P27 empty msgs no-crash: raised {e!r}")

    # --- P28: contradictory facts in history (observe) --------------------------------------------------------------
    msgs = []
    for i in range(10):
        msgs.append({"role": "user", "content": f"Question {i}?"})
        msgs.append({"role": "assistant", "content": f"Answer {i} with some detail text here."})
    msgs[4] = {"role": "assistant", "content": "The price is 19.99."}
    msgs[14] = {"role": "assistant", "content": "The price is now 24.99."}
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    dump = json.dumps(out, ensure_ascii=False)
    observe("P28 contradictory history", "pipeline", dump, count_tokens(json.dumps(msgs, ensure_ascii=False)),
            note="19.99 kept: %s | 24.99 kept: %s" % ("19.99" in dump, "24.99" in dump))

    # --- S30: summary with rare proper noun in a long sentence -------------------------------------------------------
    block = [
        {"role": "user", "content": "How is the migration going?"},
        {"role": "assistant", "content": "The migration is going well overall and the team is happy with progress so far, though some parts are slower than expected and need attention."},
        {"role": "assistant", "content": "The migration target is Postgres 16.4, and the cutover window is Sunday 02:00 UTC with a rollback plan ready."},
        {"role": "user", "content": "Anything else?"},
        {"role": "assistant", "content": "We also updated the docs and notified support about the maintenance window."},
    ]
    out = fact_aware_summary(block, max_tokens=120)
    check("S30 summary rare noun", "summary", out, ["Postgres 16.4"],
          count_tokens("\n".join(m["content"] for m in block)))

    # --- S31: summary with a bare quantity in prose ---------------------------------------------------------------------
    block = [
        {"role": "user", "content": "What is the rate limit?"},
        {"role": "assistant", "content": "The API allows 250 requests per minute per key, and bursts up to 400 are tolerated for short periods."},
        {"role": "user", "content": "Thanks."},
        {"role": "assistant", "content": "You are welcome, let me know if you need anything else about the API."},
    ]
    out = fact_aware_summary(block, max_tokens=120)
    check("S31 summary quantity", "summary", out, ["250"],
          count_tokens("\n".join(m["content"] for m in block)))

    # --- ROUND 2: multi-hop across turns --------------------------------------------
    msgs = [
        {"role": "user", "content": "Which gateway processes our payments?"},
        {"role": "assistant", "content": "The payment gateway is Stripe. All charges go through it."},
        {"role": "user", "content": "Did anything fail overnight?"},
        {"role": "tool", "content": "2026-11-28 03:12 ERROR gateway returned 502 Bad Gateway, 14 retries failed"},
    ]
    for i in range(10):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    msgs.append({"role": "user", "content": "Which gateway returned the error?"})
    out, stats = smart_pipeline(msgs, query="Which gateway returned the error?",
                                budget=400, keep_recent=2)
    check("T32 multi-hop gateway", "pipeline", json.dumps(out, ensure_ascii=False),
          ["Stripe", "502"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 2: CSV rows, pure numbers ----------------------------------------------
    rows = [f"ORD-{1000+i},98.{i%90:02d},{i%20},completed" for i in range(100)]
    rows[63] = "ORD-1099,142.50,3,refunded"
    csv_text = "order_id,amount,items,status\n" + "\n".join(rows)
    trunc_case("T33 CSV refunded row", csv_text, ["ORD-1099", "142.50"],
               query="Which order was refunded?")
    trunc_case("T33b CSV refunded row no-query", csv_text, ["ORD-1099", "142.50"])

    rows = [f"{1000+i},98.{i%90:02d},{i%20},ok" for i in range(100)]
    rows[57] = "1099,142.50,3,refunded"
    trunc_case("T49 pure-number CSV", "\n".join(rows), ["1099", "142.50"])

    # --- ROUND 2: YAML / TOML / XML ------------------------------------------------------
    yaml_lines = ["services:"]
    for i in range(40):
        yaml_lines += [f"  worker-{i}:", f"    host: worker-{i}.example.com",
                       f"    port: {8000+i}"]
    yaml_lines[60:60] = ["  database:", "    primary:",
                         "      host: db-7.internal", "      port: 5432"]
    trunc_case("T34 YAML db host", "\n".join(yaml_lines), ["db-7.internal"],
               query="What is the primary database host?")

    toml_lines = []
    for i in range(40):
        toml_lines += [f"[service-{i}]", f'host = "svc-{i}.example.com"',
                       f"port = {8000+i}"]
    toml_lines[60:60] = ['[auth]', 'api_key = "tok-live-77K2"', "retries = 3"]
    trunc_case("T35 TOML api key", "\n".join(toml_lines), ["tok-live-77K2"],
               query="What is the API key?")

    xml_lines = ["<events>"]
    for i in range(60):
        xml_lines.append(f'  <event id="ev-{i}" level="info" msg="heartbeat {i}"/>')
    xml_lines[30:30] = ['  <error code="E-4412" msg="disk full on /data"/>']
    xml_lines.append("</events>")
    trunc_case("T36 XML error code", "\n".join(xml_lines), ["E-4412"],
               query="What error code was raised?")

    # --- ROUND 2: Markdown table -----------------------------------------------------------
    md_lines = ["| id | item | status |", "|---|---|---|"]
    for i in range(60):
        md_lines.append(f"| {1000+i} | widget-{i} | active |")
    md_lines[33] = "| 1037 | widget-q | suspended |"
    trunc_case("T37 md table suspended", "\n".join(md_lines), ["suspended", "1037"])

    # --- ROUND 2: base64 blob ---------------------------------------------------------------
    import base64
    blob = base64.b64encode(b"session-token-for-service-account-7:" + b"x" * 220).decode()
    log_lines = [f"2026-11-28 10:00:{i%60:02d} INFO worker heartbeat seq={i}" for i in range(100)]
    log_lines[55] = "ENCODED_SECRET=" + blob
    trunc_case("T38 base64 blob", "\n".join(log_lines), ["ENCODED_SECRET", blob[:30]],
               query="What is the encoded secret?")

    # --- ROUND 2: tiny budget ------------------------------------------------------------------
    lines = [f"2026-11-28 10:00:{i%60:02d} INFO worker heartbeat seq={i}" for i in range(150)]
    lines[75] = "2026-11-28 10:01:15 ERROR payment failed for order 7719 trace_id=tx-77Q"
    out = smart_truncate("\n".join(lines), max_tokens=100,
                         query="What failed for order 7719?")
    check("T39 tiny budget 100", "truncate", out, ["tx-77Q", "7719"],
          count_tokens("\n".join(lines)), note=f"out={count_tokens(out)} tok")

    # --- ROUND 2: keep_recent edges --------------------------------------------------------------
    msgs = []
    for i in range(12):
        msgs.append({"role": "user", "content": f"Question {i} about the API with some detail text?"})
        msgs.append({"role": "assistant", "content": f"Answer {i}: a long explanation about the API with details and more text to fill the context window."})
    msgs.append({"role": "user", "content": "Final question: what is the support email?"})
    msgs.append({"role": "assistant", "content": "Support email is help@example.com."})
    try:
        out, stats = smart_pipeline(msgs, budget=400, keep_recent=0)
        dump = json.dumps(out, ensure_ascii=False)
        n = count_tokens(dump)
        status = "PASS" if n <= 400 else "FAIL"
        RESULTS.append(("T40 keep_recent=0 budget", "pipeline",
                        count_tokens(json.dumps(msgs, ensure_ascii=False)), n, status,
                        [] if n <= 400 else [f"{n} tok > 400 budget"],
                        f"email kept: {'help@example.com' in dump}"))
        print(f"[{status}] T40 keep_recent=0 budget: {n} tok | "
              f"email kept: {'help@example.com' in dump}")
    except Exception as e:  # noqa: BLE001
        RESULTS.append(("T40 keep_recent=0 budget", "pipeline", 0, 0, "FAIL", [repr(e)], ""))
        print(f"[FAIL] T40 keep_recent=0 budget: raised {e!r}")

    out, stats = smart_pipeline(msgs, budget=400, keep_recent=1)
    check("T41 keep_recent=1 last kept", "pipeline", json.dumps(out, ensure_ascii=False),
          ["help@example.com"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"out={count_tokens(json.dumps(out, ensure_ascii=False))} tok")

    # --- ROUND 2: typo queries ----------------------------------------------------------------------
    lines = [f"2026-11-28 10:00:{i%60:02d} INFO worker heartbeat seq={i}" for i in range(120)]
    lines[70] = "2026-11-28 10:01:10 ERROR payment failed for order 5518 trace_id=tx-77Q"
    trunc_case("T42a typo query trace", "\n".join(lines), ["tx-77Q", "5518"],
               query="What is the trce id of the failed order?")

    chunks = [
        "[retrieved] Database connection timeouts spiked, error 500 logged, 12 retries, port 5432.",
        "[retrieved] The pool size is 10 by default, max 50 connections allowed.",
        "[retrieved] To fix database connection timeouts, increase the pool size to 25 and restart the service.",
        "[retrieved] Check the firewall rules when the gateway is unreachable.",
    ]
    verb, comp = rank_chunks(chunks, "How do I fix databse timeouts?")
    check("T42b RAG typo query", "rank", "\n".join(verb), ["25"],
          count_tokens("\n".join(chunks)), note=f"verbatim={len(verb)}")

    # --- ROUND 2: RAG with 50+ chunks -----------------------------------------------------------------
    chunks = []
    for i in range(50):
        chunks.append(f"[retrieved] Database connection timeouts: query {1000+i} took {200+i} ms, "
                      f"{30+i%20} connections, error 500, {i+3} retries.")
    chunks.append("[retrieved] To fix database connection timeouts, increase the pool "
                  "size to 25 and restart the service.")
    verb, comp = rank_chunks(chunks, "How do I fix database connection timeouts?")
    check("T43 RAG 50 chunks", "rank", "\n".join(verb), ["25"],
          count_tokens("\n".join(chunks)), note=f"verbatim={len(verb)}")

    # --- ROUND 2: JSON duplicate keys ---------------------------------------------------------------------
    parts = ["{"]
    for i in range(60):
        parts.append(f'"k{i}": "filler value {i} with some routine text", ')
    parts.append('"status": "active", "status": "suspended", ')
    parts.append('"tail": "' + "z" * 300 + '"}')
    dup_text = "".join(parts)
    trunc_case("T44 JSON duplicate keys", dup_text, ["suspended"],
               query="What is the status?")

    # --- ROUND 2: deeply nested lists ------------------------------------------------------------------------
    deep = "needle-list-77"
    for _ in range(6):
        deep = [deep, "junk-" + "y" * 120]
    obj = {"payload": deep, "other": ["filler-" + "x" * 150] * 30,
           "meta": {"a": "b" * 200}}
    trunc_case("T45 nested lists deep", json.dumps(obj), ["needle-list-77"],
               query="What is the needle value?", max_tokens=400)

    # --- ROUND 2: mixed-language history ------------------------------------------------------------------------
    msgs = [
        {"role": "user", "content": "Wie läuft die Migration?"},
        {"role": "assistant", "content": "Die Migration läuft gut. Wir haben MiniMax-M2.7 als Evaluierungsmodell gewählt."},
        {"role": "user", "content": "评估结果如何？"},
        {"role": "assistant", "content": "原始 23/24，TokenSlim 23/24，GLM 返回了 429 错误。"},
    ]
    for i in range(8):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    out, stats = smart_pipeline(msgs, budget=200, keep_recent=2)
    check("T46 mixed-language history", "pipeline", json.dumps(out, ensure_ascii=False),
          ["MiniMax-M2.7", "429"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 2: many interleaved tool calls ----------------------------------------------------------------------
    msgs = [{"role": "user", "content": "Run the checks."}]
    for i in range(15):
        msgs.append({"role": "tool", "content": f"check {i}: all systems nominal, 200 OK, latency {10+i} ms"})
        msgs.append({"role": "assistant", "content": f"Check {i} done, moving on."})
    msgs[9] = {"role": "tool", "content": "check 4: ERROR quota exceeded for key sk-tool-early-991, trace_id=tx-mid-55"}
    msgs.append({"role": "user", "content": "Any failures?"})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    check("T47 interleaved tool calls", "pipeline", json.dumps(out, ensure_ascii=False),
          ["tx-mid-55", "sk-tool-early-991"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 2: tiny pipeline budget --------------------------------------------------------------------------------
    msgs = []
    for i in range(8):
        msgs.append({"role": "user", "content": f"Question {i} about the API?"})
        msgs.append({"role": "assistant", "content": f"Answer {i}: details about the API endpoint and its parameters."})
    msgs.append({"role": "user", "content": "Thanks."})
    msgs.append({"role": "assistant", "content": "You're welcome."})
    out, stats = smart_pipeline(msgs, budget=100, keep_recent=2)
    dump = json.dumps(out, ensure_ascii=False)
    check("T48 tiny pipeline budget", "pipeline", dump, ["You're welcome."],
          count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"out={count_tokens(dump)} tok, saved={stats['saved_pct']}%")

    # --- ROUND 3: recency / supersession -------------------------------------
    # T49: same fact changes value 3 times; the LATEST value must survive.
    msgs = [{"role": "user", "content": "What is the price of the Pro plan?"},
            {"role": "assistant", "content": "The Pro plan costs $19.99 per month."},
            {"role": "user", "content": "Any update?"},
            {"role": "assistant", "content": "Price update: the Pro plan now costs $24.99 per month."},
            {"role": "user", "content": "And now?"},
            {"role": "assistant", "content": "Latest update: the Pro plan now costs $21.50 per month."}]
    for i in range(8):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    msgs.append({"role": "user", "content": "What is the current Pro plan price?"})
    out, stats = smart_pipeline(msgs, query="What is the current Pro plan price?",
                                budget=250, keep_recent=2)
    check("T49b recency 3x latest", "pipeline", json.dumps(out, ensure_ascii=False),
          ["21.50"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T50: same setup — observe whether stale values also survive.
    dump = json.dumps(out, ensure_ascii=False)
    observe("T50 recency stale values", "pipeline", dump,
            count_tokens(json.dumps(msgs, ensure_ascii=False)),
            note="stale 19.99 kept: {} | stale 24.99 kept: {}".format(
                "19.99" in dump, "24.99" in dump))

    # T51: 5 value changes; the latest sits mid-history, not in the last turn.
    msgs = [{"role": "user", "content": "What is the API rate limit?"}]
    for v in ("100", "150", "200", "250", "300"):
        msgs.append({"role": "assistant", "content": f"The API rate limit is {v} requests per minute."})
        msgs.append({"role": "user", "content": "Any change?"})
    for i in range(8):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    msgs.append({"role": "user", "content": "What is the current rate limit?"})
    out, stats = smart_pipeline(msgs, query="What is the current rate limit?",
                                budget=250, keep_recent=2)
    check("T51 recency 5x mid-history", "pipeline", json.dumps(out, ensure_ascii=False),
          ["300"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T52: supersession inside tool outputs (rescue + compaction path).
    msgs = [{"role": "user", "content": "Check the deploy status."}]
    for v in ("v1.2.0", "v1.3.0", "v1.4.0"):
        msgs.append({"role": "tool", "content": f"deploy status: version {v} live, 200 OK, 42 pods"})
        msgs.append({"role": "assistant", "content": "Deploy noted."})
    for i in range(8):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    msgs.append({"role": "user", "content": "Which version is live?"})
    out, stats = smart_pipeline(msgs, query="Which version is live?",
                                budget=250, keep_recent=2)
    check("T52 supersession tool log", "pipeline", json.dumps(out, ensure_ascii=False),
          ["v1.4.0"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 3: RAG contradictory chunks -------------------------------------
    # T53: two chunks contradict; both values must survive somewhere.
    chunks = ["Password policy: passwords must be reset every 30 days for all staff. See section 4 of the handbook.",
              "Password policy update 2026: passwords must be reset every 90 days for all staff. See section 4 of the handbook.",
              "The office kitchen closes at 6pm on Fridays and the cleaning rota is posted weekly in the corridor."]
    verbatim, compressed = rank_chunks(chunks, "How often must passwords be reset?", keep_verbatim=2)
    check("T53 RAG contradictory", "rank", "\n".join(verbatim + compressed),
          ["30 days", "90 days"], count_tokens("\n".join(chunks)),
          note="verbatim={}".format(len(verbatim)))

    # T54: contradictory chunks, one digit-heavy — both must still be verbatim.
    chunks = ["Password policy: passwords must be reset every 30 days. Reference ticket INC-4815162342 opened 2026-11-28 at 10:15:33 with 42 attachments and 128 comments.",
              "Password policy update 2026: passwords must be reset every 90 days.",
              "The office kitchen closes at 6pm on Fridays."]
    verbatim, compressed = rank_chunks(chunks, "How often must passwords be reset?", keep_verbatim=2)
    joined_v = "\n".join(verbatim)
    check("T54 RAG contradictory digit-heavy", "rank", joined_v,
          ["30 days", "90 days"], count_tokens("\n".join(chunks)),
          note="both verbatim: {}".format(all(x in joined_v for x in ("30 days", "90 days"))))

    # --- ROUND 3: JSON numbers-as-strings vs strings-as-numbers ----------------
    # T55: price as a string among numeric prices, middle row.
    rows = [{"id": f"ORD-{1000+i}", "price": 10.0 + i, "status": "paid"} for i in range(40)]
    rows[20] = {"id": "ORD-1020", "price": "49.99", "status": "refunded"}
    trunc_case("T55 json string-price middle", json.dumps(rows), ["49.99", "refunded"],
               query="What is the price of the refunded order?", max_tokens=400)

    # T56: an id that looks like a number must not be normalized ("007" != 7).
    obj = {"items": [{"sku": i, "name": f"item-{i}"} for i in range(50)]}
    obj["items"][25] = {"sku": "007", "name": "special-item"}
    trunc_case("T56 json string-id 007", json.dumps(obj), ["007", "special-item"],
               query="What is the sku of the special item?", max_tokens=400)

    # T57: string total two levels deep.
    obj = {"store": {"orders": [{"id": i, "total": 25.0 + i} for i in range(40)]}}
    obj["store"]["orders"][21] = {"id": 21, "total": "199.95", "flag": "disputed"}
    trunc_case("T57 json nested string-total", json.dumps(obj), ["199.95", "disputed"],
               query="What is the total of the disputed order?", max_tokens=400)

    # --- ROUND 3: extremely long single identifiers -----------------------------
    # T58: 200-char API key inside a log line.
    key = "sk-live-" + "a1" * 96
    lines = [f"2026-11-28 10:00:{i%60:02d} INFO worker heartbeat seq={i}" for i in range(100)]
    lines[50] = f"2026-11-28 10:00:50 ERROR auth failed for key {key} scope=read"
    trunc_case("T58 long api key", "\n".join(lines), [key],
               query="Which API key failed auth?", max_tokens=400)

    # T59: 200-char token as a JSON value — must be kept whole or dropped, never cut.
    key = "tok_" + "b2" * 98
    obj = {"sessions": [{"id": f"sess-{i}", "token": f"tok-{i%7}"} for i in range(30)]}
    obj["sessions"][17] = {"id": "sess-17", "token": key, "user": "owner"}
    trunc_case("T59 json long token", json.dumps(obj), [key, "owner"],
               query="What is the token of the owner session?", max_tokens=400)

    # --- ROUND 3: zero / negative budget edges ----------------------------------
    # T60: budget 0 — the honest contract is an empty history, not a silent no-op.
    msgs = [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hi there."}]
    out, stats = smart_pipeline(msgs, budget=0, keep_recent=2)
    n_out = count_messages(out)
    status = "PASS" if n_out == 0 else "FAIL"
    RESULTS.append(("T60 zero budget", "pipeline", count_messages(msgs), n_out, status,
                    [] if status == "PASS" else ["budget violated"],
                    f"out={n_out} tok"))
    print(f"[{status}] T60 zero budget: out={n_out} tok")

    # T61: negative budget — invalid input, must raise, not silently return the input.
    try:
        smart_pipeline(msgs, budget=-50, keep_recent=2)
        RESULTS.append(("T61 negative budget", "pipeline", count_messages(msgs),
                        count_messages(msgs), "FAIL", ["no error"], "silent no-op"))
        print("[FAIL] T61 negative budget: no error raised (silent no-op)")
    except ValueError:
        RESULTS.append(("T61 negative budget", "pipeline", count_messages(msgs),
                        0, "PASS", [], "ValueError raised"))
        print("[PASS] T61 negative budget: ValueError raised")

    # --- ROUND 3: one huge word, no spaces ---------------------------------------
    # T62: a spaceless blob with a signal-bearing fragment inside.
    word = "z" * 3000 + " ERROR trace_id=tx-huge-9 payment declined " + "z" * 3000
    trunc_case("T62 huge word signal inside", word, ["tx-huge-9"],
               query="What is the trace id?", max_tokens=100)

    # T63: a spaceless blob, needle named only by the query.
    word = "x" * 5000 + "NEEDLE-77" + "y" * 5000
    trunc_case("T63 huge word query needle", word, ["NEEDLE-77"],
               query="Where is NEEDLE-77?", max_tokens=100)

    # T64: a spaceless blob, no signal, no query — observe (indistinguishable from noise).
    out = smart_truncate(word, max_tokens=100)
    observe("T64 huge word no signal", "truncate", out, count_tokens(word),
            note="NEEDLE-77 kept: {}".format("NEEDLE-77" in out))

    # --- ROUND 3: facts carried only in system messages ---------------------------
    # T65: system facts survive a tight budget (system messages are preserved).
    msgs = [{"role": "system", "content": "You are a billing assistant. The account owner is acme-corp, plan enterprise, support key sk-live-8842."},
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi, how can I help?"}]
    for i in range(6):
        msgs.append({"role": "user", "content": f"Follow-up {i} about the dashboard widgets and settings?"})
        msgs.append({"role": "assistant", "content": f"Answer {i}: the dashboard widgets show metrics and settings."})
    msgs.append({"role": "user", "content": "What is my plan?"})
    out, stats = smart_pipeline(msgs, budget=200, keep_recent=2)
    check("T65 system-only facts", "pipeline", json.dumps(out, ensure_ascii=False),
          ["enterprise", "sk-live-8842", "acme-corp"],
          count_tokens(json.dumps(msgs, ensure_ascii=False)), note=f"saved={stats['saved_pct']}%")

    # T66: system messages ALONE exceed the budget — the budget is a contract.
    msgs = [{"role": "system", "content": "System prompt part one: " + "rules " * 120},
            {"role": "system", "content": "System prompt part two: " + "policies " * 120},
            {"role": "user", "content": "Hi"}]
    out, stats = smart_pipeline(msgs, budget=100, keep_recent=1)
    n_out = count_messages(out)
    status = "PASS" if n_out <= 100 else "FAIL"
    RESULTS.append(("T66 system over budget", "pipeline", count_messages(msgs), n_out, status,
                    [] if status == "PASS" else ["over budget"],
                    f"out={n_out} tok vs budget 100"))
    print(f"[{status}] T66 system over budget: out={n_out} tok vs budget 100")

    # --- ROUND 3: rank_chunks with an empty query ---------------------------------
    # T67: no query words, so no signal to rank by — keep original order.
    chunks = ["alpha chunk with no digits at all, just prose about cats",
              "chunk two has 12345678901234567890 many digits 111 222 333",
              "the answer chunk: reset code is 48151623"]
    verbatim, compressed = rank_chunks(chunks, "", keep_verbatim=2)
    status = "PASS" if verbatim == chunks[:2] else "FAIL"
    RESULTS.append(("T67 rank empty query", "rank", count_tokens("\n".join(chunks)),
                    count_tokens("\n".join(verbatim)), status,
                    [] if status == "PASS" else ["order changed"],
                    f"verbatim={[chunks.index(x) for x in verbatim]}"))
    print(f"[{status}] T67 rank empty query: verbatim={[chunks.index(x) for x in verbatim]} (expect [0, 1])")

    # --- ROUND 3: code with comments in non-English languages ----------------------
    # T68: the answer lives in a Japanese comment.
    code = "\n".join([f"def helper_{i}(x):\n    return x + {i}" for i in range(40)])
    code += "\n# この関数が失敗の原因です: handle_refund は決済を二重に請求します\ndef handle_refund(order):\n    return refund(order)\n"
    trunc_case("T68 Japanese comment answer", code, ["handle_refund"],
               query="Which function double-charges payments?", max_tokens=400)

    # T69: the answer lives in a German comment.
    code = "\n".join([f"def helper_{i}(x):\n    return x + {i}" for i in range(40)])
    code += "\n# Diese Funktion verursacht den Fehler: process_invoice berechnet die Steuer doppelt\ndef process_invoice(inv):\n    return total(inv)\n"
    trunc_case("T69 German comment answer", code, ["process_invoice"],
               query="Which function doubles the tax?", max_tokens=400)

    # --- ROUND 3: second-round summarization ---------------------------------------
    # T70: pipeline twice — summarize the summary (budget 400 -> 200).
    msgs = [{"role": "user", "content": "What is the deploy status?"},
            {"role": "assistant", "content": "Deploy status: version v2.7.1 live, trace_id=tx-round2-1, 0 errors."}]
    for i in range(20):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    out2, stats2 = smart_pipeline(out1, budget=200, keep_recent=2)
    check("T70 second-round 400->200", "pipeline", json.dumps(out2, ensure_ascii=False),
          ["v2.7.1", "tx-round2-1"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats2['saved_pct']}%")

    # T71: pipeline twice, tighter second round (400 -> 100).
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    out2, stats2 = smart_pipeline(out1, budget=100, keep_recent=2)
    check("T71 second-round 400->100", "pipeline", json.dumps(out2, ensure_ascii=False),
          ["v2.7.1", "tx-round2-1"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats2['saved_pct']}%")

    # T72: second-round with mixed-language history (round-2 failure mode, fresh).
    msgs = [{"role": "user", "content": "Wie läuft die Migration?"},
            {"role": "assistant", "content": "Die Migration läuft gut. Wir haben MiniMax-M2.7 als Evaluierungsmodell gewählt."},
            {"role": "user", "content": "评估结果如何？"},
            {"role": "assistant", "content": "原始 23/24，TokenSlim 23/24，GLM 返回了 429 错误。"}]
    for i in range(14):
        msgs.append({"role": "user", "content": f"Follow-up question {i} about the dashboard?"})
        msgs.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    out2, stats2 = smart_pipeline(out1, budget=200, keep_recent=2)
    check("T72 second-round mixed-language", "pipeline", json.dumps(out2, ensure_ascii=False),
          ["MiniMax-M2.7", "429"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats2['saved_pct']}%")

    # --- ROUND 3: array of long spaceless tokens ---------------------------------
    # T73: a token in an array must be kept whole or dropped — never cut.
    # A cut token is a corrupted fact (it looks like a real key but is not).
    key = "tok_" + "c3" * 98
    arr = ["tok_" + "d4" * 98 if i != 11 else key for i in range(30)]
    trunc_case("T73 array long tokens", json.dumps(arr), [key],
               query="What is the owner token?", max_tokens=400)
    # Also assert no partial token survives: a 20-char prefix of the key
    # in the output without the full key means it was cut.
    out = smart_truncate(json.dumps(arr), max_tokens=400,
                         query="What is the owner token?")
    partial = key[:20] in out and key not in out
    status = "PASS" if not partial else "FAIL"
    RESULTS.append(("T73b no partial token", "truncate", count_tokens(json.dumps(arr)),
                    count_tokens(out), status, [] if status == "PASS" else ["cut token"],
                    "partial cut: {}".format(partial)))
    print(f"[{status}] T73b no partial token: partial cut: {partial}")

    # --- ROUND 4: multi-hop facts, deep histories, supersession ------------
    def _filler(n):
        f = []
        for i in range(n):
            f.append({"role": "user", "content": f"Follow-up question {i} about the dashboard widgets and settings?"})
            f.append({"role": "assistant", "content": f"Here is a long answer {i} about the dashboard with details and more text to fill the context window."})
        return f

    # T81: a fact spanning two messages — the order in one, the amount in the next.
    msgs = [{"role": "user", "content": "Order 4812 was refunded yesterday after the payment failed."},
            {"role": "assistant", "content": "The refund amount for that order was $199.95, processed by the billing team."}]
    msgs += _filler(10)
    msgs.append({"role": "user", "content": "What was refunded for order 4812?"})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    check("T81 multi-hop two messages", "pipeline", json.dumps(out, ensure_ascii=False),
          ["4812", "199.95"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T82: a fact buried mid-way in a 200-message history.
    msgs = [{"role": "user", "content": "Starting the migration review."}]
    for i in range(100):
        msgs.append({"role": "user", "content": f"Status check {i}: dashboard looks fine, no new alerts."})
        msgs.append({"role": "assistant", "content": f"Noted {i}, continuing to monitor the dashboard metrics."})
    msgs.insert(100, {"role": "assistant",
                      "content": "Migration checkpoint: the rollback token is rb-8841 and the new timeout is 45 seconds."})
    msgs += _filler(5)
    msgs.append({"role": "user", "content": "What is the rollback token?"})
    out, stats = smart_pipeline(msgs, budget=600, keep_recent=2)
    check("T82 fact mid 200-msg history", "pipeline", json.dumps(out, ensure_ascii=False),
          ["rb-8841", "45 seconds"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T83: the same fact changes value 3 times — the LATEST must survive.
    # Stale values surviving alongside it is the known both-kept rule
    # (see T09), recorded here, not failed.
    msgs = [{"role": "user", "content": "The deploy version is v2.7.0."},
            {"role": "assistant", "content": "Confirmed, v2.7.0 is live."},
            {"role": "user", "content": "Correction: the deploy version is v2.7.1 now."},
            {"role": "assistant", "content": "Updated, v2.7.1 is live."},
            {"role": "user", "content": "Final correction: the deploy version is v2.8.0, v2.7.1 was rolled back."},
            {"role": "assistant", "content": "Understood, v2.8.0 is the live version."}]
    msgs += _filler(8)
    msgs.append({"role": "user", "content": "Which version is live?"})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    text = json.dumps(out, ensure_ascii=False)
    check("T83 supersession 3 changes", "pipeline", text,
          ["v2.8.0"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"stale v2.7.0: {'v2.7.0' in text} | stale v2.7.1: {'v2.7.1' in text}")

    # T84: contradictory facts in the SAME message (observe which wins).
    msgs = [{"role": "user", "content": "The price is 19.99. Actually no, the price is 24.99. Final answer: 24.99."}]
    msgs += _filler(10)
    msgs.append({"role": "user", "content": "What is the price?"})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    text = json.dumps(out, ensure_ascii=False)
    observe("T84 contradiction same message", "pipeline", text,
            count_tokens(json.dumps(msgs, ensure_ascii=False)),
            note="19.99 kept: %s | 24.99 kept: %s" % ("19.99" in text, "24.99" in text))

    # T85: second-round summarization at extreme budget 50 — the budget
    # is a contract (the old last-resort returned 68 tokens) AND both
    # facts must survive it.
    msgs = [{"role": "user", "content": "What is the deploy status?"},
            {"role": "assistant", "content": "Deploy status: version v2.7.1 live, trace_id=tx-r4-5, 0 errors."}]
    msgs += _filler(10)
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    out2, stats2 = smart_pipeline(out1, budget=50, keep_recent=2)
    check("T85 second-round budget 50", "pipeline", json.dumps(out2, ensure_ascii=False),
          ["v2.7.1", "tx-r4-5"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"out={stats2['stage3_compact']} tok (budget 50)")
    n_out = count_messages(out2)
    status = "PASS" if n_out <= 50 else "FAIL"
    RESULTS.append(("T85b budget 50 respected", "pipeline", count_messages(out1), n_out, status,
                    [] if status == "PASS" else ["over budget"], f"out={n_out} tok"))
    print(f"[{status}] T85b budget 50 respected: out={n_out} tok")

    # T86: second-round summarization with tool messages.
    msgs = [{"role": "user", "content": "Check the deploy."},
            {"role": "tool", "content": "deploy check: version v2.7.1 live, trace_id=tx-r4-6, errors 0, latency 120ms."},
            {"role": "assistant", "content": "Deploy is live on v2.7.1."}]
    msgs += _filler(10)
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    out2, stats2 = smart_pipeline(out1, budget=200, keep_recent=2)
    check("T86 second-round with tool msgs", "pipeline", json.dumps(out2, ensure_ascii=False),
          ["v2.7.1", "tx-r4-6"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats2['saved_pct']}%")

    # T87: rank_chunks with duplicate / identical chunks.
    answer = "the reset code is 48151623, use it to unlock the account"
    chunks = [answer, answer, answer,
              "unrelated chunk about cats and dogs with no numbers",
              "another chunk about the weather in Berlin 2026"]
    verbatim, compressed = rank_chunks(chunks, "What is the reset code?", keep_verbatim=2)
    status = "PASS" if answer in verbatim else "FAIL"
    RESULTS.append(("T87 rank duplicate chunks", "rank", count_tokens("\n".join(chunks)),
                    count_tokens("\n".join(verbatim)), status,
                    [] if status == "PASS" else ["answer not verbatim"],
                    f"verbatim={len(verbatim)}"))
    print(f"[{status}] T87 rank duplicate chunks: answer in verbatim: {answer in verbatim}")

    # T88: numbers in different formats must never read as status codes.
    # Direct assertions on the classifier (the pipeline check below can
    # only see the ledger when the sentence is dropped).
    _fmt_cases = [
        ("The log shows 429 000 requests processed today.", []),
        ("We have 1 429 active users on the platform today.", []),
        ("The batch processed 2,500 records and 1,000 retries.", []),
        ("Scale is 1e3 requests per second, about 1000 total.", []),
        ("Error 429 from the API, retry after 60 seconds.", ["429"]),
        ("a 500 error occurred during the deploy.", ["500"]),
        ("Got HTTP 500 on checkout, and error 429 from the API.", ["500", "429"]),
        ("429 5 requests failed.", ["429"]),
        ("status: 500, retry in 30 seconds.", ["500"]),
    ]
    _fmt_bad = []
    for _text, _want in _fmt_cases:
        _got = [m.group(0) for m in re.finditer(r"\d{3,}", _text) if _is_status_code(_text, m)]
        if _got != _want:
            _fmt_bad.append((_text[:40], _got, _want))
    status = "PASS" if not _fmt_bad else "FAIL"
    RESULTS.append(("T88 number formats vs code guard", "classifier", 0, 0, status,
                    [str(b) for b in _fmt_bad], f"{len(_fmt_cases) - len(_fmt_bad)}/{len(_fmt_cases)} correct"))
    print(f"[{status}] T88 number formats vs code guard: {len(_fmt_cases) - len(_fmt_bad)}/{len(_fmt_cases)} correct" + (f" BAD={_fmt_bad}" if _fmt_bad else ""))
    # Pipeline level: no phantom "error code: 429" may appear.
    msgs = [{"role": "user", "content": "The log shows 429 000 requests processed today, zero errors."},
            {"role": "assistant", "content": "Good, 429 000 requests with no failures."}]
    msgs += _filler(20)
    out, stats = smart_pipeline(msgs, budget=200, keep_recent=2)
    text = json.dumps(out, ensure_ascii=False)
    status = "PASS" if "error code: 429" not in text else "FAIL"
    RESULTS.append(("T88b pipeline space thousands", "pipeline", count_messages(msgs),
                    count_messages(out), status,
                    [] if status == "PASS" else ["phantom error code: 429"], ""))
    print(f"[{status}] T88b pipeline space thousands: phantom present: {'error code: 429' in text}")

    # T89: the latent "max_tokens 512" case — a measurement field without
    # "=" still reads as a status code (round 3 noted it, did not fix it).
    _meas_cases = [
        ("The harness uses max_tokens 512 and temperature 0 for the eval.", []),
        ("Set the limit 429 for the retry budget and the timeout 500 for the queue.", []),
        ("The error rate is 429 per minute.", []),
        ("The limit was 429 for the retry budget.", []),
        ("The timeout: 500 for the queue.", []),
        ("The status is 500 on checkout.", ["500"]),
        ("The code is 429 for this endpoint.", ["429"]),
        ("500 errors occurred during the deploy.", []),
        ("Version 4.29 released with 512 fixes.", []),
    ]
    _meas_bad = []
    for _text, _want in _meas_cases:
        _got = [m.group(0) for m in re.finditer(r"\d{3,}", _text) if _is_status_code(_text, m)]
        if _got != _want:
            _meas_bad.append((_text[:40], _got, _want))
    status = "PASS" if not _meas_bad else "FAIL"
    RESULTS.append(("T89 measurement field no equals", "classifier", 0, 0, status,
                    [str(b) for b in _meas_bad], f"{len(_meas_cases) - len(_meas_bad)}/{len(_meas_cases)} correct"))
    print(f"[{status}] T89 measurement field no equals: {len(_meas_cases) - len(_meas_bad)}/{len(_meas_cases)} correct" + (f" BAD={_meas_bad}" if _meas_bad else ""))
    msgs = [{"role": "user", "content": "The harness uses max_tokens 512 and temperature 0 for the eval."},
            {"role": "assistant", "content": "Yes, max_tokens 512 with temp 0, that is the eval setup."}]
    msgs += _filler(20)
    out, stats = smart_pipeline(msgs, budget=200, keep_recent=2)
    text = json.dumps(out, ensure_ascii=False)
    status = "PASS" if "error code: 512" not in text else "FAIL"
    RESULTS.append(("T89b pipeline max_tokens 512", "pipeline", count_messages(msgs),
                    count_messages(out), status,
                    [] if status == "PASS" else ["phantom error code: 512"], ""))
    print(f"[{status}] T89b pipeline max_tokens 512: phantom present: {'error code: 512' in text}")

    # T90: extremely long URLs in RAG chunks.
    long_url = "https://docs.example.com/" + "a" * 400 + "/reset?token=abc123"
    chunk = ("Documentation page: " + long_url +
             " — the page explains the reset flow. The reset code is 48151623.")
    trunc_case("T90a long URL truncate", chunk, ["48151623"],
               query="What is the reset code?", max_tokens=100)
    chunks = [chunk, "unrelated prose about cats with no numbers at all, just a story"]
    verbatim, compressed = rank_chunks(chunks, "What is the reset code?", keep_verbatim=1)
    status = "PASS" if chunk in verbatim else "FAIL"
    RESULTS.append(("T90b long URL rank", "rank", count_tokens("\n".join(chunks)),
                    count_tokens("\n".join(verbatim)), status,
                    [] if status == "PASS" else ["answer chunk compressed"], ""))
    print(f"[{status}] T90b long URL rank: answer chunk verbatim: {chunk in verbatim}")

    # T91: pure-noise spaceless text — graceful degradation, no crash, in budget.
    noise = "q" * 10000
    out = smart_truncate(noise, max_tokens=100)
    status = "PASS" if count_tokens(out) <= 100 else "FAIL"
    RESULTS.append(("T91a spaceless noise truncate", "truncate", count_tokens(noise),
                    count_tokens(out), status, [] if status == "PASS" else ["over budget"],
                    f"out={count_tokens(out)} tok"))
    print(f"[{status}] T91a spaceless noise truncate: out={count_tokens(out)} tok (budget 100)")
    try:
        out, stats = smart_pipeline([{"role": "user", "content": noise},
                                     {"role": "assistant", "content": "Got it."}],
                                    budget=200, keep_recent=1)
        status = "PASS" if stats["stage3_compact"] <= 200 else "FAIL"
        RESULTS.append(("T91b spaceless noise pipeline", "pipeline", count_messages([{"role": "user", "content": noise}]),
                        stats["stage3_compact"], status,
                        [] if status == "PASS" else ["over budget"], f"out={stats['stage3_compact']} tok"))
        print(f"[{status}] T91b spaceless noise pipeline: out={stats['stage3_compact']} tok (budget 200)")
    except Exception as e:  # noqa: BLE001 - the point is it must not raise
        RESULTS.append(("T91b spaceless noise pipeline", "pipeline", 0, 0, "FAIL",
                        [f"raised {type(e).__name__}"], ""))
        print(f"[FAIL] T91b spaceless noise pipeline: raised {type(e).__name__}: {e}")

    # T92: Unicode / emoji-heavy content.
    msgs = [{"role": "user", "content": "🚨 Deploy failed! 🚨 error 503 on checkout, trace_id=tx-emoji-1 😱"},
            {"role": "assistant", "content": "😢 Investigating the 503 now, will update soon 🔍"}]
    msgs += _filler(8)
    out, stats = smart_pipeline(msgs, budget=300, keep_recent=2)
    check("T92 emoji facts", "pipeline", json.dumps(out, ensure_ascii=False),
          ["503", "tx-emoji-1"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T93: quartile anchors — a uniform 200-row table, fact at row 150
    # (the 3rd quartile). The old anchors (first/middle/last + head/tail)
    # never reached it; the five-number summary does.
    rows = [{"user_id": f"user_{10000+i}", "email": f"user{10000+i}@example.com",
             "status": "active", "country": "US", "tier": "free"} for i in range(200)]
    rows[150] = {"user_id": "user_10150", "email": "user10150@example.com",
                 "status": "active", "country": "FR", "tier": "premium"}
    text = json.dumps({"columns": ["user_id", "email", "status", "country", "tier"],
                       "row_count": 200, "rows": rows})
    trunc_case("T93 quartile row survives", text, ["user10150@example.com"],
               query="What is the email of user 10150?", max_tokens=400)

    # T94: ledger junk — a field NAME is not a fact (only its value is),
    # and a sentence-initial capitalised word is not a name.
    _led = _ledger_candidates(
        "Deploy status: version v2.7.1 live, trace_id=tx-9f31, 0 errors.\n"
        "Follow-up question 0 about the dashboard widgets and settings?",
        Counter(re.findall(r"[A-Za-z]{4,}",
                           "Deploy status version live trace_id errors Follow-up question dashboard widgets settings".lower())))
    _led_toks = [t for _, t in _led]
    status = "PASS" if ("tx-9f31" in _led_toks and "trace_id" not in _led_toks
                        and "Follow" not in _led_toks) else "FAIL"
    RESULTS.append(("T94 ledger no junk candidates", "ledger", 0, 0, status,
                    [] if status == "PASS" else [f"candidates={_led_toks}"], f"candidates={_led_toks}"))
    print(f"[{status}] T94 ledger no junk candidates: {_led_toks}")

    # T95: compact ledger — at a 16-token summary cap the labeled form
    # cannot hold two facts, but the compact bare-token line can.
    msgs = [{"role": "user", "content": "What is the deploy status?"},
            {"role": "assistant", "content": "Deploy status: version v2.7.1 live, trace_id=tx-r4-5, 0 errors."}]
    msgs += _filler(10)
    out1, _ = smart_pipeline(msgs, budget=400, keep_recent=2)
    s16 = fact_aware_summary(out1[:1], max_tokens=16)
    check("T95 compact ledger tiny cap", "summary", s16,
          ["v2.7.1", "tx-r4-5"], count_tokens(out1[0]["content"]))

    # T96: last-resort budget guarantee — compact_history must return
    # within budget even when the tail alone exceeds it.
    msgs = [{"role": "user", "content": "[earlier conversation summarized]\n- assistant: Deploy status: version v2.7.1 live, trace_id=tx-r4-5, 0 errors."},
            {"role": "user", "content": "Follow-up question 9 about the dashboard widgets and settings?"},
            {"role": "assistant", "content": "Here is a long answer 9 about the dashboard with details and more text to fill the context window."}]
    out, saved = compact_history(msgs, max_tokens=50, keep_recent=2)
    n_out = count_messages(out)
    status = "PASS" if n_out <= 50 else "FAIL"
    RESULTS.append(("T96 last-resort budget guarantee", "compact", count_messages(msgs), n_out, status,
                    [] if status == "PASS" else ["over budget"], f"out={n_out} tok vs budget 50"))
    print(f"[{status}] T96 last-resort budget guarantee: out={n_out} tok vs budget 50")

    # T97: _representative tie-break — uniform rows, nothing stands out:
    # the representative is the MIDDLE element, not the first (the first
    # is already an anchor, so it adds no coverage).
    _lst = [{"id": i, "v": f"val-{i}"} for i in range(10)]
    _rep = _representative(_lst)
    status = "PASS" if _rep == _lst[5] else "FAIL"
    RESULTS.append(("T97 representative is middle on ties", "trim", 0, 0, status,
                    [] if status == "PASS" else [f"rep={_rep}"], f"rep={_rep}"))
    print(f"[{status}] T97 representative is middle on ties: rep={_rep}")

    # T98: bare scores are ledger facts — "24 of 24" and "74.1 percent".
    msgs = [{"role": "assistant", "content": "Re-ran on MiniMax-M2.7: raw 23 of 24, TokenSlim 24 of 24, Headroom 24 of 24, zero empty outputs."},
            {"role": "assistant", "content": "Dry-run token totals: raw 35,413, TokenSlim 9,167 at minus 74.1 percent."}]
    msgs += _filler(10)
    out, stats = smart_pipeline(msgs, budget=200, keep_recent=2)
    check("T98 bare scores pinned", "pipeline", json.dumps(out, ensure_ascii=False),
          ["24 of 24", "74.1"], count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # T99: spend the leftover — a uniform table trimmed to 400 tokens
    # must use most of its budget (the old char estimate returned 168).
    out = smart_truncate(text, max_tokens=400)
    n_out = count_tokens(out)
    status = "PASS" if n_out >= 240 else "FAIL"
    RESULTS.append(("T99 budget actually spent", "truncate", count_tokens(text), n_out, status,
                    [] if status == "PASS" else [f"only {n_out}/400 tok used"], f"{n_out}/400 tok used"))
    print(f"[{status}] T99 budget actually spent: {n_out}/400 tok used")

    # --- ROUND 5: top-signal must not evict the last anchor ------------------
    # T100: 100 uniform code-search results; one middle item carries the
    # extreme numeric score (top-signal via odd-one-out), the last item's
    # sha is the fact. The old code replaced the last kept slot with the
    # top-signal row, dropping the last anchor outright. The guarantee
    # is the ANCHOR: at a tight budget the top-signal row is best-effort
    # (it joins when room allows — see T100b), the anchor is not.
    import hashlib
    items = []
    for i in range(100):
        score = 97.22 if i == 37 else round(10.0 + (i % 17) * 0.53, 2)
        items.append({
            "path": f"src/rate_limiting_middleware/handler_{i}.py",
            "sha": hashlib.sha1(f"item-{i}".encode()).hexdigest(),
            "url": f"https://github.com/apache/spark/blob/main/src/handler_{i}.py",
            "score": score,
            "repository": {"full_name": "apache/spark"},
            "text_matches": [{"fragment": "def rate_limiting_middleware(request):\n    # Implementation\n    return response",
                              "matches": [{"text": "rate limiting middleware", "indices": [4, 28]}]}],
        })
    trunc_case("T100 top-signal keeps last anchor", json.dumps({"items": items}),
               [items[99]["sha"]], max_tokens=400)
    # T100b: same list, generous budget — now the top-signal row joins
    # and both shas survive.
    trunc_case("T100b top-signal joins when room allows", json.dumps({"items": items}),
               [items[99]["sha"], items[37]["sha"]], max_tokens=800)

    # --- ROUND 5: tree sample covers the quartile positions ------------------
    # T101: a 420-leaf filesystem tree; the fact is the leaf at 3n//4.
    # The quantile grid alone lands one off (round(6*(n-1)/8) = 314 while
    # 3n//4 = 315), so the sample must include the five-number summary.
    tree = {"path": "src", "children": []}
    for d in range(21):
        node = {"path": f"src/mod{d:02d}", "children": [
            {"path": f"src/mod{d:02d}/file{f:02d}.py"} for f in range(20)]}
        tree["children"].append(node)
    leaf_paths = [f"src/mod{d:02d}/file{f:02d}.py"
                  for d in range(21) for f in range(20)]
    trunc_case("T101 tree quartile leaf survives",
               json.dumps(tree), [leaf_paths[315], leaf_paths[210], leaf_paths[0]],
               max_tokens=400)

    # --- ROUND 5: multi-turn tool-call chains, interleaved results -----------
    # T102: a fact that only lives in an early tool result of a long
    # interleaved chain must survive compaction (rescue note or tail).
    msgs = [{"role": "user", "content": "Debug the failed payment flow end to end."},
            {"role": "assistant", "content": "I will check the payment service logs first."},
            {"role": "tool", "content": "payment service log: ERROR trace_id=tx-chain-7f31 payment declined for order 4812"},
            {"role": "assistant", "content": "Found the failing trace. Now checking the database."},
            {"role": "tool", "content": "db query ok: 200 rows returned in 41ms"},
            {"role": "assistant", "content": "Database looks fine. Checking the gateway next."},
            {"role": "tool", "content": "gateway probe ok: latency 88ms, no errors"}]
    for i in range(12):
        msgs.append({"role": "user", "content": f"Follow-up {i}: what about the dashboard metrics and the weekly report?"})
        msgs.append({"role": "assistant", "content": f"Answer {i}: the dashboard shows normal traffic and the weekly report is on track with several paragraphs of detail."})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    check("T102 interleaved tool chain fact", "pipeline",
          json.dumps(out, ensure_ascii=False), ["tx-chain-7f31"],
          count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 5: one very long single message over budget -------------------
    # T103: a single 3000-token tool message with the fact buried in the
    # middle; the pipeline must keep it (truncate keeps signal lines).
    mid = "TRACE tx-longmsg-88: payment gateway timeout after 30s, retry 3"
    filler_lines = [f"filler log line {i}: heartbeat ok, worker-3, seq={i}, all systems nominal" for i in range(120)]
    filler_lines.insert(60, mid)
    msgs = [{"role": "user", "content": "What failed in the gateway?"},
            {"role": "tool", "content": "\n".join(filler_lines)},
            {"role": "user", "content": "So what was the failing trace?"}]
    out, stats = smart_pipeline(msgs, budget=600, keep_recent=2)
    check("T103 long single message fact", "pipeline",
          json.dumps(out, ensure_ascii=False), ["tx-longmsg-88"],
          count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 5: mixed code + prose history ----------------------------------
    # T104: code blocks and prose interleave; the fact is a function name
    # in code plus a number in prose — both must survive a tight budget.
    msgs = [{"role": "user", "content": "Why is checkout slow?"},
            {"role": "assistant", "content": "The profiler points at `calculate_totals` — it runs 412ms per call, 9x slower than the 45ms budget."},
            {"role": "tool", "content": "\n".join(
                [f"def helper_{i}(x):\n    return x + {i}" for i in range(30)])},
            {"role": "user", "content": "Can you confirm the numbers?"}]
    for i in range(10):
        msgs.append({"role": "user", "content": f"Follow-up {i}: how is the refactor going and what is left?"})
        msgs.append({"role": "assistant", "content": f"Answer {i}: the refactor is progressing with several paragraphs of status detail and next steps."})
    out, stats = smart_pipeline(msgs, budget=400, keep_recent=2)
    check("T104 mixed code+prose facts", "pipeline",
          json.dumps(out, ensure_ascii=False), ["calculate_totals", "412ms"],
          count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={stats['saved_pct']}%")

    # --- ROUND 5: RAG near-duplicate chunks differing by one digit -----------
    # T105: two chunks are lexically identical except one digit (the
    # answer). A lexical ranker cannot tell them apart, so it must keep
    # BOTH variants in the verbatim set — dropping one by lottery is a
    # coin-flip on the right answer.
    chunks = ["The rate limit is 100 requests per minute for the free tier, enforced per API key.",
              "The rate limit is 200 requests per minute for the free tier, enforced per API key.",
              "Billing is monthly and invoices are sent on the first of each month.",
              "Support hours are 9 to 5 on weekdays, excluding public holidays.",
              "The dashboard shows usage graphs, error rates and latency percentiles.",
              "Webhooks retry three times with exponential backoff before failing.",
              "API keys can be rotated from the settings page without downtime.",
              "Data retention is 90 days for logs and one year for billing records."]
    verbatim, compressed = rank_chunks(chunks, "what is the rate limit", keep_verbatim=4)
    both = ("100 requests per minute" in " ".join(verbatim)
            and "200 requests per minute" in " ".join(verbatim))
    status = "PASS" if both else "FAIL"
    RESULTS.append(("T105 near-duplicate digit variants kept", "rank",
                    count_tokens("\n".join(chunks)),
                    count_tokens("\n".join(verbatim)), status,
                    [] if status == "PASS" else ["one variant dropped"],
                    f"verbatim={[chunks.index(x) for x in verbatim]}"))
    print(f"[{status}] T105 near-duplicate digit variants kept: "
          f"verbatim={[chunks.index(x) for x in verbatim]} (expect both 0 and 1)")

    # --- ROUND 5: last-resort trim must be signal-aware ----------------------
    # T106: the fact sits mid-list in the LARGEST (most recent) tool
    # message and the budget forces compact_history's last resort (all
    # messages are recent, so nothing can be summarized away). The old
    # blind head+tail cut deleted it; the signal-aware trim keeps the
    # positional anchors, including the median path.
    paths = [f"src/services/worker_{i:02d}.py" for i in range(60)]
    paths[30] = "src/services/payment_processor.py"
    msgs = [{"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "What did the file search find?"},
            {"role": "tool", "content": json.dumps({"total_matches": 60, "matches": [
                {"path": p, "type": "file", "size": 12000 + i} for i, p in enumerate(paths)]})},
            {"role": "tool", "content": "database check ok: 200 rows in 41ms"}]
    out, saved = compact_history(msgs, max_tokens=200, keep_recent=6)
    check("T106 last-resort keeps median path", "compact",
          json.dumps(out, ensure_ascii=False), ["src/services/payment_processor.py"],
          count_tokens(json.dumps(msgs, ensure_ascii=False)),
          note=f"saved={saved} tok")

    print("\n===== SUMMARY =====")
    fails = [r for r in RESULTS if r[4] == "FAIL"]
    print(f"total {len(RESULTS)} | PASS {sum(1 for r in RESULTS if r[4]=='PASS')} | "
          f"FAIL {len(fails)} | OBSERVE {sum(1 for r in RESULTS if r[4]=='OBSERVE')}")
    for r in fails:
        print(f"  FAIL {r[0]} missing={r[5]}")

    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
