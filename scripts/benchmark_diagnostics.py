"""Privacy-limited diagnostics for the fixed local pytest benchmark fixture.

These classifications never alter the strict benchmark parity gate and do not
include source output in the report. They are not applicable to arbitrary
user-supplied commands or a substitute for inspecting raw evidence.
"""
import re

_SUMMARY = re.compile(rb'(?m)^\d+ (?:passed|failed) in (\d+\.\d+s)(\r?\n?)\Z')


def classify_pytest_stdout(left: bytes, right: bytes) -> str:
    if left == right:
        return 'identical'
    a, b = _SUMMARY.search(left), _SUMMARY.search(right)
    if (a and b and left[:a.start(1)] == right[:b.start(1)]
            and left[a.end(1):] == right[b.end(1):]):
        return 'pytest_duration_only'
    return 'other_difference'


class PytestPairCapture:
    """Hold one pair in memory; expose categories only for this fixed fixture."""

    def __init__(self):
        self.pending = {}
        self.results = []

    def record(self, run: int, task_id: str, side: str, data: bytes, valid: bool) -> None:
        key = (run, task_id)
        if side == 'raw':
            self.pending[key] = (data, valid)
            return
        left, left_valid = self.pending.pop(key)
        classification = (classify_pytest_stdout(left, data)
                          if valid and left_valid else 'unverifiable')
        if classification != 'identical':
            self.results.append({'run': run, 'id': task_id, 'classification': classification})
