"""C6 — streams (stdout/stderr/both) и handles_failure (failure retention)."""
from __future__ import annotations

import pytest

from multi_cli.plugins import Plugin
from multi_cli.plugins import _pyplugin
from multi_cli.plugins._doc import OutputDoc


class StderrOnly(Plugin):
    name = "t/stderr"
    argv_prefix = ("stderrcmd",)
    streams = "stderr"

    def transform(self, doc):
        return doc.replace(doc.text.upper())


class Both(Plugin):
    name = "t/both"
    argv_prefix = ("bothcmd",)
    streams = "both"

    def transform(self, doc):
        return doc.replace(doc.text)


class LossyDigest(Plugin):
    name = "t/lossy"
    argv_prefix = ("build",)
    handles_failure = True

    def transform(self, doc):
        return doc.replace("summary only")


def _doc(argv, text="out", stderr=""):
    return OutputDoc(command=" ".join(argv), argv=argv, text=text,
                     raw_text=text, stderr_text=stderr, status="error",
                     exit_code=1)


@pytest.fixture(autouse=True)
def _clean():
    _pyplugin.reset()
    yield
    _pyplugin.reset()


def test_streams_stderr():
    _pyplugin.register(StderrOnly)
    applied: list[str] = []
    out = _pyplugin.apply(_doc(("stderrcmd",), "stdout text", "stderr text"),
                          {}, {}, applied)
    assert out.text == "STDERR TEXT"
    assert out.raw_text == "stderr text"
    assert out.streams == "stderr"


def test_streams_both_combines():
    _pyplugin.register(Both)
    out = _pyplugin.apply(_doc(("bothcmd",), "out", "err"), {}, {}, [])
    assert out.text == "out\nerr"
    assert out.streams == "both"


def test_handles_failure_recovers_critical():
    _pyplugin.register(LossyDigest)
    applied: list[str] = []
    doc = _doc(("build",), "ERROR boom\nmore\n")
    doc.status = "error"
    out = _pyplugin.apply(doc, {}, {}, applied)
    assert "failure_retention" in applied
    assert "ERROR boom" in out.text
    assert "recovered" in out.text


def test_handles_failure_not_triggered_on_ok():
    _pyplugin.register(LossyDigest)
    doc = _doc(("build",), "ERROR boom\n")
    doc.status = "ok"
    doc.exit_code = 0
    out = _pyplugin.apply(doc, {}, {}, [])
    assert out.text == "summary only"
