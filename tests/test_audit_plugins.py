"""22: воспроизводимый аудит плагинов по конституции 6.17–6.37."""
import json
import subprocess
import sys
from pathlib import Path

from scripts import audit_plugins as ap

ROOT = Path(__file__).resolve().parents[1]


class _Fake:
    name = "fake/demo"
    argv_prefix = ("fake-demo",)

    def transform(self, doc):
        return doc


def test_audit_flags_missing_contract_fields():
    problems = ap.audit([_Fake])
    rules = {p["rule"] for p in problems}
    assert "6.17 answers" in rules
    assert "6.35 caption" in rules
    assert "6.33 golden" in rules
    assert all(p["plugin"] == "fake/demo" for p in problems)


def test_audit_accepts_answer_and_caption():
    class _Good(_Fake):
        name = "fake/good"
        caption = "fake digest"
        answers = "script_result"

        def transform(self, doc):
            return doc.answer("ok", {"lines": 1}, ["x"], {"full": "none"})

    problems = ap.audit([_Good])
    rules = {p["rule"] for p in problems}
    assert "6.17 answers" not in rules
    assert "6.19 answer()" not in rules
    assert "6.35 caption" not in rules
    # golden-файла для fake-плагина нет — это ожидаемая ошибка
    assert "6.33 golden" in rules


def test_audit_flags_declared_answer_without_call(monkeypatch):
    from multi_cli.plugins import _answers

    class _Broken(_Fake):
        name = "fake/broken"
        answers = "script_result"

        def transform(self, doc):
            return doc

    # Движок строит ответ сам только для известных slug; уберём slug —
    # тогда объявленный answers без answer() в transform — ошибка 6.19.
    monkeypatch.setattr(_answers, "_BUILDERS",
                        {k: v for k, v in _answers._BUILDERS.items()
                         if k != "script_result"})
    rules = {p["rule"] for p in ap.audit([_Broken])}
    assert "6.19 answer()" in rules


def test_render_contains_summary_and_matrix():
    text = ap.render(ap.audit())
    assert "## Сводка по правилам" in text
    assert "## Матрица плагинов" in text
    assert "`git/status`" in text


def test_cli_report_and_strict():
    report = subprocess.run([sys.executable, str(ROOT / "scripts" / "audit_plugins.py")],
                            capture_output=True, text=True)
    assert report.returncode == 0
    assert "Аудит плагинов" in report.stdout
    strict = subprocess.run([sys.executable, str(ROOT / "scripts" / "audit_plugins.py"),
                             "--strict"], capture_output=True, text=True)
    assert strict.returncode == 0          # P2: ошибки аудита закрыты
    payload = subprocess.run([sys.executable, str(ROOT / "scripts" / "audit_plugins.py"),
                              "--json"], capture_output=True, text=True)
    data = json.loads(payload.stdout)
    assert data and {"plugin", "rule", "severity", "message"} <= set(data[0])


def test_audit_flags_failure_without_reason(monkeypatch):
    """6.20: провал с длинным stderr и без view — агент не узнает причину."""
    class _Failing(_Fake):
        name = "fake/failing"
        caption = "fake digest"
        answers = "script_result"

        def transform(self, doc):
            return doc.answer("ok", {"lines": 1}, ["x"], {"full": "none"})

    long_err = "error: " + "x" * 500
    monkeypatch.setattr(
        ap, "_golden_cases",
        lambda name: [{"name": "failure", "exit": 1, "view": "",
                       "input": "", "stderr": long_err, "hint": ""}]
        if name == "fake/failing" else [])
    problems = [p for p in ap.audit([_Failing])
                if p["rule"] == "6.20 sufficiency"]
    assert problems and "провал без причины" in problems[0]["message"]


def test_audit_accepts_short_stderr_failure(monkeypatch):
    """Короткий stderr инлайнится в проекцию — причины провала видны."""
    class _Failing(_Fake):
        name = "fake/failing-short"
        caption = "fake digest"
        answers = "script_result"

        def transform(self, doc):
            return doc.answer("ok", {"lines": 1}, ["x"], {"full": "none"})

    monkeypatch.setattr(
        ap, "_golden_cases",
        lambda name: [{"name": "failure", "exit": 1, "view": "",
                       "input": "", "stderr": "error: boom\n", "hint": ""}]
        if name == "fake/failing-short" else [])
    problems = [p for p in ap.audit([_Failing])
                if p["rule"] == "6.20 sufficiency"]
    assert not problems


def test_audit_flags_wrong_domain_slug():
    class _WrongDomain(_Fake):
        name = "test/fake-wrong"
        answers = "inventory"

        def transform(self, doc):
            return doc.answer("ok", {"lines": 1}, ["x"])

    rules = {p["rule"] for p in ap.audit([_WrongDomain])}
    assert "6.18 domain" in rules


def test_audit_accepts_domain_exception():
    class _Exempt(_Fake):
        name = "git/grep"
        answers = None

    problems = ap.audit([_Exempt])
    assert not [p for p in problems if p["rule"] == "6.18 domain"]
    assert [p for p in problems if p["rule"] == "6.17 answers"
            and p["severity"] == "info"]
