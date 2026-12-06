"""test_rerank.py — тесты BM25 реранкера."""
import pytest

from multi_cli import rerank


class TestTokenize:
    def test_word_basic(self):
        assert rerank.tokenize("hello world", "word") == ["hello", "world"]

    def test_word_lowercase(self):
        assert rerank.tokenize("Hello World", "word") == ["hello", "world"]

    def test_word_filter_short(self):
        assert rerank.tokenize("a bc def", "word") == ["bc", "def"]

    def test_word_camelcase_not_split(self):
        tokens = rerank.tokenize("OrderService", "word")
        assert tokens == ["orderservice"]

    def test_code_camel_split(self):
        tokens = rerank.tokenize("class OrderService:", "code")
        assert "order" in tokens
        assert "service" in tokens

    def test_code_snake_split(self):
        tokens = rerank.tokenize("def create_order", "code")
        assert "create" in tokens
        assert "order" in tokens

    def test_code_filter_short(self):
        tokens = rerank.tokenize("aB", "code")
        assert tokens == []

    def test_word_numbers(self):
        tokens = rerank.tokenize("get 42 items", "word")
        assert "get" in tokens
        assert "items" in tokens

    def test_code_leading_space(self):
        tokens = rerank._code_tokens(" OrderService")
        assert "order" in tokens


class TestBm25Rank:
    def test_single_match_no_rank(self):
        matches = [{"file": "a", "line": 1, "match": "order"}]
        result = rerank.bm25_rank(matches, ["order"])
        assert len(result) == 1
        assert "score" not in result[0]

    def test_empty_patterns(self):
        matches = [{"file": "a", "line": 1, "match": "x"},
                    {"file": "b", "line": 1, "match": "y"}]
        result = rerank.bm25_rank(matches, [])
        assert len(result) == 2
        assert "score" not in result[0]

    def test_no_query_tokens(self):
        matches = [{"file": "a", "line": 1, "match": "order"},
                    {"file": "b", "line": 1, "match": "order"}]
        result = rerank.bm25_rank(matches, ["zzz"])
        assert len(result) == 2
        assert all(r["score"] == 0.0 for r in result)

    def test_rank_sorted_desc(self):
        matches = [
            {"file": "a", "line": 1, "match": "order order"},
            {"file": "b", "line": 1, "match": "order"},
            {"file": "c", "line": 1, "match": "order order order"},
        ]
        result = rerank.bm25_rank(matches, ["order"])
        scores = [r["score"] for r in result]
        assert scores == sorted(scores, reverse=True)

    def test_score_rounded(self):
        matches = [{"file": "a", "line": 1, "match": "order"},
                    {"file": "b", "line": 1, "match": "order"}]
        result = rerank.bm25_rank(matches, ["order"])
        for r in result:
            assert r["score"] == round(r["score"], 4)

    def test_does_not_mutate_input(self):
        matches = [{"file": "a", "line": 1, "match": "order"}]
        original = dict(matches[0])
        rerank.bm25_rank(matches, ["order"])
        assert "score" not in matches[0]
        assert matches[0] == original

    def test_empty_matches(self):
        result = rerank.bm25_rank([], ["order"])
        assert result == []

    def test_no_query_tokens_short_pattern(self):
        matches = [{"file": "a", "line": 1, "match": "order"},
                    {"file": "b", "line": 1, "match": "order"}]
        result = rerank.bm25_rank(matches, ["a"])
        assert len(result) == 2
        assert "score" not in result[0]

    def test_empty_docs_avgdl_fallback(self):
        matches = [{"file": "a", "line": 1, "match": "x"},
                    {"file": "b", "line": 1, "match": "y"}]
        result = rerank.bm25_rank(matches, ["order"])
        assert len(result) == 2


class TestScoreStats:
    def test_with_scores(self):
        ranked = [{"score": 1.0}, {"score": 2.0}, {"score": 3.0}]
        stats = rerank.score_stats(ranked)
        assert stats == {"min": 1.0, "mean": 2.0, "max": 3.0}

    def test_without_scores(self):
        ranked = [{"file": "a", "line": 1, "match": "x"}]
        assert rerank.score_stats(ranked) is None

    def test_empty(self):
        assert rerank.score_stats([]) is None
