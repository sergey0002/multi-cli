"""C1 — базовый Plugin: метаданные, сахар, валидация, exclude_argv."""
import pytest

from multi_cli.plugins import Plugin, register_plugin, reset_plugins
from multi_cli.plugins import _pyplugin
from multi_cli.plugins._doc import OutputDoc


class Demo(Plugin):
    name = "demo/x"
    argv_prefix = ("demo",)
    caption = "demo: example digest"

    def transform(self, doc):
        return doc.replace(self.render_kv(
            {"verdict": self.verdict(doc, fail=(r"ERROR",))}))


@pytest.fixture(autouse=True)
def _clean():
    reset_plugins()
    yield
    reset_plugins()


def test_public_import_and_defaults():
    assert issubclass(Demo, Plugin)
    assert Plugin.on_empty == "warn"
    assert Plugin.original == "never"
    assert Plugin.streams == "stdout"
    assert Plugin.tests == ()


def test_transform_and_sugar():
    doc = OutputDoc(command="demo", argv=("demo",), text="ERROR boom\nok line\n",
                    raw_text="ERROR boom\nok line\n")
    plugin = Demo(cfg={"a": 1})
    assert plugin.cfg == {"a": 1}
    out = plugin.transform(doc)
    assert out.text == "verdict: failed"


def test_abstract_transform():
    with pytest.raises(NotImplementedError):
        Plugin().transform(OutputDoc(text="x"))


def test_render_helpers():
    p = Plugin()
    assert p.render_kv({"a": 1, "b": 2}) == "a: 1\nb: 2"
    assert p.render_counts({"passed": 3, "failed": 0}) == "passed=3 failed=0"
    assert p.render_section("Errors", ["x", "y"]) == "== Errors ==\nx\ny"
    assert p.render_section("Empty", []) == "== Empty =="
    assert p.render_tree("tree") == "tree"


def test_verdict_rules():
    p = Plugin()
    doc = OutputDoc(text="BUILD FAILED\n2 tests passed\n", raw_text="x")
    assert p.verdict(doc, ok=(r"tests passed",), fail=(r"FAILED",)) == "failed"
    assert p.verdict(doc, ok=(r"tests passed",)) == "ok"
    assert p.verdict(doc) == "unknown"


def test_table_and_critical_sugar():
    p = Plugin()
    table = p.table(["a.py:1: err"], r"(?P<file>\w+\.py):(?P<line>\d+): (?P<msg>\w+)")
    assert table.rows == [{"file": "a.py", "line": "1", "msg": "err"}]
    assert p.critical("ERROR x\nfine") == ["ERROR x"]


def test_keep_raw():
    doc = OutputDoc(text="digest", raw_text="raw")
    assert Plugin().keep_raw(doc).kind == "original"


def test_validate_types_and_streams():
    class Bad(Plugin):
        name = "bad/x"
        argv_prefix = ("x",)
        streams = "sideband"

    with pytest.raises(ValueError, match="streams"):
        register_plugin(Bad)

    class BadType(Plugin):
        name = "bad/y"
        argv_prefix = "not-a-tuple"

    with pytest.raises(TypeError, match="argv_prefix"):
        register_plugin(BadType)

    class NoPrefix(Plugin):
        name = "bad/z"

    with pytest.raises(ValueError, match="argv_prefix"):
        register_plugin(NoPrefix)


def test_register_and_exclude_argv():
    class JsonOnly(Plugin):
        name = "demo/json"
        argv_prefix = ("demo",)
        exclude_argv = ("--porcelain",)

    register_plugin(JsonOnly)
    assert _pyplugin.match(("demo", "run")) is JsonOnly
    assert _pyplugin.match(("demo", "--porcelain")) is None
    assert "demo/json" in _pyplugin.PLUGINS
