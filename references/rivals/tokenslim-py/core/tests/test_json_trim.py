"""Regression tests: smart_truncate must preserve facts inside long
single-line JSON dumps (issue: on Headroom's own proof-table inputs,
TokenSlim kept only 6/18 facts because the line-based truncator dropped
the middle of one-line JSON payloads).

These are unittest cases (so CI runs them), not standalone scripts.
They must pass both with tiktoken and with the chars/4 estimator
(TOKENSLIM_NO_TIKTOKEN=1).
"""

import json
import unittest

from tokenslim import count_tokens, smart_truncate


def _sre_like_array(n=200, error_at=100):
    """Single-line JSON array shaped like the SRE log-entries payload:
    many objects with id/trace_id/message, one buried ERROR in the middle."""
    entries = []
    for i in range(n):
        if i == error_at:
            entries.append({
                "timestamp": "2024-01-15T10:42:00Z",
                "level": "ERROR",
                "service": "payment-service",
                "message": "Connection refused to payment-service:8080 - ECONNREFUSED",
                "trace_id": "trace-mid-9f3a7c2e1b4d",
                "metadata": {"host": "pod-payment-service-3", "region": "us-east-1"},
            })
        else:
            entries.append({
                "timestamp": f"2024-01-15T10:{i % 60:02d}:00Z",
                "level": "INFO" if i % 7 else "WARN",
                "service": "api-gateway",
                "message": "Request processed successfully",
                "trace_id": f"trace-{i:04d}-aaaa0000bbbb",
                "metadata": {"host": "pod-api-gateway-1", "region": "us-east-1"},
            })
    return json.dumps({"total_hits": n * 10, "returned": n, "entries": entries})


def _wide_object(n_keys=100, fact_key_at=50):
    """Single-line JSON object with many keys; the load-bearing key sits
    in the middle."""
    obj = {}
    for i in range(n_keys):
        obj[f"field_{i:03d}"] = (
            f"filler detail number {i} for the record, nothing special here, "
            f"just routine payload text to make the object large"
        )
    keys = list(obj.keys())
    middle = keys[fact_key_at]
    obj = {k: ({"error_code": "E-5042", "trace_id": "tx-mid-9876"}
               if k == middle else v) for k, v in obj.items()}
    return json.dumps(obj), "tx-mid-9876"


class TestJsonTrim(unittest.TestCase):
    def test_middle_error_trace_id_survives(self):
        text = _sre_like_array()
        self.assertGreater(count_tokens(text), 400)
        out = smart_truncate(text, 400)
        self.assertLessEqual(count_tokens(out), 400)
        self.assertIn("trace-mid-9f3a7c2e1b4d", out)
        # The output is still JSON (plus one elision-marker line).
        body = out.split("\n...[")[0]
        parsed = json.loads(body)
        self.assertIn("entries", parsed)
        levels = [e["level"] for e in parsed["entries"]
                  if isinstance(e, dict) and "level" in e]
        self.assertIn("ERROR", levels)

    def test_middle_key_survives_in_wide_object(self):
        text, fact = _wide_object()
        self.assertGreater(count_tokens(text), 400)
        out = smart_truncate(text, 400)
        self.assertLessEqual(count_tokens(out), 400)
        self.assertIn(fact, out)
        self.assertIn("E-5042", out)

    def test_non_json_log_unchanged(self):
        # Non-JSON text keeps exactly the old behavior: head + tail +
        # the buried ERROR line.
        lines = []
        for i in range(250):
            if i == 125:
                lines.append(
                    "2026-11-28T10:42:00Z worker-2 ERROR gateway timeout "
                    "id=12042 trace_id=tx012-0042 latency_ms=912"
                )
            else:
                lines.append(
                    f"2026-11-28T10:{i % 60:02d}:{(i * 7) % 60:02d}Z worker-{i % 6} "
                    f"INFO idempotency id=120{i:02d} trace_id=tx000-{i:04d} "
                    f"latency_ms={(i * 37) % 900 + 5}"
                )
        text = "\n".join(lines)
        out = smart_truncate(text, 400)
        self.assertLessEqual(count_tokens(out), 400)
        self.assertIn("trace_id=tx012-0042", out)
        self.assertIn("trace_id=tx000-0000", out)  # head line kept
        self.assertIn("trace_id=tx000-0249", out)  # tail line kept

    def test_short_json_is_untouched(self):
        text = json.dumps({"a": 1, "items": [{"id": 1, "x": "y"}]})
        self.assertEqual(smart_truncate(text, 400), text)

    def test_invalid_json_falls_back_to_lines(self):
        text = "{not json at all}\n" + "filler line\n" * 200
        out = smart_truncate(text, 400)
        self.assertLessEqual(count_tokens(out), 400)
        self.assertIn("{not json at all}", out)


if __name__ == "__main__":
    unittest.main()
