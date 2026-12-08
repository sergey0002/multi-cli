"""session.py — идентификация агента и сессии по окружению.

Источники (по убыванию приоритета):
1. MULTI_CLI_SESSION — явное переопределение;
2. payload хука (session_id / sessionId / conversation_id);
3. переменные окружения агента (KILO_RUN_ID, CLAUDE_CODE_SESSION_ID, …);
4. pid родительского процесса;
5. "unknown".

Никаких баз, логов и транскриптов не читается: только os.environ и os.getppid().
"""
import os

AGENT_SESSION_ENV = (
    ("kilo", "KILO_RUN_ID"),
    ("claude", "CLAUDE_CODE_SESSION_ID"),
    ("codex", "CODEX_SESSION_ID"),
    ("cursor", "CURSOR_CONVERSATION_ID"),
    ("copilot", "COPILOT_AGENT_SESSION_ID"),
    ("codebuddy", "CODEBUDDY_SESSION_ID"),
    ("opencode", "OPENCODE_SESSION_ID"),
    ("pi", "PI_SESSION_ID"),
    ("muse", "MUSE_SESSION_ID"),
    ("claude", "CLAUDE_SESSION_ID"),
)

PAYLOAD_KEYS = ("session_id", "sessionId", "conversation_id")

_UNSET = object()


def _clean(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _agent_hint(env) -> str:
    for name, var in AGENT_SESSION_ENV:
        if _clean(env.get(var)):
            return name
    if _clean(env.get("KILO_PID")):
        return "kilo"
    if _clean(env.get("OPENCODE")):
        return "opencode"
    return "shell"


def _record(agent: str, session: str, key: str, env, ppid) -> dict:
    pid = _int(env.get("KILO_PID"))
    return {
        "agent": agent,
        "session": f"{agent}:{session}",
        "session_key": key,
        "agent_pid": pid if pid is not None else ppid,
        "machine_prefix": _clean(env.get("KILO_MACHINE_ID"))[:8],
    }


def detect(env=None, ppid=_UNSET, payload=None) -> dict:
    """Вернуть {agent, session, session_key, agent_pid, machine_prefix}."""
    env = os.environ if env is None else env
    if ppid is _UNSET:
        try:
            ppid = os.getppid()
        except OSError:
            ppid = None

    explicit = _clean(env.get("MULTI_CLI_SESSION"))
    if explicit:
        return _record(_agent_hint(env), explicit, "explicit", env, ppid)

    if isinstance(payload, dict):
        for key in PAYLOAD_KEYS:
            value = _clean(payload.get(key))
            if value:
                agent = _agent_hint(env)
                return _record(agent if agent != "shell" else "hook",
                               value, "payload", env, ppid)

    for name, var in AGENT_SESSION_ENV:
        value = _clean(env.get(var))
        if value:
            return _record(name, value, "run", env, ppid)

    agent = _agent_hint(env)
    if ppid is not None:
        return _record(agent, f"pid-{ppid}", "pid", env, ppid)
    return _record(agent, "unknown", "unknown", env, ppid)
