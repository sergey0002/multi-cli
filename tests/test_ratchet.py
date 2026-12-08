"""Ratchet-харнесс (C1.6): samples/baselines + fact-recall + manifest tests.

- tests/samples/<name>/{input.txt,baseline.json}: view ≤ max_view_bytes,
  must_contain / must_not_contain — регресс-барьер «не стало хуже».
- fact_recall: ни одна critical-строка не потеряна молча (view или errors).
- tests: golden-входы из манифестов (input → expected в view).
"""
import json
from pathlib import Path

import pytest

from multi_cli import store
from multi_cli.plugins import _critical, load_manifests, process
from multi_cli.plugins import _dispatch

SAMPLES = Path(__file__).parent / "samples"


def make_row_from(text: str, id_: str, cmd: str, err: str = "", exit_: int = 0) -> dict:
    sm = store.spill(id_, "stdout", text)
    em = store.spill(id_, "stderr", err)
    return {
        "id": id_, "cmd": cmd, "cmd_executed": cmd,
        "status": "ok" if exit_ == 0 else "error", "exit": exit_, "ms": 1,
        "stdout": sm, "stderr": em, "timeout": False,
        "processing": {"plugin": "generic", "applied": [],
                       "defaults_used": False, "ratio": 1.0,
                       "state": "applied"},
    }


def run_sample(name: str) -> tuple[dict, str]:
    d = SAMPLES / name
    text = (d / "input.txt").read_text(encoding="utf-8")
    base = json.loads((d / "baseline.json").read_text(encoding="utf-8"))
    row = make_row_from(text, f"ratchet-{name}",
                        base.get("cmd", f"echo {name}"),
                        err=base.get("stderr", ""), exit_=base.get("exit", 0))
    if base.get("attrs"):
        row["attrs"] = dict(base["attrs"])
    row = process(row, dict(base.get("cfg") or {}))
    # With no view the consumer falls back to stdout; an explicitly empty
    # view, however, must never fall back to unfiltered raw data.
    view = (Path(row["view"]["path"]).read_text(encoding="utf-8")
            if row.get("view") else text)
    return row, view


def test_samples_exist():
    names = sorted(p.name for p in SAMPLES.iterdir() if p.is_dir())
    assert names, "нет ratchet-сэмплов"
    for n in names:
        assert (SAMPLES / n / "input.txt").exists()
        assert (SAMPLES / n / "baseline.json").exists()


@pytest.mark.parametrize("name", sorted(
    p.name for p in SAMPLES.iterdir() if p.is_dir()))
def test_ratchet(name):
    row, view = run_sample(name)
    base = json.loads((SAMPLES / name / "baseline.json").read_text())
    if base.get("plugin"):
        assert row["processing"]["plugin"].split("->")[0] == base["plugin"]
    if base.get("expect_view", True):
        assert row.get("view"), f"{name}: view обязателен"
        assert len(view.encode()) <= base["max_view_bytes"], (
            f"{name}: view вырос {len(view.encode())} > "
            f"{base['max_view_bytes']}")
    sidecar = Path(row["errors"]["file"]).read_text(encoding="utf-8") if row.get("errors") else ""
    for s in base.get("must_contain", []):
        assert s in view or s in sidecar, f"{name}: потеряно {s!r}"
    for s in base.get("must_not_contain", []):
        assert s not in view, f"{name}: не должно быть {s!r}"
    stderr = Path(row["stderr"]["path"]).read_text(encoding="utf-8")
    for s in base.get("must_stderr_contain", []):
        assert s in stderr, f"{name}: отсутствует stderr-факт {s!r}"


def test_fact_recall_helper():
    orig = "ok\nERROR: boom\nfine"
    view = "ok\nfine"
    missing = _critical.missing_critical(view, orig)
    assert missing == ["ERROR: boom"]
    assert _critical.missing_critical(view, view) == []


