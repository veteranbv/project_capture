import shutil
import subprocess
from pathlib import Path

import pytest

_NEEDS_MAKE = pytest.mark.skipif(shutil.which("make") is None, reason="GNU make not installed")


def _dry_run(target: str) -> str:
    result = subprocess.run(
        ["make", "-n", target],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def test_docs_is_its_own_target():
    text = Path("Makefile").read_text(encoding="utf-8")
    assert any(line.startswith("docs:") for line in text.splitlines()), (
        "docs: is indented under build, so make treats it as a recipe. "
        "Put docs: at the start of the line."
    )


@_NEEDS_MAKE
def test_make_build_does_not_invoke_docs():
    output = _dry_run("build")
    assert "make html" not in output
    assert "sphinx-build" not in output
    assert not any(line.startswith("docs:") for line in output.splitlines())


@_NEEDS_MAKE
def test_make_docs_runs_sphinx():
    output = _dry_run("docs")
    assert "Nothing to be done" not in output
    assert "sphinx-build" in output
