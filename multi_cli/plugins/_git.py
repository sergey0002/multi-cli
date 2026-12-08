"""Conservative view-only handling for complete git diff blocks."""
import posixpath
import re
import shlex

LOCKFILES = frozenset({
    'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', 'poetry.lock',
    'Pipfile.lock', 'Cargo.lock', 'composer.lock', 'Gemfile.lock',
})


def _lock_path(header: str) -> str | None:
    # Git uses C-style quoted paths (including octal byte escapes), not shell
    # quoting. shlex cannot decode those without changing the filename, so
    # leave any escaped header intact rather than emit a misleading path.
    if "\\" in header:
        return None
    try:
        parts = shlex.split(header)
    except ValueError:
        return None
    if (len(parts) != 4 or parts[:2] != ['diff', '--git']
            or not parts[2].startswith('a/') or not parts[3].startswith('b/')):
        return None
    left, right = parts[2][2:], parts[3][2:]
    if left == right and posixpath.basename(right) in LOCKFILES:
        return right
    return None


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?:.*)\n$")


def _complete_counts(block: list[str], path: str) -> tuple[int, int] | None:
    """Validate ordinary unified hunks; never summarize an incomplete patch."""
    if not all(line.endswith("\n") for line in block):
        return None
    index = 1
    if index < len(block) and block[index].startswith("index "):
        index += 1
    # A plausible hunk alone is insufficient: its file markers must agree
    # with the lockfile named by the diff header. Otherwise summarization could
    # hide a different file's changes. Git can append a tab for spaced paths.
    old_markers = {f"--- a/{path}\n", f"--- a/{path}\t\n"}
    new_markers = {f"+++ b/{path}\n", f"+++ b/{path}\t\n"}
    if (index + 1 >= len(block) or block[index] not in old_markers
            or block[index + 1] not in new_markers):
        return None
    index += 2
    plus = minus = 0
    hunks = 0
    while index < len(block):
        header = _HUNK.match(block[index])
        if not header:
            return None
        old = int(header.group(2) or 1)
        new = int(header.group(4) or 1)
        hunks += 1
        index += 1
        while index < len(block) and not block[index].startswith("@@ "):
            line = block[index]
            if line.startswith("\\ No newline at end of file"):
                index += 1
                continue
            if line.startswith(" "):
                old -= 1
                new -= 1
            elif line.startswith("-"):
                old -= 1
                minus += 1
            elif line.startswith("+"):
                new -= 1
                plus += 1
            else:
                return None
            if old < 0 or new < 0:
                return None
            index += 1
        if old or new:
            return None
    return (plus, minus) if hunks else None


def summarize_lockfiles(text: str) -> str:
    """Replace only recognized lockfile blocks; preserve every other block."""
    lines = text.splitlines(keepends=True)
    output = []
    start = 0
    for index in range(len(lines) + 1):
        if index < len(lines) and not lines[index].startswith('diff --git '):
            continue
        if start < index:
            block = lines[start:index]
            path = _lock_path(block[0]) if block[0].startswith('diff --git ') else None
            # Operation metadata cannot be reconstructed from a line-count
            # summary. Keep renames, copies, mode changes and binary patches.
            special = ("rename from ", "rename to ", "copy from ", "copy to ",
                       "old mode ", "new mode ", "new file mode ", "deleted file mode ",
                       "Binary files ", "GIT binary patch")
            counts = (None if path is None or any(line.startswith(special) for line in block[1:])
                      else _complete_counts(block, path))
            if counts is None:
                output.extend(block)
            else:
                plus, minus = counts
                output.append(f'[lockfile changed: {path} · {len(block)} lines · +{plus}/-{minus}]\n')
        start = index
    return ''.join(output)
