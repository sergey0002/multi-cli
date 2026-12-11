"""docker exec — verdict внутренней команды + ошибки (план 26 T07)."""
from multi_cli.plugins import Plugin
from multi_cli.plugins._script_base import error_lines


def _container(argv: list[str]) -> str:
    for token in argv[2:]:
        if not token.startswith("-"):
            return token
    return ""


class DockerExec(Plugin):
    name = "docker/exec"
    argv_prefix = ("docker", "exec")
    always_view = True
    answers = "inventory"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "docker exec result and errors"
    hint = "full output: stdout.path; stderr: stderr.path"
    hint_ok = "status: ok; answer: view"

    def transform(self, doc):
        name = _container(list(doc.argv or ()))
        out_lines = [ln for ln in doc.lines if ln.strip()]
        err_lines = [ln for ln in (doc.stderr_text or "").splitlines()
                     if ln.strip()]
        # В ошибочном пути stderr уже включён в текст (streams="both"):
        # не дублировать строку дважды (6.20/6.23).
        extra_err = [ln for ln in err_lines if ln not in (doc.text or "")]
        errors = (error_lines(doc.text or "")
                  or error_lines(doc.stderr_text or ""))
        head_tail = doc.head_tail(80, 20).text.rstrip("\n")
        parts = [f"container={name} exit={doc.exit_code} "
                 f"lines={len(out_lines)} errors={len(errors)}"]
        if head_tail.strip():
            parts.append(head_tail)
        if extra_err:
            parts.append("stderr:\n" + "\n".join(extra_err[-20:]))
        doc.replace("\n".join(parts) + "\n")
        # Успех с выводом — stdout внутренней команды сам результат (6.37).
        if doc.exit_code == 0 and out_lines:
            doc.answer_counts = {"exit": doc.exit_code,
                                 "lines": len(out_lines), "errors": len(errors)}
            doc.provenance["content_delivery"] = True
            return doc
        items = ([f"container={name}"] + errors[:10] + out_lines[:10])
        where = None
        if len(out_lines) > 100 or len(extra_err) > 20:
            where = doc.where("stdout", "stderr") or None
        doc.answer("failed" if doc.exit_code else "empty",
                   {"exit": doc.exit_code, "lines": len(out_lines),
                    "errors": len(errors)},
                   items, where)
        return doc
