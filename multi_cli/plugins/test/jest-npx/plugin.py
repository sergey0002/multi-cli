"""npx jest — тот же digest, другой префикс."""
from multi_cli.plugins.test.jest.plugin import Jest


class JestNpx(Jest):
    name = "test/jest-npx"
    argv_prefix = ("npx", "jest")
