"""The command line tool has to work the way the documentation shows it."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from project_capture import __version__
from project_capture.cli.main import main
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.utils import get_output_path

ROOT = Path(__file__).parents[2]
# Name, pattern, prompt, parallel, binary, local and project ignore, no patterns, no copy
CREATE = ["y", "y", "y", "y", "y", "y", "y", "n", "n"]


def _entry(directory, **changes) -> dict:
    return {
        "project_name": "demo",
        "directory": str(directory),
        "output_pattern": "demo-{time}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": "2020-01-01",
        **changes,
    }


@pytest.fixture
def folder(tmp_path, monkeypatch):
    path = tmp_path / "work"
    path.mkdir()
    (path / "a.py").write_text("print('a')\n")
    monkeypatch.chdir(path)
    yield path
    for handler in logging.getLogger("snapshot").handlers:
        handler.close()


@pytest.fixture
def run(folder, monkeypatch, capsys):
    """Run the tool with these answers and return what it shows. It has to ask all of them."""

    def _run(*answers, saved=None, code=None) -> str:
        if saved is not None:
            (folder / "config.json").write_text(json.dumps(saved))
        left = iter(answers)
        monkeypatch.setattr("builtins.input", lambda *_: next(left))
        if code is None:
            main([])
        else:
            with pytest.raises(SystemExit) as stop:
                main([])
            assert stop.value.code == code
        assert list(left) == []
        return capsys.readouterr().out

    return _run


def _saved(folder) -> list[dict]:
    return json.loads((folder / "config.json").read_text())["configurations"]


def _snapshots(folder) -> list[str]:
    output = folder / "output"
    return [p.relative_to(output).as_posix() for p in output.rglob("*.md")]


@pytest.mark.parametrize(
    ("option", "text"), [("--help", "usage: project-capture"), ("--version", __version__)]
)
def test_the_options_answer_and_leave_no_files(tmp_path, option, text):
    done = subprocess.run(
        [sys.executable, "-m", "project_capture.cli", option],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (0, "")
    assert text in done.stdout
    assert list(tmp_path.iterdir()) == []


def test_an_unknown_option_is_an_error(folder, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--web"])
    assert stop.value.code == 2
    assert "--web" in capsys.readouterr().err


@pytest.mark.parametrize("typed", [".", "../work", "~/work", ""])
def test_a_folder_can_be_typed_the_short_way(folder, run, monkeypatch, typed):
    monkeypatch.setenv("HOME", str(folder.parent))
    monkeypatch.setenv("USERPROFILE", str(folder.parent))
    run("y", typed, *CREATE)
    assert [(c["project_name"], c["directory"]) for c in _saved(folder)] == [("work", str(folder))]
    assert _snapshots(folder)[0].startswith("work/work_contents-")


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_a_link_to_a_folder_stays_a_link(folder, run):
    link = folder.parent / "current"
    link.symlink_to(folder)
    run("y", "../current", *CREATE)
    assert [(c["project_name"], c["directory"]) for c in _saved(folder)] == [("current", str(link))]


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
@pytest.mark.parametrize("typed", ["link/..", "../work/link/.."])
def test_two_dots_go_up_from_where_a_link_leads(folder, run, typed):
    other = folder.parent / "other"
    (other / "project").mkdir(parents=True)
    (folder / "link").symlink_to(other / "project")
    run("y", typed, *CREATE)
    assert [(c["project_name"], c["directory"]) for c in _saved(folder)] == [("other", str(other))]


@pytest.mark.skipif(os.name == "nt", reason="Windows does not look at what comes before two dots")
@pytest.mark.parametrize("typed", ["missing/..", "a.py/.."])
def test_two_dots_need_a_folder_before_them(folder, run, typed):
    out = run("y", typed, ".", *CREATE)
    assert "Invalid directory" in out


def test_a_configuration_saved_with_a_short_folder_is_still_found(folder, run):
    other = _entry(folder.parent, project_name="other")
    run("n", "1", "n", saved={"configurations": [other, _entry(".")], "last_directory": "."})
    assert _snapshots(folder)[0].startswith("demo/demo-")


def test_a_configuration_saved_with_a_short_folder_counts_as_one_of_five(folder, run):
    saved = [_entry(".", output_pattern=f"{n}.md", last_used=f"2020-01-0{n}") for n in range(1, 6)]
    run("n", "8", *CREATE, saved={"configurations": saved, "last_directory": "."})
    patterns = [c["output_pattern"] for c in _saved(folder)]
    assert patterns == ["2.md", "3.md", "4.md", "5.md", "work_contents-{time}.md"]


def test_a_configuration_saved_with_a_short_folder_is_not_saved_twice(folder, run):
    same = _entry(".", project_name="work", output_pattern="work_contents-{time}.md")
    out = run("n", "4", *CREATE, saved={"configurations": [same], "last_directory": "."})
    assert "duplicate" in out
    assert len(_saved(folder)) == 1


def test_a_saved_folder_that_is_gone_is_not_offered(folder, run):
    saved = {"configurations": [_entry(folder)], "last_directory": str(folder / "moved")}
    out = run("nowhere", ".", "1", "n", saved=saved)
    assert "moved" in out.replace("\n", "")
    assert _snapshots(folder)


def test_the_example_configuration_works(folder, run):
    saved = json.loads((ROOT / "config.json.example").read_text(encoding="utf-8"))
    saved["configurations"][0]["directory"] = saved["last_directory"] = str(folder)
    run("n", "1", "n", saved=saved)
    assert _snapshots(folder)[0].startswith("example-project/example-project_snapshot-")
    assert "Capture completed" in (folder / "project_snapshot.log").read_text()


@pytest.mark.parametrize("pattern", ["{date}.md", "{}.md", "{time.md", "{time.x}", "{time[x]}"])
def test_an_invalid_output_pattern_is_named(folder, run, pattern):
    with pytest.raises(ProjectSnapshotError, match="output pattern"):
        get_output_path("demo", pattern)
    saved = {"configurations": [_entry(folder, output_pattern=pattern)]}
    out = run("n", "1", saved=saved, code=1)
    assert f"Invalid output pattern: {pattern}" in out


def test_an_invalid_output_pattern_is_asked_for_again(folder, run):
    # Keep the folder, edit, keep the name, keep the bad pattern, then type another one
    answers = ["n", "2", "1", "y", "y", "n", "{day}", "n", "{project_name}", *CREATE[2:]]
    run(*answers, saved={"configurations": [_entry(folder, output_pattern="{date}.md")]})
    assert _saved(folder)[0]["output_pattern"] == "{project_name}-{time}.md"
    assert _snapshots(folder)[0].startswith("demo/demo-")


def test_square_brackets_are_shown_as_they_are(folder, run):
    entry = _entry(folder, project_name="a[b]", output_pattern="[/c]-{time}.md")
    entry["ignore_patterns"] = ["x[/d]"]
    # Edit: keep everything, look at the patterns and at a template, but do not add it
    answers = ["n", "2", "1", *["y"] * 8, "3", "4", "1", "n", "5", "n"]
    out = run(*answers, saved={"configurations": [entry]})
    for text in [
        "│ a[b] ",
        "Use 'a[b]' as the project name",
        "Use '[/c]-{time}.md' as the output",
        "1. x[/d]",
        "*.py[cod]",
        "Configuration: a[b]",
        "Output pattern: [/c]-{time}.md",
    ]:
        assert text in out
    assert _snapshots(folder)[0].startswith("a[b]/[/c]-")


def test_patterns_are_imported_from_a_file_as_git_reads_them(folder, run):
    (folder / "rules").write_bytes(b"\xef\xbb\xbf*.log\r\n# no\r\n\r\nIcon\r\r\nb\\ \n")
    run("n", *CREATE[:-2], "y", "1", "rules", "n")
    assert _saved(folder)[0]["ignore_patterns"] == ["*.log", "Icon\r", "b\\ "]


def test_the_path_of_the_snapshot_is_on_one_line(folder, run):
    name = "long-name-" * 12
    out = run("n", "1", "n", saved={"configurations": [_entry(folder, project_name=name)]})
    assert str(folder / "output" / _snapshots(folder)[0]) in out


def test_stopping_the_tool_shows_no_traceback(folder, monkeypatch, capsys):
    def stop(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stop)
    with pytest.raises(SystemExit) as end:
        main([])
    assert end.value.code == 130
    assert "Stopped" in capsys.readouterr().out
    assert not (folder / "config.json").exists()
