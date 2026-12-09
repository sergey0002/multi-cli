"""A1 — каркас tools/: Op, REGISTRY, register, apply (план 21)."""
import pytest

from multi_cli.tools import REGISTRY, Op, apply, register, registered


class _Doc:
    def __init__(self, text: str = "") -> None:
        self.text = text


def upper(doc, extra: str = ""):
    doc.text = doc.text.upper() + extra
    return doc


def test_register_and_apply():
    register(upper)
    assert "upper" in REGISTRY
    doc = apply("upper", _Doc("ab"), extra="!")
    assert doc.text == "AB!"
    assert "upper" in registered()


def test_register_idempotent_for_same_object():
    register(upper)
    register(upper)  # no error
    assert REGISTRY["upper"] is upper


def test_register_conflict_raises():
    def upper(doc):  # same name, other object
        return doc

    with pytest.raises(ValueError, match="already registered"):
        register(upper)


def test_apply_unknown_op():
    with pytest.raises(KeyError, match="unknown op"):
        apply("no-such-op", _Doc())


def test_op_protocol_runtime_check():
    assert isinstance(upper, Op)
    assert not isinstance(object(), Op)


def test_register_uses_explicit_name():
    def named(doc):
        return doc

    named.name = "custom-name"
    register(named)
    assert "custom-name" in REGISTRY
