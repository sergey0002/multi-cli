"""Preconditions for the offline command-audit fixtures."""
import shutil


def missing_plugin_tool(name: str, executable: str, path: str) -> str | None:
    """Require locally available binaries rather than relying on npx downloads."""
    if not shutil.which(executable, path=path):
        return executable
    if name == 'test/jest-npx' and not shutil.which('jest', path=path):
        return 'jest'
    return None