def test_fact_recall_on_samples():
    """На каждом сэмпле: critical-строки либо в view, либо в errors-файле."""
    for d in sorted(p for p in SAMPLES.iterdir() if p.is_dir()):
        base = json.loads((d / "baseline.json").read_text())
        if not base.get("check_fact_recall", False):
            continue
        row, view = run_sample(d.name)
        text = (d / "input.txt").read_text(encoding="utf-8")
        err = base.get("stderr", "")
        sidecar = Path(row["errors"]["file"]).read_text() if row.get("errors") else ""
        missing = _critical.missing_critical_with_sidecar(view, text, err, sidecar, row["exit"] == 0)
        assert missing == [], f"{d.name}: потеряны critical {missing}"


def test_search_plugin_keeps_every_critical_line_in_sidecar():
    """counts-first view search-плагина не теряет critical-строки молча."""
    text = "".join(f"src/f{i}.py:1:def handler_{i}(error): pass\n" for i in range(40))
    row = make_row_from(text, "search-sidecar", "grep -nH error src/f0.py src/f1.py")
    row = process(row, {})
    assert row["processing"]["plugin"].split("->")[0] == "search/grep"
    assert row.get("errors") and row["errors"]["count"] == 40
    view = Path(row["view"]["path"]).read_text(encoding="utf-8")
    sidecar = Path(row["errors"]["file"]).read_text(encoding="utf-8")
    assert _critical.missing_critical_with_sidecar(view, text, "", sidecar, True) == []
    assert "error line(s)" not in view  # совпадения не выдаются за ошибки


def test_manifest_golden_tests():
    """Каждый манифест-тест: input → expected в view."""
    ran = 0
    for m in load_manifests():
        for i, case in enumerate(m.get("tests") or []):
            ran += 1
            prefix = " ".join("python" if x == "*" else str(x)
                              for x in m["match"]["argv_prefix"])
            row = make_row_from(case["input"],
                                f"mtest-{m['name']}-{i}", case.get("cmd", prefix or "x"),
                                err=case.get("stderr", ""), exit_=case.get("exit", 0))
            row = process(row, {})
            assert row["processing"]["plugin"].split("->")[0] == m["name"], (
                f"golden {m['name']}: command dispatched to {row['processing']['plugin']}")
            view = (Path(row["view"]["path"]).read_text(encoding="utf-8")
                    if row.get("view") else case["input"])
            assert case["expected"] in view, (
                f"{m['name']} test {case.get('name', i)}: "
                f"{case['expected']!r} не найден")
    # A vacuous check would pass when every golden fixture vanished.
    assert ran > 0


def _nonempty_facts(value):
    return (isinstance(value, list) and bool(value)
            and all(isinstance(fact, str) and bool(fact.strip()) for fact in value))


def _valid_golden(case):
    return (isinstance(case, dict) and isinstance(case.get("input"), str)
            and bool(case["input"].strip()) and isinstance(case.get("expected"), str)
            and bool(case["expected"].strip()))


def test_nonvacuous_gate_validation():
    assert not _nonempty_facts([]) and not _nonempty_facts([""])
    assert not _nonempty_facts(["  "]) and _nonempty_facts(["real fact"])
    assert not _valid_golden({"input":"", "expected":"x"})
    assert not _valid_golden({"input":"x", "expected":" "})
    assert _valid_golden({"input":"x", "expected":"x"})


def test_new_plugins_require_nonvacuous_ratchet():
    """Freeze legacy gaps; additions need golden and a real >=20% sample.

    The inventory is deliberately not an assertion that legacy plugins passed.
    """
    known = set(json.loads((Path(__file__).parent / "ratchet_known_plugins.json").read_text()))
    manifests = load_manifests()
    names = {m["name"] for m in manifests}
    assert known <= names, f"previously registered manifests disappeared: {sorted(known - names)}"
    for manifest in manifests:
        name = manifest["name"]
        if name in known:
            continue
        assert any(_valid_golden(case) for case in manifest.get("tests") or []), (
            f"{name}: new plugin requires a non-empty golden input and expected fact")
        candidates = []
        for directory in SAMPLES.iterdir():
            if not directory.is_dir():
                continue
            base = json.loads((directory / "baseline.json").read_text())
            matched, _ = _dispatch.match_manifest(base.get("cmd", ""), manifests)
            if matched and matched["name"] == name:
                candidates.append((directory, base))
        assert candidates, f"{name}: new plugin requires a ratchet sample"
        saved = False
        for directory, base in candidates:
            assert _nonempty_facts(base.get("must_contain")), (
                f"{name}: new sample needs non-empty expected facts")
            row, view = run_sample(directory.name)
            original = (directory / "input.txt").read_text()
            raw_bytes = len(original.encode()) + len(base.get("stderr", "").encode())
            sidecar = Path(row["errors"]["file"]).read_text() if row.get("errors") else ""
            missing = _critical.missing_critical_with_sidecar(
                view, original, base.get("stderr", ""), sidecar, row["exit"] == 0)
            missing += [fact for fact in base.get("must_contain", [])
                        if fact not in view and fact not in sidecar]
            assert not missing, f"{name}: critical facts missing: {missing}"
            assert all(fact not in view for fact in base.get("must_not_contain", []))
            saved = saved or bool(row.get("view") and raw_bytes > 0 and len(view.encode()) * 5 <= raw_bytes * 4)
        assert saved, f"{name}: no fixture saves at least 20%"


