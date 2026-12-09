"""tokenslim — cut agent token usage without an extra model.

Composes the best techniques from LLMLingua (prompt compression),
Letta/MemGPT (history compaction), GPTCache (response caching) and the
token-optimization repos (tool-output trimming), plus budgeting and audit.
"""

from .audit import audit, suggestions
from .budget import allocate, fit_text, select
from .cache import TokenCache
from .compactor import compact_history, elide_old_tool_results, summarize_text
from .compressor import compress
from .counter import count_messages, count_tokens
from .smart import (
    collapse_whitespace,
    fact_aware_summary,
    rank_chunks,
    smart_pipeline,
    smart_truncate,
)
from .truncator import dump_compact, truncate_json, truncate_lines, truncate_text

__version__ = "0.1.0"

__all__ = [
    "audit",
    "suggestions",
    "allocate",
    "fit_text",
    "select",
    "TokenCache",
    "compact_history",
    "elide_old_tool_results",
    "summarize_text",
    "compress",
    "count_tokens",
    "count_messages",
    "collapse_whitespace",
    "fact_aware_summary",
    "rank_chunks",
    "smart_pipeline",
    "smart_truncate",
    "dump_compact",
    "truncate_json",
    "truncate_lines",
    "truncate_text",
]
