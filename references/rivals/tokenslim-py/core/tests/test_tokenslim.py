import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tokenslim import (
    TokenCache,
    allocate,
    audit,
    compress,
    compact_history,
    count_messages,
    count_tokens,
    dump_compact,
    elide_old_tool_results,
    select,
    suggestions,
    truncate_json,
    truncate_lines,
    truncate_text,
)

LONG = "\n".join("log line {} with some detail text".format(i) for i in range(500))


class TestCounter(unittest.TestCase):
    def test_count_tokens_nonempty(self):
        self.assertGreater(count_tokens("hello world, this is a test"), 0)

    def test_count_tokens_empty(self):
        self.assertEqual(count_tokens(""), 0)

    def test_count_messages_overhead(self):
        msgs = [{"role": "user", "content": "hi"}]
        self.assertEqual(count_messages(msgs), 4 + count_tokens("hi"))


class TestCompressor(unittest.TestCase):
    def test_shorter(self):
        src = "Please basically just send me the full report and I think it is very important to note that the numbers matter."
        out = compress(src, rate=0.5)
        self.assertLess(count_tokens(out), count_tokens(src))

    def test_protected_terms_survive(self):
        out = compress("Send the OAuth token to the server please.", rate=0.3, protected={"OAuth"})
        self.assertIn("OAuth", out)

    def test_code_lines_kept(self):
        src = "run this:\n    total = sum(values)\nand tell me basically the result"
        out = compress(src, rate=0.5)
        self.assertIn("total = sum(values)", out)


class TestTruncator(unittest.TestCase):
    def test_text_budget(self):
        out = truncate_text(LONG, max_tokens=100)
        self.assertLessEqual(count_tokens(out), 110)
        self.assertIn("tokens elided", out)

    def test_short_text_untouched(self):
        self.assertEqual(truncate_text("short", 100), "short")

    def test_lines(self):
        out = truncate_lines(LONG, max_lines=20)
        self.assertLess(out.count("\n"), 25)
        self.assertIn("lines elided", out)

    def test_json(self):
        # real words, not "x"*N: BPE encodes long runs of one char as few tokens
        obj = {"items": list(range(100)), "note": "word " * 800, "keep": True}
        out = json.loads(dump_compact(obj))
        self.assertEqual(len(out["items"]), 21)  # 20 kept + marker
        self.assertTrue(out["keep"])
        self.assertIn("tokens elided", out["note"])


class TestCompactor(unittest.TestCase):
    def _history(self):
        msgs = [{"role": "system", "content": "You are an agent."}]
        for i in range(15):
            msgs.append({"role": "user", "content": "question {}".format(i)})
            msgs.append({"role": "tool", "content": LONG})
            msgs.append({"role": "assistant", "content": "answer {}".format(i)})
        return msgs

    def test_elide_old_tools(self):
        msgs, elided = elide_old_tool_results(self._history(), keep_recent=6)
        self.assertGreater(elided, 0)
        stubbed = [m for m in msgs if m["role"] == "tool" and "elided" in m["content"]]
        self.assertTrue(stubbed)  # old dumps replaced by stubs
        self.assertEqual(msgs[-2]["content"], LONG)  # recent tool output untouched

    def test_compact_fits_budget(self):
        msgs = self._history()
        before = count_messages(msgs)
        out, saved = compact_history(msgs, max_tokens=1500, keep_recent=6)
        self.assertLessEqual(count_messages(out), 1500)
        self.assertGreater(saved, 0)
        self.assertEqual(out[0]["role"], "system")

    def test_recent_tail_verbatim(self):
        msgs = self._history()
        out, _ = compact_history(msgs, max_tokens=1500)
        self.assertEqual(out[-1]["content"], "answer 14")


class TestCache(unittest.TestCase):
    def test_exact_hit(self):
        c = TokenCache()
        c.put("what is 2+2?", "4")
        self.assertEqual(c.get("what is 2+2?"), "4")
        self.assertGreater(c.stats()["saved_tokens"], 0)

    def test_fuzzy_hit(self):
        c = TokenCache()
        c.put("please list the config options for the deploy pipeline", "[opts]")
        hit = c.get("list the config options for the deploy pipeline now")
        self.assertEqual(hit, "[opts]")

    def test_miss(self):
        c = TokenCache()
        c.put("cats", "meow")
        self.assertIsNone(c.get("quantum entanglement theory"))


class TestBudget(unittest.TestCase):
    def test_allocate_sums(self):
        parts = allocate(10000)
        self.assertEqual(sum(parts.values()), 10000)

    def test_select_prefers_high_value_per_token(self):
        items = [
            {"id": "big", "tokens": 900, "score": 0.9, "payload": "big"},
            {"id": "small", "tokens": 100, "score": 0.5, "payload": "small"},
            {"id": "tiny", "tokens": 10, "score": 0.4, "payload": "tiny"},
        ]
        kept, dropped = select(items, budget=200)
        ids = [i["id"] for i in kept]
        self.assertIn("small", ids)
        self.assertIn("tiny", ids)
        self.assertIn("big", [i["id"] for i in dropped])


class TestAudit(unittest.TestCase):
    def test_report_and_tips(self):
        msgs = [{"role": "system", "content": "sys"}] + [
            {"role": "tool", "content": LONG},
            {"role": "tool", "content": LONG},
        ]
        report = audit(msgs)
        self.assertGreater(report["total_tokens"], 0)
        self.assertEqual(report["duplicate_tool_outputs"], 1)
        tips = suggestions(report)
        self.assertTrue(any("tool results" in t for t in tips))


if __name__ == "__main__":
    unittest.main()
