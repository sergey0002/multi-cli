"""Opt-in paired benchmark. Commands are executed twice per trial; not a sandbox."""
import hashlib
import uuid
from pathlib import Path

from . import bench_validation, config, exec as exec_mod
from .plugins import _metrics


def _channel(row: dict, name: str) -> tuple[bytes, bool]:
    meta = row.get(name) or {}
    try:
        data = Path(meta['path']).read_bytes()
        valid = (len(data) == meta['bytes'] and
                 hashlib.sha256(data).hexdigest() == meta['sha256'])
        return data, valid
    except (OSError, TypeError, KeyError):
        return b'', False


def _presented(row: dict, stdout: bytes, stderr: bytes) -> tuple[bytes, bool]:
    # Failed filter/source verification must not be benchmarked as raw or as
    # a previously published view, even if a file later happens to verify.
    if row.get('filter_error') or row.get('source_error'):
        return b'', False
    view = row.get('view')
    if not view:
        return b"\n".join((stdout, stderr)), True
    try:
        data = Path(view['path']).read_bytes()
        return data, (len(data) == view['bytes'] and
                      hashlib.sha256(data).hexdigest() == view['sha256'])
    except (OSError, TypeError, KeyError):
        return b'', False


def _fact_channels(row: dict, shown: bytes, stdout: bytes, stderr: bytes) -> list[str]:
    """Facts must occur within one presented channel, never across a join."""
    data = [shown] if row.get('view') or row.get('filter_error') or row.get('source_error') else [stdout, stderr]
    return [item.decode('utf-8', errors='replace') for item in data]


def _missing_facts(facts: list, channels: list[str]) -> list:
    """Факт — строка или кортеж альтернативных написаний (любое достаточно)."""
    missing = []
    for fact in facts:
        variants = tuple(fact) if isinstance(fact, (list, tuple)) else (fact,)
        if not any(variant in channel for variant in variants for channel in channels):
            missing.append(fact)
    return missing


def _parity_details(left: bytes, right: bytes) -> dict:
    """Report size and first differing offset without exposing output text."""
    offset = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b),
                  min(len(left), len(right)))
    return {'raw_bytes': len(left), 'processed_bytes': len(right),
            'first_difference': offset}


def run_ab(tasks: list[dict], runs: int = 1, cfg: dict | None = None,
           large_tokens: int = 1000) -> dict:
    """Compare separate raw and processed executions; changes/non-determinism fail parity."""
    bench_validation.validate_tasks(tasks)
    if type(runs) is not int or not 1 <= runs <= 100:
        raise ValueError("runs must be an integer from 1 to 100")
    if type(large_tokens) is not int or large_tokens < 0:
        raise ValueError("large_tokens must be a nonnegative integer")
    cfg = dict(config.load_settings() if cfg is None else cfg)
    cfg['dedup'] = {'enabled': False}
    results = []
    token_raw = token_with = raw_passed = passed = 0
    run_id = uuid.uuid4().hex
    for iteration in range(runs):
        for index, task in enumerate(tasks):
            ident = task.get('id', f'task{index}')
            raw = exec_mod._run_cmd(f'ab-{run_id}-{iteration}-{index}-raw', task['cmd'],
                                    {**cfg, '_raw': True})
            processed = exec_mod._run_cmd(f'ab-{run_id}-{iteration}-{index}-with', task['cmd'],
                                          {**cfg, '_raw': False})
            raw_out, a = _channel(raw, 'stdout')
            raw_err, b = _channel(raw, 'stderr')
            out, c = _channel(processed, 'stdout')
            err, d = _channel(processed, 'stderr')
            shown, view_ok = _presented(processed, out, err)
            raw_texts = [item.decode('utf-8', errors='replace') for item in (raw_out, raw_err)]
            shown_text = shown.decode('utf-8', errors='replace')
            must = task.get('must_preserve', [])
            missing_raw = _missing_facts(must, raw_texts)
            missing_view = _missing_facts(must, _fact_channels(processed, shown, out, err))
            # план 19 T6: точный счёт токенов (tiktoken | heuristic)
            raw_tokens = (_metrics.tokens_count(raw_out.decode('utf-8', errors='replace'))
                          + _metrics.tokens_count(raw_err.decode('utf-8', errors='replace')))
            used = (_metrics.tokens_count(shown.decode('utf-8', errors='replace'))
                    if processed.get('view')
                    else _metrics.tokens_count(out.decode('utf-8', errors='replace'))
                    + _metrics.tokens_count(err.decode('utf-8', errors='replace')))
            token_raw += raw_tokens
            token_with += used
            expected = task.get('expected_exit', 0)
            raw_ok = (a and b and not raw.get('source_error') and raw.get('exit') == expected
                      and not raw.get('timeout') and not missing_raw)
            raw_passed += int(raw_ok)
            applied = (processed.get('processing') or {}).get('applied', [])
            gates = {
                'raw_integrity': a and b and c and d and not raw.get('source_error') and not processed.get('source_error'),
                'view_integrity': view_ok,
                'exit_parity': raw.get('exit') == processed.get('exit') and raw.get('timeout') == processed.get('timeout'),
                'stdout_parity': raw_out == out,
                'stderr_parity': raw_err == err,
                'stderr_visible': not err or err.decode('utf-8', errors='replace') in shown_text,
                'truncation_marker': 'preview' not in applied or 'lines omitted' in shown_text,
                'large_savings': raw_tokens < large_tokens or used <= raw_tokens * 0.4,
            }
            ok = (raw_ok and processed.get('exit') == expected and not processed.get('timeout')
                  and not missing_view and all(gates.values()))
            passed += int(ok)
            result = {'id': ident, 'run': iteration + 1, 'ok': ok, 'raw_ok': raw_ok,
                      'missing_raw': missing_raw, 'missing_view': missing_view, 'facts_checked': len(must),
                      'gates': gates, 'tokens_raw': raw_tokens, 'tokens_with': used}
            differences = {}
            if a and c and raw_out != out:
                differences['stdout'] = _parity_details(raw_out, out)
            if b and d and raw_err != err:
                differences['stderr'] = _parity_details(raw_err, err)
            if differences:
                result['parity_details'] = differences
            results.append(result)
    trials = len(tasks) * runs
    return {'tasks': len(tasks), 'runs': runs, 'trials': trials, 'passed': passed,
            'raw_passed': raw_passed, 'tool_calls': trials * 2, 'reruns': 0,
            'tokens_raw': token_raw, 'tokens_with': token_with,
            'tokens_source': _metrics.tokens_source(),
            'raw_success_rate': round(raw_passed / trials, 4),
            'success_rate': round(passed / trials, 4),
            'raw_cost_per_success': round(token_raw / raw_passed, 1) if raw_passed else None,
            'cost_per_success': round(token_with / passed, 1) if passed else None,
            'large_tokens_threshold': large_tokens, 'results': results,
            'note': 'Paired independent executions, not a sandbox; nondeterminism or side effects can invalidate parity.'}
