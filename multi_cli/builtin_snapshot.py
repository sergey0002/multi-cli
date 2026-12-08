"""Validated JSON fallback for the shipped YAML, not for external plugins."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT / "builtin_data.json"


def load(path: Path) -> dict | None:
    try:
        relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
        entry = json.loads(BUNDLE.read_text(encoding="utf-8"))[relative]
        raw = path.read_bytes()
        if entry["sha256"] != hashlib.sha256(raw).hexdigest():
            return None
        data = entry["data"]
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None
