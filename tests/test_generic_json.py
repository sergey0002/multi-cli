"""_generic.is_json — границы распознавания JSON."""
from multi_cli.plugins import _generic


def test_rejects_excessive_nesting():
    assert _generic.is_json("[" * 3000 + "0" + "]" * 3000) is False
    assert _generic.is_json("{" * 300 + "}" * 300) is False


def test_accepts_reasonable_nesting_and_scalars():
    assert _generic.is_json('{"a": [1, 2, {"b": null}]}') is True
    assert _generic.is_json("42") is True
    assert _generic.is_json('"text"') is True
    assert _generic.is_json("[" * 100 + "]" * 100) is True


def test_depth_ignores_brackets_inside_strings():
    assert _generic._nesting_depth('{"a": "[[[["}') == 1
    assert _generic._nesting_depth('"\\""') == 0
    assert _generic._nesting_depth("]") == 0


def test_rejects_fragments_empty_and_constants():
    assert _generic.is_json("") is False
    assert _generic.is_json("   ") is False
    assert _generic.is_json("NaN") is False
    assert _generic.is_json('{"a": 1') is False
