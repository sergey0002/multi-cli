"""ps — process table + top CPU/MEM (план 26 T10)."""
from multi_cli.plugins import Plugin

_CAP = 50


def _parse(text: str) -> list[dict]:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    header = lines[0].split()

    def first(names: set[str]) -> int:
        return next((i for i, n in enumerate(header) if n in names), -1)

    def last(names: set[str]) -> int:
        return next((i for i in range(len(header) - 1, -1, -1)
                     if header[i] in names), -1)

    pid_i, cpu_i = first({"PID"}), first({"%CPU"})
    mem_i, cmd_i = first({"%MEM"}), last({"COMMAND", "ARGS"})
    rows: list[dict] = []
    for line in lines[1:]:
        if cmd_i > 0:
            head = line.split(None, cmd_i)
            if len(head) <= cmd_i:
                continue
            parts, cmd = head[:cmd_i], head[cmd_i]
        else:
            parts, cmd = line.split(), line

        def value(position: int) -> str:
            return parts[position] if 0 <= position < len(parts) else ""

        try:
            rows.append({"pid": value(pid_i),
                         "cpu": float(value(cpu_i) or 0),
                         "mem": float(value(mem_i) or 0),
                         "cmd": cmd})
        except ValueError:
            continue
    rows.sort(key=lambda row: (-row["cpu"], -row["mem"], row["pid"]))
    return rows


class SysPs(Plugin):
    name = "sys/ps"
    argv_prefix = ("ps",)
    answers = "inventory"
    streams = "both"
    handles_failure = False
    on_empty = "warn"
    caption = "ps process table and top cpu"
    hint = "полная таблица: stdout.path; конкретный pid: ps -p <pid>"
    hint_ok = "processes listed; top rows included"

    def transform(self, doc):
        rows = _parse(doc.text or "")
        lines = doc.lines
        if len(lines) > _CAP:
            digest = "\n".join(lines[:_CAP]
                               + [f"… [{len(lines) - _CAP} lines omitted]"])
        else:
            digest = doc.text or ""
        doc.replace(f"processes: {len(rows)}\n" + digest)
        items = [f"pid={row['pid']} cpu={row['cpu']:.1f} "
                 f"mem={row['mem']:.1f} cmd={row['cmd']}"
                 for row in rows[:20]]
        where = None
        if len(rows) > 20:
            where = doc.where("stdout") or None
        doc.answer("ok" if doc.exit_code == 0 else "failed",
                   {"processes": len(rows)}, items, where)
        return doc
