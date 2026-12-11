"""ps — process table + top CPU/MEM (план 26 T10)."""
from multi_cli.plugins import Plugin

_CAP = 50


def _parse(text: str) -> list[dict]:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    header = lines[0].split()
    has_header = any(tok in ("PID", "%CPU", "%MEM", "COMMAND", "ARGS", "USER", "TTY", "STAT")
                     for tok in header)

    def first(names: set[str]) -> int:
        return next((i for i, n in enumerate(header) if n in names), -1)

    def last(names: set[str]) -> int:
        return next((i for i in range(len(header) - 1, -1, -1)
                     if header[i] in names), -1)

    if has_header:
        pid_i, cpu_i = first({"PID"}), first({"%CPU"})
        mem_i, cmd_i = first({"%MEM"}), last({"COMMAND", "ARGS"})
        data_lines = lines[1:]
    else:
        pid_i, cpu_i, mem_i, cmd_i = 0, -1, -1, -1
        data_lines = lines
    rows: list[dict] = []
    for line in data_lines:
        parts_all = line.split()
        if not has_header and len(parts_all) >= 11 and parts_all[1].isdigit():
            # --no-headers aux: USER PID %CPU %MEM … COMMAND
            try:
                rows.append({"pid": parts_all[1], "cpu": float(parts_all[2]),
                             "mem": float(parts_all[3]),
                             "cmd": " ".join(parts_all[10:])})
                continue
            except ValueError:
                pass
        if cmd_i > 0:
            head = line.split(None, cmd_i)
            if len(head) <= cmd_i:
                continue
            parts, cmd = head[:cmd_i], head[cmd_i]
        elif has_header:
            parts, cmd = line.split(), line
        elif parts_all and parts_all[0].isdigit():
            parts, cmd = parts_all[:1], " ".join(parts_all[1:])
        else:
            parts, cmd = line.split(), line

        def value(position: int) -> str:
            return parts[position] if 0 <= position < len(parts) else ""

        try:
            rows.append({"pid": value(pid_i),
                         "cpu": float(value(cpu_i)) if cpu_i >= 0 and value(cpu_i) else None,
                         "mem": float(value(mem_i)) if mem_i >= 0 and value(mem_i) else None,
                         "cmd": cmd})
        except ValueError:
            continue
    rows.sort(key=lambda row: (-(row["cpu"] or 0), -(row["mem"] or 0),
                               (0, int(row["pid"])) if str(row["pid"]).isdigit()
                               else (1, str(row["pid"]))))
    return rows


class SysPs(Plugin):
    name = "sys/ps"
    argv_prefix = ("ps",)
    answers = "inventory"
    streams = "both"
    handles_failure = False
    on_empty = "warn"
    caption = "ps process table and top cpu"
    hint = "full table: stdout.path; single pid: ps -p <pid>"
    hint_ok = "status: ok; answer: view; top rows included"

    def transform(self, doc):
        rows = _parse(doc.text or "")
        lines = doc.lines
        if len(lines) > _CAP:
            digest = "\n".join(lines[:_CAP]
                               + [f"… [{len(lines) - _CAP} lines omitted]"])
        else:
            digest = doc.text or ""
        doc.replace(f"processes: {len(rows)}\n" + digest)
        items = []
        for row in rows[:20]:
            parts = [f"pid={row['pid']}"]
            if row["cpu"] is not None:
                parts.append(f"cpu={row['cpu']:.1f}")
            if row["mem"] is not None:
                parts.append(f"mem={row['mem']:.1f}")
            parts.append(f"cmd={row['cmd']}")
            items.append(" ".join(parts))
        where = None
        if len(rows) > 20:
            where = doc.where("stdout") or None
        doc.answer("ok" if doc.exit_code == 0 else "failed",
                   {"processes": len(rows)}, items, where)
        return doc
