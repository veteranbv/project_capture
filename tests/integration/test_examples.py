"""The examples and the function they call work as they are shown."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from project_capture import capture_project_contents

EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.mark.parametrize(
    ("name", "snapshots"),
    [
        ("quick_start.py", ["ai_ready", "fast", "filtered", "my_project"]),
        ("progress_demo.py", ["progress_demo"]),
    ],
)
def test_an_example_runs_from_its_folder(tmp_path, name, snapshots):
    folder = tmp_path / "examples"
    shutil.copytree(EXAMPLES, folder, ignore=shutil.ignore_patterns("output"))
    done = subprocess.run([sys.executable, name], cwd=folder, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    written = sorted(p.stem.removesuffix("_snapshot") for p in (folder / "output").iterdir())
    assert written == snapshots


def test_paths_can_be_text_and_the_prompt_tags_are_an_option(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text("x = 1\n")
    result = capture_project_contents(".", "output/snapshot.md", "My Project")
    assert (result["processed"], result["errors"]) == (1, [])
    assert "project_contents" not in (tmp_path / "output" / "snapshot.md").read_text()
