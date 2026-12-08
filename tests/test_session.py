"""session.py — детекция агента и сессии по окружению."""
import pytest

from multi_cli import session


@pytest.mark.parametrize("agent,var", session.AGENT_SESSION_ENV)
def test_agent_env_variable(agent, var):
    rec = session.detect(env={var: "  abc  "}, ppid=42)
    assert rec["agent"] == agent
    assert rec["session"] == f"{agent}:abc"
    assert rec["session_key"] == "run"
    assert rec["agent_pid"] == 42
    assert rec["machine_prefix"] == ""


def test_explicit_override_wins():
    rec = session.detect(env={"MULTI_CLI_SESSION": "manual",
                              "KILO_RUN_ID": "run-1"}, ppid=7)
    assert rec["agent"] == "kilo"
    assert rec["session"] == "kilo:manual"
    assert rec["session_key"] == "explicit"


@pytest.mark.parametrize("key", session.PAYLOAD_KEYS)
def test_payload_session(key):
    rec = session.detect(env={}, ppid=5, payload={key: "sess-9"})
    assert rec["session"] == "hook:sess-9"
    assert rec["session_key"] == "payload"


def test_payload_with_agent_hint():
    rec = session.detect(env={"KILO_PID": "123"}, ppid=5,
                         payload={"session_id": "s1"})
    assert rec["agent"] == "kilo"
    assert rec["agent_pid"] == 123


def test_payload_opencode_hint():
    rec = session.detect(env={"OPENCODE": "1"}, ppid=5,
                         payload={"conversation_id": "c1"})
    assert rec["agent"] == "opencode"


def test_payload_ignored_when_not_dict_or_empty():
    assert session.detect(env={}, ppid=5, payload="nope")["session_key"] == "pid"
    assert session.detect(env={}, ppid=5,
                          payload={"session_id": "   "})["session_key"] == "pid"


def test_pid_fallback_and_unknown():
    rec = session.detect(env={}, ppid=99)
    assert rec == {"agent": "shell", "session": "shell:pid-99",
                   "session_key": "pid", "agent_pid": 99,
                   "machine_prefix": ""}
    rec = session.detect(env={}, ppid=None)
    assert rec["session"] == "shell:unknown"
    assert rec["session_key"] == "unknown"


def test_default_ppid_failure(monkeypatch):
    def boom():
        raise OSError("no parent")

    monkeypatch.setattr(session.os, "getppid", boom)
    assert session.detect(env={})["session_key"] == "unknown"


def test_agent_hint_from_markers():
    assert session._agent_hint({"KILO_PID": "1"}) == "kilo"
    assert session._agent_hint({"OPENCODE": "1"}) == "opencode"
    assert session._agent_hint({}) == "shell"


def test_machine_prefix_truncated_and_bad_pid():
    rec = session.detect(env={"KILO_PID": "not-a-pid",
                              "KILO_MACHINE_ID": "0123456789abcdef"},
                         ppid=3)
    assert rec["agent_pid"] == 3
    assert rec["machine_prefix"] == "01234567"


def test_helpers_are_defensive():
    assert session._clean(None) == ""
    assert session._clean(5) == ""
    assert session._clean(" x ") == "x"
    assert session._int(" 12 ") == 12
    assert session._int("x") is None
    assert session._int(None) is None


def test_defaults_use_process_environment(monkeypatch):
    monkeypatch.setenv("MULTI_CLI_SESSION", "from-env")
    rec = session.detect()
    assert rec["session"].endswith(":from-env")
    assert rec["session_key"] == "explicit"
