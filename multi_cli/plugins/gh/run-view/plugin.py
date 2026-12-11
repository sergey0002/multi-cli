"""gh run view — отдельный прогон, не список: без проекции."""
from multi_cli.plugins import Plugin


class GhRunView(Plugin):
    name = "gh/run-view"
    on_empty = 'warn'
    answers = "inventory"
    caption = "gh run view hint"
    argv_prefix = ("gh", "run", "view")
    hint = "failed job logs: gh run view <id> --log-failed; full output: stdout.path"
    hint_ok = "status: ok; answer: view; failed jobs: gh run view <id> --log-failed"

    def transform(self, doc):
        lines = [ln.strip() for ln in (doc.raw_text or "").splitlines() if ln.strip()]
        jobs: list[str] = []
        failed = 0
        for ln in lines:
            if ln[:1] in ("✓", "✔"):
                jobs.append(ln)
            elif ln[0] in ("✗", "✘") or ln.startswith("X "):
                jobs.append(ln)
                failed += 1
        if not jobs:
            return doc
        doc.answer("failed" if failed else "ok",
                   {"jobs": len(jobs), "failed": failed}, jobs)
        return doc
