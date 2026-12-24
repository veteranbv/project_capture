import os
import shlex
import shutil
import subprocess
import sys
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


@_NEEDS_MAKE
@pytest.mark.parametrize("target", ["test-unit", "test-integration"])
def test_make_finds_the_tests_of_a_target(target):
    command = [*shlex.split(_dry_run(target)), "--collect-only", "--quiet", "--no-cov"]
    assert command[0] == "pytest"
    done = subprocess.run([sys.executable, "-m", *command], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


@_NEEDS_MAKE
@pytest.mark.skipif(os.name == "nt", reason="needs rm and find")
def test_make_clean_only_removes_what_the_project_builds(tmp_path):
    keep = [
        ".git/refs/heads/build/topic",
        "venv/lib/pip/_internal/operations/build/metadata.py",
        "venv/lib/x/__pycache__/x.pyc",
        "src/project_capture/build/code.py",
    ]
    remove = [
        "build/lib/x.py",
        "dist/x.whl",
        "src/project_capture.egg-info/PKG-INFO",
        "src/project_capture/__pycache__/x.pyc",
        "tests/unit/__pycache__/x.pyc",
        ".pytest_cache/x",
        ".mypy_cache/x",
        ".ruff_cache/x",
        "htmlcov/index.html",
        "docs/_build/html/index.html",
        ".coverage",
    ]
    for name in keep + remove:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).touch()
    subprocess.run(
        ["make", "-f", str(Path("Makefile").resolve()), "clean"], cwd=tmp_path, check=True
    )
    left = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()]
    assert sorted(left) == sorted(keep)
