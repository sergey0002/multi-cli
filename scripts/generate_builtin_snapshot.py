#!/usr/bin/env python3
"""Regenerate the checked-in stdlib fallback for bundled YAML; requires PyYAML."""
import hashlib
import json
from pathlib import Path

import yaml

root = Path(__file__).resolve().parents[1] / 'multi_cli'
paths = [root / 'hints.yml', *sorted((root / 'plugins').glob('*/manifests/*.yml'))]
snapshot = {}
for path in paths:
    raw = path.read_bytes()
    snapshot[path.relative_to(root).as_posix()] = {
        'sha256': hashlib.sha256(raw).hexdigest(),
        'data': yaml.safe_load(raw),
    }
(root / 'builtin_data.json').write_text(
    json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n',
    encoding='utf-8')
