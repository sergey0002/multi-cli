import os
import sys
from pathlib import Path

# Deterministic token counts in tests: TokenSlim uses tiktoken when it
# happens to be installed and a chars/4 estimator otherwise. Force the
# estimator so the numbers below mean the same thing on every machine.
os.environ["TOKENSLIM_NO_TIKTOKEN"] = "1"

ROOT = Path(__file__).resolve().parents[1]
FAKE_UPSTREAM = ROOT / "examples" / "fake_upstream.py"

# The fake upstream module holds the fixture log and its facts.
sys.path.insert(0, str(ROOT / "examples"))


def subprocess_env() -> dict[str, str]:
    """Env for spawned gateway/upstream processes: src/ importable."""
    env = dict(os.environ)
    src = str(ROOT / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src if not existing else src + os.pathsep + existing
    env["TOKENSLIM_NO_TIKTOKEN"] = "1"
    return env
