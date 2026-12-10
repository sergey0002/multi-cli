"""Diagnostics for the local fixed pytest benchmark fixture only."""
from scripts.benchmark_diagnostics import classify_pytest_stdout


def test_pytest_parity_classifier_only_calls_duration_when_other_bytes_identical():
    left = b'. [100%]\n1 passed in 0.01s\n'
    right = b'. [100%]\n1 passed in 0.02s\n'
    assert classify_pytest_stdout(left, right) == 'pytest_duration_only'
    assert classify_pytest_stdout(left, left) == 'identical'
    assert classify_pytest_stdout(left, right.replace(b'passed', b'failed')) == 'other_difference'
    assert classify_pytest_stdout(b'in 0.01s\n', b'in 0.02s\n') == 'other_difference'
    assert classify_pytest_stdout(left, right + b'extra') == 'other_difference'
    assert classify_pytest_stdout(b'1 passed in 0.01s\r\n', b'1 passed in 0.12s\r\n') == 'pytest_duration_only'


def test_pytest_pair_capture_records_only_classification_and_integrity():
    from scripts.benchmark_diagnostics import PytestPairCapture
    capture = PytestPairCapture()
    a = b'1 passed in 0.01s\n'
    b = b'1 passed in 0.02s\n'
    capture.record(1, 'test-pass', 'raw', a, True)
    capture.record(1, 'test-pass', 'with', b, True)
    capture.record(2, 'test-fail', 'raw', b'unchanged', True)
    capture.record(2, 'test-fail', 'with', b'unchanged', True)
    capture.record(3, 'test-pass', 'raw', a, False)
    capture.record(3, 'test-pass', 'with', b, True)
    assert capture.results == [
        {'run': 1, 'id': 'test-pass', 'classification': 'pytest_duration_only'},
        {'run': 3, 'id': 'test-pass', 'classification': 'unverifiable'},
    ]
    assert capture.pending == {}


def test_representative_diagnostic_uses_separate_report_and_strict_gates(tmp_path):
    import json
    import os
    from pathlib import Path
    import shutil
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[1]
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in ('bench_representative.py', 'benchmark_diagnostics.py'):
        shutil.copy2(repo / 'scripts' / name, scripts / name)
    (tmp_path / 'benchmark').mkdir()
    env = {**os.environ, 'PYTHONPATH': str(repo)}
    p = subprocess.run([sys.executable, str(scripts / 'bench_representative.py'),
                        '--runs', '1', '--diagnose-pytest-parity'],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=45)
    report = json.loads((tmp_path / 'benchmark' / '15-benchmark-diagnostic-pytest.json').read_text())
    assert not (tmp_path / 'benchmark' / '15-benchmark-report.json').exists()
    assert report['trials'] == 15 and report['tool_calls'] == 30
    assert p.returncode == (0 if report['passed'] == report['trials'] else 1)
    for item in report['pytest_parity_diagnostics']:
        assert set(item) == {'run', 'id', 'classification'}
        assert item['classification'] in {'pytest_duration_only', 'other_difference', 'unverifiable'}
        result = next(r for r in report['results'] if r['run'] == item['run'] and r['id'] == item['id'])
        assert not result['gates']['stdout_parity'] or item['classification'] == 'unverifiable'


def test_representative_reports_negative_cases_and_original_gate(tmp_path):
    """E4: ошибочные кейсы без отрицательного сжатия + гейт original.min_raw_tokens."""
    import json
    import os
    from pathlib import Path
    import shutil
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[1]
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    shutil.copy2(repo / 'scripts' / 'bench_representative.py', scripts / 'bench_representative.py')
    (tmp_path / 'benchmark').mkdir()
    env = {**os.environ, 'PYTHONPATH': str(repo)}
    proc = subprocess.run([sys.executable, str(scripts / 'bench_representative.py'),
                           '--runs', '1'], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=45)
    report = json.loads((tmp_path / 'benchmark' / '15-benchmark-report.json').read_text())
    assert report['tasks'] == 15
    assert set(report['error_cases']) == {
        'test-fail', 'build-error', 'test-fail-large', 'shell-error'}
    assert report['negative_compression_fixed'] is True
    assert all(case['saving'] >= 0 for case in report['error_cases'].values())
    gate = report['original_gate']
    assert gate['gate_ok'] is True
    assert gate['small'] == {'raw_tokens': 1, 'published': False, 'meta_chars': 0}
    assert gate['large']['published'] is True and gate['large']['meta_chars'] > 0
    assert isinstance(report['parity_flaky'], list)
    assert proc.returncode in (0, 1)
