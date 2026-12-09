# Contributing to tokenslim

Thanks for your interest! Keep contributions small, deterministic, and dependency-free.

## Setup

```bash
git clone https://github.com/kamalmosadegh/tokenslim.git
cd tokenslim
pip install -e ".[exact]"   # optional tiktoken; core stays dependency-free
```

## Running the tests

```bash
TOKENSLIM_NO_TIKTOKEN=1 python -m unittest discover -s tests -v   # fast / offline
python tests/stress_test.py                                       # 12 adversarial stress cases
python tests/benchmark_real.py                                    # realistic benchmark
```

CI runs all three. Please include tests for any behavior change.

## Ground rules

- **Core stays stdlib-only.** Optional extras belong in `[project.optional-dependencies]` and must degrade gracefully when absent.
- **Compression must be deterministic** — no randomness, no wall-clock dependence.
- **Budget guarantees matter** — `compact_history` must always terminate and always fit its budget; if you touch it, add a stress case.
- **Honest numbers** — claims about savings need a benchmark case in `tests/benchmark_real.py`, not a guess.
- Match the existing code style (`.format()` strings, `from __future__ import annotations`, module docstrings crediting inspiration).

## Commit / PR style

- One logical change per PR.
- Update `CHANGELOG.md` under the next `Unreleased` heading.
- PRs that change token accounting should state before/after numbers from the benchmark.