def test_failure_samples_use_their_declared_exit():
    for name in ("pytest-fail", "ruff-hits"):
        row, _ = run_sample(name)
        assert row["status"] == "error" and row["exit"] == 1


def test_sample_falls_back_to_raw_only_when_view_is_absent(monkeypatch, tmp_path):
    root = tmp_path / "sample"
    root.mkdir()
    (root / "input.txt").write_text("original\n")
    (root / "baseline.json").write_text("{}")
    monkeypatch.setitem(globals(), "SAMPLES", tmp_path)
    monkeypatch.setitem(globals(), "process", lambda row, cfg: row)
    row, shown = run_sample(root.name)
    assert "view" not in row and shown == "original\n"
    empty = tmp_path / "empty-view"
    empty.write_text("")
    monkeypatch.setitem(globals(), "process", lambda row, cfg: {**row, "view": {"path": str(empty)}})
    _, shown = run_sample(root.name)
    assert shown == ""


def test_fact_recall_sidecar_requires_exact_line_not_substring():
    stdout='ERROR: short\nERROR: shorter explanation\n'
    sidecar='ERROR: shorter explanation\n'
    assert _critical.missing_critical_with_sidecar('',stdout,'',sidecar,False)==['ERROR: short']


def test_fact_recall_sidecar_decodes_only_expected_duplicate_count():
    stdout='ERROR: repeated\n'*3
    assert _critical.missing_critical_with_sidecar('',stdout,'','ERROR: repeated ×3\n',False)==[]
    assert _critical.missing_critical_with_sidecar('',stdout,'','ERROR: repeated ×2\n',False)==['ERROR: repeated']*3


def test_fact_recall_sidecar_count_encoding_collision_is_conservative():
    stdout='ERROR: repeated\nERROR: repeated\nERROR: repeated ×2\n'
    assert _critical.missing_critical_with_sidecar('',stdout,'','ERROR: repeated ×2\n',False)==stdout.splitlines()
    assert _critical.missing_critical_with_sidecar('',stdout,'','ERROR: repeated ×2\n'*2,False)==[]


def test_fact_recall_sidecar_success_uses_diagnostic_policy():
    stdout='title: error handling\nERROR: real\n'
    stderr='ERROR: real\n'
    sidecar='ERROR: real ×2\n'
    assert _critical.missing_critical_with_sidecar('',stdout,stderr,sidecar,True)==['title: error handling']
    assert _critical.missing_critical_with_sidecar(stdout,stdout,stderr,sidecar,True)==[]


def test_fact_recall_with_real_duplicate_sidecar_and_encoding_collision():
    text='ERROR: repeated\nERROR: repeated\nERROR: repeated ×2\n'
    row=process(make_row_from(text,'sidecar-collision','other',exit_=1),{})
    sidecar=Path(row['errors']['file']).read_text()
    assert sidecar == 'ERROR: repeated ×2\nERROR: repeated ×2\n'
    assert _critical.missing_critical_with_sidecar('',text,'',sidecar,False)==[]
    assert _critical.missing_critical_with_sidecar('',text,'',sidecar.splitlines()[0]+'\n',False)==text.splitlines()


