#!/usr/bin/env python3
"""Run an opt-in, offline paired benchmark in a disposable local git repo.

The paired runner executes each command twice per trial. All modifications here
are limited to the temporary fixture. Results are evidence for these cases only.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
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
         'must_preserve':['1 passed']},
        {'id':'test-fail','cmd':f'{python} -m pytest -q -p no:cacheprovider failing_test.py',
         'must_preserve':['failure-fact'], 'expected_exit':1},
        {'id':'build-error','cmd':f'{python} -c "compile(open(\'bad.py\').read(), \'bad.py\', \'exec\')"',
         'must_preserve':['SyntaxError','bad.py'], 'expected_exit':1},
        {'id':'edit-and-test','cmd':f'{python} -c "from pathlib import Path; Path(\'module.py\').write_text(\'def add(a, b):\\n    return a + b\\n\')" && {python} -m pytest -q -p no:cacheprovider test_module.py',
         'must_preserve':['1 passed']},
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
report['error_cases'] = {
    ident: {'saving': sum(r['tokens_raw'] - r['tokens_with']
                         for r in report['results'] if r['id'] == ident)}
    for ident in ('test-fail', 'build-error')}
out = ROOT/('benchmark/15-benchmark-diagnostic-pytest.json' if args.diagnose_pytest_parity
            else 'benchmark/15-benchmark-report.json')
out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k != 'results'}, ensure_ascii=False))
for result in report['results']:
    print(result['id'], 'PASS' if result['ok'] else 'FAIL',
          'gates:', ','.join(k for k,v in result['gates'].items() if not v),
          'missing_view:',result['missing_view'])
sys.exit(0 if report['passed']==report['trials'] else 1)
