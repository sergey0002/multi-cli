"""REALISTIC benchmark: a believable coding-agent transcript (varied tool
outputs, one repeated re-read, RAG chunks, tool schemas) measured with
exact tiktoken counting. Each optimization step is measured separately
(ablation) so the real contribution of each technique is visible.

Run:
    python tests/benchmark_real.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from tokenslim import (
    TokenCache,
    audit,
    compact_history,
    compress,
    count_messages,
    count_tokens,
    suggestions,
    truncate_text,
)

# --- realistic transcript ----------------------------------------------------

SYSTEM = """You are FixBot, a senior debugging agent for a Python web service.
Rules:
- Read the relevant code before proposing a fix.
- Run tests after edits and report pass/fail counts.
- Be concise; never paste whole files back to the user.
"""

TOOL_SCHEMAS = [
    {"name": "read_file", "description": "Read a file from the repo. Returns full contents with line numbers. Use for inspecting source before edits.", "params": {"path": "string"}},
    {"name": "grep", "description": "Search the repo for a regex pattern. Returns matching lines with file:line prefixes and 2 lines of context.", "params": {"pattern": "string", "path": "string"}},
    {"name": "run_tests", "description": "Run the pytest suite and return the output including failures and tracebacks.", "params": {"subset": "string"}},
]

SRC_FILE = "\n".join([
    "import logging",
    "from datetime import datetime, timedelta",
    "",
    "log = logging.getLogger(__name__)",
    "",
    "class SessionManager:",
    '    """Manages user sessions with TTL-based expiry."""',
    "",
    "    def __init__(self, ttl_seconds=3600):",
    "        self.ttl = timedelta(seconds=ttl_seconds)",
    "        self._sessions = {}",
    "",
    "    def create(self, user_id):",
    "        token = self._new_token()",
    "        self._sessions[token] = {'user': user_id, 'created': datetime.utcnow()}",
    "        return token",
    "",
    "    def validate(self, token):",
    "        session = self._sessions.get(token)",
    "        if session is None:",
    "            return None",
    "        if datetime.utcnow() - session['created'] > self.ttl:",
    "            log.info('session expired for user %s', session['user'])",
    "            self._sessions.pop(token, None)",
    "            return None",
    "        return session",
    "",
    "    def refresh(self, token):",
    "        session = self._sessions.get(token)",
    "        if session is None:",
    "            raise KeyError('unknown session')",
    "        session['created'] = datetime.utcnow()",
    "        return token",
    "",
    "    def _new_token(self):",
    "        import secrets",
    "        return secrets.token_urlsafe(32)",
]) * 2  # a realistic ~70-line file

GREP = "\n".join([
    "src/auth/session.py:12:    def create(self, user_id):",
    "src/auth/session.py:16:    def validate(self, token):",
    ">         session = self._sessions.get(token)",
    "src/auth/middleware.py:41:        session = SESSIONS.validate(token)",
    "src/auth/middleware.py:42:        if session is None:",
    "src/api/routes.py:88:        user = session['user']",
    ">         if session.get('locked'):",
    "tests/test_session.py:7:def test_expiry():",
    "tests/test_session.py:15:def test_refresh_unknown():",
    "src/auth/session.py:27:        session['created'] = datetime.utcnow()",
    "src/auth/session.py:29:        return token",
    "docs/auth.md:31:Sessions expire after one hour by default.",
    "docs/auth.md:44:Refresh extends the session TTL.",
    "src/api/deps.py:12:        session = request.state.session",
    "src/api/deps.py:19:        session.save()",
] + ["src/auth/migrations/00{:02d}_sessions.py:5:# session table".format(i) for i in range(8)])

PYTEST = "\n".join(
    ["tests/test_session.py::test_create PASSED",
     "tests/test_session.py::test_validate_ok PASSED"]
    + ["tests/test_session.py::test_expiry_{} FAILED".format(i) for i in range(6)]
    + ["    assert session is None",
       "    >       assert session is None",
       "E       assert <Session user='u1'> is None",
       "E       +  where <Session user='u1'> = SESSIONS.validate('tok1')",
       "src/auth/session.py:22: AssertionError",
       "=== 6 failed, 14 passed in 2.31s ==="]
    + ["tests/test_session.py::test_case_{} PASSED".format(i) for i in range(12)])

API_JSON = '{"ok": true, "data": {"p95_ms": 42, "p99_ms": 118, "errors_5xx": 0, "requests": 128451, "endpoints": ["/api/v2/items", "/api/v2/users", "/api/v2/orders"]}}'

RAG = [
    "Session TTL handling: sessions expire one hour after creation. The validate() method checks expiry lazily and deletes stale entries on access. Refresh extends the created timestamp to now. Please note that it is important to note that expired sessions raise no error, they simply return None to callers.",
    "Middleware ordering: the auth middleware runs before rate limiting. It calls SESSIONS.validate(token) and attaches the result to request.state.session. When validation fails the middleware returns 401 without further processing. Kindly ensure that new middleware is registered after auth.",
    "Testing conventions: integration tests live in tests/, use pytest fixtures from conftest.py, and never hit the real network. Basically every session test should construct a SessionManager with a tiny TTL (for example ttl_seconds=0) to exercise expiry paths deterministically.",
]

def transcript():
    msgs = [{"role": "system", "content": SYSTEM}]
    turns = [
        ("user", "Login returns 200 but the session is dead immediately after. Fix it."),
        ("tool", GREP),
        ("assistant", "Found session handling in src/auth/session.py. Reading the file."),
        ("tool", SRC_FILE),
        ("assistant", "The TTL check looks correct; suspecting clock skew between workers."),
        ("user", "Check the test suite."),
        ("tool", PYTEST),
        ("assistant", "6 expiry tests fail. Reading the session file again to double-check."),
        ("tool", SRC_FILE),  # realistic re-read of the same file
        ("assistant", "It is identical; the bug must be in the middleware ordering."),
        ("user", "And check the latency impact while you're at it."),
        ("tool", API_JSON),
        ("assistant", "p95 is 42ms, fine. Proposing a fix in middleware.py now."),
    ]
    for role, content in turns:
        msgs.append({"role": role, "content": content})
    # RAG retrieval attached to the last turn (as many frameworks do)
    for i, chunk in enumerate(RAG):
        msgs.append({"role": "tool", "content": "[retrieved doc {}] ".format(i) + chunk})
    return msgs

TOOLS = TOOL_SCHEMAS

# --- ablation ----------------------------------------------------------------

def run(label, msgs, transform=None):
    before = count_messages(msgs) + sum(count_tokens(str(t)) for t in TOOLS)
    t0 = time.perf_counter()
    if transform:
        msgs = transform(msgs)
    after = count_messages(msgs) + sum(count_tokens(str(t)) for t in TOOLS)
    dt = time.perf_counter() - t0
    pct = 100 * (before - after) / before
    print("{:38s} {:8d} -> {:8d} tok   -{:5.1f}%   {:5.2f}s".format(label, before, after, pct, dt))
    return msgs, before, after


def step_cache(msgs):
    cache = TokenCache()
    out = []
    for m in msgs:
        if m["role"] == "tool" and cache.get(m["content"]) is not None:
            out.append({**m, "content": "[cached: identical to earlier tool result]"})
        else:
            cache.put(m["content"], True)
            out.append(m)
    return out


def step_truncate(msgs):
    return [{**m, "content": truncate_text(m["content"], max_tokens=400)} if m["role"] == "tool" else m for m in msgs]


def step_compress_rag(msgs):
    return [{**m, "content": "[retrieved doc" in m["content"] and compress(m["content"], rate=0.75) or m["content"]} for m in msgs]


def step_compact(msgs):
    out, _ = compact_history(msgs, max_tokens=2500, keep_recent=8)
    return out


def main():
    msgs = transcript()
    print("=== REALISTIC coding-agent transcript, exact tiktoken counting ===\n")
    report = audit(msgs, TOOLS)
    print("baseline: {} messages, {} tokens total (tool results: {}, schemas: {})".format(
        report["message_count"], report["total_tokens"], report["tool_result_tokens"], report["tool_schema_tokens"]))
    print("audit tips:", *["  - " + s for s in suggestions(report)], sep="\n")
    print()

    run("0. raw transcript", transcript())
    _, _, a1 = run("1. + cache repeated tool calls", transcript(), step_cache)
    _, _, a2 = run("2. + truncate tool outputs (400 tok)", transcript(), lambda m: step_truncate(step_cache(m)))
    _, _, a3 = run("3. + compress RAG chunks (0.75)", transcript(), lambda m: step_compress_rag(step_truncate(step_cache(m))))
    _, _, a4 = run("4. + compact history (2500 tok)", transcript(), lambda m: step_compact(step_compress_rag(step_truncate(step_cache(m)))))
    print("\nFull pipeline: {:.1f}% fewer tokens vs raw".format(100 - 100 * a4 / (count_messages(transcript()) + sum(count_tokens(str(t)) for t in TOOLS))))


if __name__ == "__main__":
    main()