def test_fact_recall_cli_uses_adjacent_sidecar_and_exact_lines(tmp_path,capsys):
    from tests import fact_recall
    orig=tmp_path/'job.stdout'; orig.write_text('ERROR: short\nERROR: longer\n')
    view=tmp_path/'job.view'; view.write_text('')
    sidecar=tmp_path/'job.errors'; sidecar.write_text('ERROR: longer\n')
    assert fact_recall.main([str(orig),str(view)])==1
    assert 'LOST: ERROR: short' in capsys.readouterr().out
    sidecar.write_text('ERROR: short\nERROR: longer\n')
    assert fact_recall.main([str(orig),str(view)])==0
    assert 'ok:' in capsys.readouterr().out


def test_fact_recall_cli_explicit_sidecar_stderr_and_no_view(tmp_path,capsys):
    from tests import fact_recall
    orig=tmp_path/'stdout'; orig.write_text('ERROR: repeat\n')
    err=tmp_path/'stderr'; err.write_text('ERROR: repeat\n')
    sidecar=tmp_path/'sidecar'; sidecar.write_text('ERROR: repeat ×2\n')
    assert fact_recall.main([str(orig),'--stderr',str(err),'--sidecar',str(sidecar)])==0
    capsys.readouterr()
    assert fact_recall.main([str(orig),'--sidecar',str(sidecar)])==1
    assert 'LOST: ERROR: repeat' in capsys.readouterr().out


def test_fact_recall_cli_missing_explicit_sidecar_is_error(tmp_path,capsys):
    from tests import fact_recall
    orig=tmp_path/'stdout'; orig.write_text('error: fail\n')
    assert fact_recall.main([str(orig),'--sidecar',str(tmp_path/'missing')])==2
    assert 'error' in capsys.readouterr().err.lower()


def test_fact_recall_cli_success_policy_and_input_errors(tmp_path,capsys):
    from tests import fact_recall
    origin=tmp_path/'origin'; origin.write_text('title: error discussion\nERROR: actual\n')
    sidecar=tmp_path/'sidecar'; sidecar.write_text('ERROR: actual\n')
    assert fact_recall.main([str(origin),'--sidecar',str(sidecar),'--success'])==1
    assert 'LOST: title: error discussion' in capsys.readouterr().out
    assert fact_recall.main([str(tmp_path/'missing')])==2
    assert 'input error' in capsys.readouterr().err
    assert fact_recall.main([])==2
    capsys.readouterr()
    assert fact_recall.main(['--help'])==0
    assert 'sidecar' in capsys.readouterr().out


def test_fact_recall_module_entrypoint_reports_sidecar(tmp_path):
    import os
    import subprocess
    import sys
    origin=tmp_path/'job.stdout'; origin.write_text('ERROR: proof\n')
    view=tmp_path/'job.view'; view.write_text('')
    (tmp_path/'job.errors').write_text('ERROR: proof\n')
    project=Path(__file__).resolve().parents[1]
    env={**os.environ,'PYTHONPATH':str(project)}
    result=subprocess.run([sys.executable,'-m','tests.fact_recall',str(origin),str(view)],
                          cwd=tmp_path,env=env,text=True,capture_output=True,check=False)
    assert result.returncode==0 and 'ok:' in result.stdout


@pytest.mark.parametrize('saving,qualifies,declared,missing,expected', [
    (None, False, 0, 0, 'n/a'),
    (22.5, True, 2, 0, 'pass'),
    (25.0, False, 3, 1, 'fail'),
])
def test_inventory_reports_fact_counts_and_gate(saving, qualifies, declared, missing, expected):
    from scripts.audit_ratchet import format_sample
    item = {'name': 'fixture', 'saving_pct': saving, 'critical_missing': 4,
            'facts_declared': declared, 'facts_missing': missing, 'qualifies': qualifies}
    text = format_sample(item)
    assert f'declared facts={declared}' in text
    assert f'missing facts={missing}' in text
    assert 'missing critical=4' in text
    assert ('н/д%' if expected == 'n/a' else f'{saving}%') in text
    assert f"gate={'PASS' if qualifies else 'FAIL'}" in text
