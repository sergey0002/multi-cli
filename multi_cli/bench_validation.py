"""Shared preflight for CLI and direct benchmark entry points."""


def validate_tasks(tasks: list[dict]) -> None:
    """Reject invalid tasks before either benchmark executes any commands."""
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks must be a nonempty array")
    seen: set[str] = set()
    for i, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise ValueError(f"task {i} must be an object")
        cmd = task.get("cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            raise ValueError(f"task {i} needs a nonempty cmd string")
        ident = task.get("id", f"task{i}")
        if not isinstance(ident, str) or not ident.strip() or ident in seen:
            raise ValueError(f"task {i} needs a unique nonempty id")
        seen.add(ident)
        expected = task.get("expected_exit", 0)
        if type(expected) is not int or not 0 <= expected <= 255:
            raise ValueError(f"task {i} expected_exit must be an integer from 0 to 255")
        must = task.get("must_preserve", [])
        # Элемент — строка или кортеж альтернативных написаний одного факта.
        def _fact_ok(item) -> bool:
            if isinstance(item, str):
                return bool(item.strip())
            return (isinstance(item, (list, tuple)) and bool(item)
                    and all(isinstance(x, str) and x.strip() for x in item))
        if not isinstance(must, list) or not all(_fact_ok(x) for x in must):
            raise ValueError(f"task {i} must_preserve must be an array of nonblank strings")
