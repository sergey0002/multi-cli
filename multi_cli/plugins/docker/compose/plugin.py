"""docker compose — состояния сервисов (план 26 T11)."""
import re

from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import error_lines

_STATE = re.compile(
    r"(?i)\b(Running|Healthy|Started|Exited|Paused|Restarting|Up|Created)\b")
_CONTAINER = re.compile(r"^\s*Container\s+(\S+)\s+(.*)$")


def _parse(text: str) -> dict[str, str]:
    states: dict[str, str] = {}
    for line in (text or "").splitlines():
        if line.startswith("NAME ") or " IMAGE " in line:
            continue                      # заголовок таблицы `compose ps`
        match = _CONTAINER.match(line)
        if match:
            name, rest = match.group(1), match.group(2)
        else:
            parts = line.split()
            if len(parts) < 2:
                continue
            name, rest = parts[0], line
        state = _STATE.search(rest)
        if state:
            states.setdefault(name, state.group(1))
    return states


class DockerCompose(Plugin):
    name = "docker/compose"
    argv_prefix = ("docker", "compose")
    answers = "inventory"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "docker compose service states"
    hint = "логи: docker compose logs; состояние: docker compose ps"
    hint_ok = "service states listed; nothing else to read"

    def transform(self, doc):
        states = _parse(doc.text or "")
        err_lines = [ln for ln in (doc.stderr_text or "").splitlines()
                     if ln.strip()]
        if not states:
            # Логи/вывод без состояний — content delivery: digest остаётся.
            if (doc.text or "").strip() and doc.exit_code == 0:
                doc.provenance["content_delivery"] = True
                return doc.truncate_lines(300)
            errors = error_lines(doc.stderr_text or "") or err_lines[:10]
            if errors:
                doc.answer("failed", {"services": 0, "started": 0,
                                      "failed": 0}, errors[:10])
                return doc
            doc.answer("empty", {"services": 0, "started": 0, "failed": 0})
            return doc
        started = sum(1 for value in states.values()
                      if value in ("Running", "Healthy", "Started", "Up"))
        failed = sum(1 for value in states.values() if value == "Exited")
        items = [f"service={name} state={value}"
                 for name, value in states.items()]
        where = None
        if len(items) > 20:
            where = doc.where("stdout") or None
        doc.answer("ok" if doc.exit_code == 0 else "failed",
                   {"services": len(states), "started": started,
                    "failed": failed}, items, where)
        return doc
