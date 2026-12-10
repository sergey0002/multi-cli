#!/usr/bin/env python3
"""Run an opt-in, offline paired benchmark in a disposable local git repo.

The paired runner executes each command twice per trial. All modifications here
are limited to the temporary fixture. Results are evidence for these cases only.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from multi_cli import bench_ab, config  # noqa: E402

FAMILY_PREFIXES = (
    ('git-', 'git'), ('test-', 'test'), ('build-', 'build'),
    ('edit-', 'edit'), ('large-', 'read'), ('read', 'read'), ('search', 'search'),
)


def original_gate_report():
    """E4: гейт ``original.min_raw_tokens`` (6.28) — замер на синтетике.

    Малый провальный вывод не получает ``original`` (0 лишних токенов), крупный
    получает ссылку на spill; digest остаётся маленьким в обоих случаях.
    """
    from multi_cli import store
    from multi_cli.plugins import _metrics, _pyplugin, process

    class _Probe(_pyplugin.Plugin):
        name = "bench/original-probe"
        argv_prefix = ("bench-original-probe",)
        original = {"policy": "on_error", "min_raw_tokens": 200}

        def transform(self, doc):
            return doc.head_tail(2, 2)

    _pyplugin.register(_Probe)
    cases = {}
    for label, body in (("small", "boom\n"), ("large", "x" * 4000 + "\nboom\n")):
        ident = "e4-original-" + label
        row = {"id": ident, "cmd": "bench-original-probe", "status": "error",
               "exit": 1, "ms": 1, "stdout": store.spill(ident, "stdout", body),
               "stderr": store.spill(ident, "stderr", ""), "timeout": False,
               "processing": {"plugin": "generic", "applied": [],
                              "defaults_used": False, "ratio": 1.0,
                              "state": "applied"}}
        out = process(row, {})
        meta = out.get("original")
        cases[label] = {
            "raw_tokens": _metrics.tokens_est(len(body)),
            "published": meta is not None,
            "meta_chars": len(json.dumps(meta, ensure_ascii=False)) if meta else 0,
        }
    cases["gate_ok"] = (cases["small"]["raw_tokens"] < 200
                       and not cases["small"]["published"]
                       and cases["large"]["raw_tokens"] >= 200
                       and cases["large"]["published"])
    return cases


def family_of(ident):
    for prefix, family in FAMILY_PREFIXES:
        if ident.startswith(prefix):
            return family
    return 'other'


def family_report(results):
    """Per-family агрегат: токены, экономия, отрицательные кейсы (B4)."""
    families = {}
    for result in results:
        entry = families.setdefault(family_of(result['id']), {
            'trials': 0, 'passed': 0, 'tokens_raw': 0, 'tokens_with': 0,
            'savings': 0, 'negative': []})
        entry['trials'] += 1
        entry['passed'] += int(result['ok'])
        entry['tokens_raw'] += result['tokens_raw']
        entry['tokens_with'] += result['tokens_with']
        saving = result['tokens_raw'] - result['tokens_with']
        entry['savings'] += saving
        if saving < 0:
            entry['negative'].append({'id': result['id'], 'run': result['run'],
                                      'saving': saving})
    for entry in families.values():
        raw = entry['tokens_raw']
        entry['savings_pct'] = round(100 * entry['savings'] / raw, 1) if raw else 0.0
    return families


parser = argparse.ArgumentParser()
parser.add_argument('--runs', type=int, default=1, choices=range(1, 6))
parser.add_argument('--diagnose-pytest-parity', action='store_true',
                    help='classify stdout differences for the fixed synthetic pytest tasks only')
args = parser.parse_args()
# Preflight: без pytest в этом интерпретаторе 4 задачи из 15 не пройдут
# (факты pytest не появятся), и отчёт выглядит как потеря данных, а не как
# отсутствие зависимости. Ошибка явная и до запуска команд.
if importlib.util.find_spec("pytest") is None:
    sys.stderr.write(
        "bench_representative: pytest is not installed for "
        f"{sys.executable}; install it (pip install pytest) and run "
        "`.venv/bin/python scripts/bench_representative.py --runs 3`\n")
    sys.exit(2)
if shutil.which("git") is None:
    sys.stderr.write("bench_representative: git is required\n")
    sys.exit(2)
python = shlex.quote(sys.executable)

with tempfile.TemporaryDirectory(prefix='multi-bench-ab-') as directory:
    root = Path(directory)
    repo = root / 'repo'; repo.mkdir()
    env = {**os.environ, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0'}
    def git(*args):
        subprocess.run(['git', *args], cwd=repo, env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    git('init', '-q')
    git('config', 'user.name', 'Benchmark')
    git('config', 'user.email', 'benchmark@example.invalid')
    (repo/'module.py').write_text('def add(a, b):\n    return a + b\n')
    (repo/'test_module.py').write_text('from module import add\n\ndef test_add():\n    assert add(2, 3) == 5\n')
    (repo/'failing_test.py').write_text('def test_failure():\n    assert 1 == 2, "failure-fact"\n')
    (repo/'bad.py').write_text('def broken(:\n    pass\n')
    # E4: крупный отрицательный кейс — большой traceback при провале.
    (repo/'failing_big.py').write_text(
        'def test_failure_big():\n'
        '    data = "x" * 4000\n'
        '    assert data == "y", "failure-big-fact"\n')
    (repo/'notes.txt').write_text('start\nneedle: target-fact\nend\n')
    big = root/'large.log'
    big.write_text('start-fact\n' + ''.join(f'noise line {i:05} ' + 'x'*70 + '\n' for i in range(1500)) + 'end-fact\n')
    git('add', '.'); git('commit', '-qm', 'initial benchmark commit')
    (repo/'notes.txt').write_text('start\nneedle: target-fact\nmodified-fact\nend\n')
    os.environ['MULTI_CLI_RESULTS'] = str(root/'results')
    os.environ['MULTI_CLI_CONFIG'] = str(root/'missing-config.json')
    os.chdir(repo)
    config.reset_cache()
    tasks = [
        {'id':'git-status','cmd':'git status --short','must_preserve':['notes.txt']},
        {'id':'git-log','cmd':'git log --format=%s','must_preserve':['initial benchmark commit']},
        {'id':'git-diff-stat','cmd':'git diff --stat','must_preserve':['notes.txt']},
        {'id':'git-diff-path','cmd':'git diff -- notes.txt','must_preserve':['modified-fact']},
        {'id':'git-branch','cmd':'git branch --show-current','must_preserve':[]},
        {'id':'search','cmd':'grep -n needle notes.txt','must_preserve':['target-fact']},
        {'id':'read','cmd':'cat notes.txt','must_preserve':['target-fact','modified-fact']},
        {'id':'read-window','cmd':'head -n 2 notes.txt','must_preserve':['target-fact']},
        {'id':'large-read','cmd':f'cat {shlex.quote(str(big))}','must_preserve':['start-fact','end-fact']},
        {'id':'test-pass','cmd':f'{python} -m pytest -q -p no:cacheprovider test_module.py',
         'must_preserve':[('1 passed', 'passed=1')]},
        {'id':'test-fail','cmd':f'{python} -m pytest -q -p no:cacheprovider failing_test.py',
         'must_preserve':['failure-fact'], 'expected_exit':1},
        {'id':'build-error','cmd':f'{python} -c "compile(open(\'bad.py\').read(), \'bad.py\', \'exec\')"',
         'must_preserve':['SyntaxError','bad.py'], 'expected_exit':1},
        {'id':'test-fail-large','cmd':f'{python} -m pytest -q -p no:cacheprovider failing_big.py',
         'must_preserve':['failure-big-fact'], 'expected_exit':1},
        {'id':'shell-error','cmd':'bash -c "mc_no_such_command__e4__"',
         'must_preserve':[], 'expected_exit':127},
        {'id':'edit-and-test','cmd':f'{python} -c "from pathlib import Path; Path(\'module.py\').write_text(\'def add(a, b):\\n    return a + b\\n\')" && {python} -m pytest -q -p no:cacheprovider test_module.py',
         'must_preserve':[('1 passed', 'passed=1')]},
    ]
    if args.diagnose_pytest_parity:
        # Only the known synthetic pytest commands are inspected, and only
        # short classifications (never stdout bytes) escape this temporary
        # fixture. The benchmark still compares the unmodified raw bytes.
        from benchmark_diagnostics import PytestPairCapture
        capture = PytestPairCapture()
        known = {task['cmd']: task['id'] for task in tasks if ' -m pytest ' in task['cmd']}
        original_run_cmd = bench_ab.exec_mod._run_cmd

        def capture_run(ident, cmd, cfg):
            row = original_run_cmd(ident, cmd, cfg)
            if cmd in known:
                _, iteration, _, side = ident.rsplit('-', 3)
                data, valid = bench_ab._channel(row, 'stdout')
                capture.record(int(iteration) + 1, known[cmd], side, data, valid)
            return row

        bench_ab.exec_mod._run_cmd = capture_run
        try:
            report = bench_ab.run_ab(tasks, args.runs)
        finally:
            bench_ab.exec_mod._run_cmd = original_run_cmd
        report['pytest_parity_diagnostics'] = capture.results
    else:
        report = bench_ab.run_ab(tasks, args.runs)

report['families'] = family_report(report['results'])
report['original_gate'] = original_gate_report()
ERROR_CASES = ('test-fail', 'build-error', 'test-fail-large', 'shell-error')
report['error_cases'] = {
    ident: {'saving': sum(r['tokens_raw'] - r['tokens_with']
                         for r in report['results'] if r['id'] == ident)}
    for ident in ERROR_CASES}
report['negative_compression_fixed'] = all(
    case['saving'] >= 0 for case in report['error_cases'].values())
# Пары независимых прогонов: отличия только в байтах stdout/stderr при
# совпадающих фактах и exit — это недетерминизм самого инструмента (например,
# время в сводке pytest), а не потеря данных.
PARITY_ONLY = ('stdout_parity', 'stderr_parity')
report['parity_flaky'] = sorted({
    r['id'] for r in report['results'] if not r['ok'] and r['raw_ok']
    and not r['missing_view']
    and all(v for k, v in r['gates'].items() if k not in PARITY_ONLY)})
out = ROOT/('benchmark/15-benchmark-diagnostic-pytest.json' if args.diagnose_pytest_parity
            else 'benchmark/15-benchmark-report.json')
out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k != 'results'}, ensure_ascii=False))
for result in report['results']:
    print(result['id'], 'PASS' if result['ok'] else 'FAIL',
          'gates:', ','.join(k for k,v in result['gates'].items() if not v),
          'missing_view:',result['missing_view'])
# Код возврата остаётся строгим: parity-шум поясняется полем parity_flaky,
# но не превращается в успех (6.33: проверяемость не ослабляется).
sys.exit(0 if report['passed'] == report['trials']
          and report['negative_compression_fixed']
          and report['original_gate']['gate_ok'] else 1)
