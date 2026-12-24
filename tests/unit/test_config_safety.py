"""config.json, and every configuration in it, has to survive what the tool does."""

import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from project_capture.cli.main import main
from project_capture.core.config import is_duplicate_config, load_config, save_config
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.web import app as web


def _project(directory="/proj", **changes) -> dict:
    return {
        "project_name": "work",
        "directory": str(directory),
        "output_pattern": "work_contents-{time}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": "2020-01-01",
        **changes,
    }


NOT_OURS = {
    "another program": b'{"name": "my-app", "port": 3000}\n',
    "a list": b"[1, 2]\n",
    "cut off": b'{"configurations": [\n',
    "empty": b"",
    "not UTF-8": b'{"name": "caf\xe9"}\n',
    "one wrong value": json.dumps(
        {"configurations": [_project(), _project(include_in_prompt="yes")]}
    ).encode(),
    "wrong type of an app setting": b'{"configurations": [], "last_directory": 1}\n',
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text("print('a')\n")
    (tmp_path / "b.log").write_text("noise\n")
    return tmp_path


@pytest.fixture
def answers(monkeypatch):
    """Answer the questions of the command line tool. One question too many fails the test."""

    def give(*lines):
        left = iter(lines)
        monkeypatch.setattr("builtins.input", lambda *_: next(left))
        return left

    return give


@pytest.mark.parametrize("content", NOT_OURS.values(), ids=NOT_OURS)
def test_a_file_that_is_not_ours_is_reported_and_never_replaced(tmp_path, content):
    path = tmp_path / "config.json"
    path.write_bytes(content)

    with pytest.raises(ProjectSnapshotError, match="It was not changed"):
        load_config(str(path))
    with pytest.raises(ProjectSnapshotError, match="It was not changed"):
        save_config({"configurations": []}, str(path))

    assert path.read_bytes() == content


def test_a_config_file_that_cannot_be_opened_is_reported(tmp_path):
    (tmp_path / "config.json").mkdir()
    with pytest.raises(ProjectSnapshotError, match="cannot be read"):
        load_config(str(tmp_path / "config.json"))


def test_the_message_names_the_configuration_with_the_mistake(tmp_path):
    path = tmp_path / "config.json"
    path.write_bytes(NOT_OURS["one wrong value"])
    with pytest.raises(ProjectSnapshotError, match=r"configuration 2\."):
        load_config(str(path))


def test_command_line_stops_before_the_first_question(folder, answers, capsys):
    (folder / "config.json").write_bytes(NOT_OURS["another program"])
    answers()

    with pytest.raises(SystemExit) as stopped:
        main([])

    assert stopped.value.code == 1
    assert "It was not changed" in " ".join(capsys.readouterr().out.split())
    assert (folder / "config.json").read_bytes() == NOT_OURS["another program"]


def test_web_page_shows_the_problem_and_offers_nothing_to_save(folder):
    (folder / "config.json").write_bytes(NOT_OURS["another program"])

    page = AppTest.from_file(web.__file__, default_timeout=30).run()

    assert not page.exception
    assert "It was not changed" in page.error[0].value
    assert not page.button
    assert (folder / "config.json").read_bytes() == NOT_OURS["another program"]


def test_a_save_that_fails_halfway_keeps_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    save_config({"configurations": [_project()]}, str(path))
    before = path.read_text()

    def disk_full(_config, file, **_):
        file.write("{")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(json, "dump", disk_full)
    with pytest.raises(ProjectSnapshotError, match="No space left"):
        save_config({"configurations": []}, str(path))

    assert path.read_text() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.skipif(os.name == "nt", reason="links need extra rights on Windows")
def test_a_linked_config_file_stays_a_link(tmp_path):
    real = tmp_path / "dotfiles.json"
    save_config({"configurations": []}, str(real))
    link = tmp_path / "config.json"
    link.symlink_to(real)

    save_config({"configurations": [_project()]}, str(link))

    assert link.is_symlink()
    assert json.loads(real.read_text())["configurations"] == [_project()]


@pytest.mark.parametrize(
    "change",
    [
        {"project_name": "other"},
        {"directory": "/other"},
        {"output_pattern": "other-{time}.md"},
        {"include_in_prompt": False},
        {"ignore_patterns": ["*.log"]},
        {"use_local_gitignore": False},
        {"use_project_gitignore": False},
        {"use_parallel_processing": False},
        {"check_binary_content": False},
    ],
    ids=lambda change: next(iter(change)),
)
def test_any_other_setting_makes_a_new_configuration(change):
    assert not is_duplicate_config(_project(**change), [_project()])


def test_the_date_and_spelled_out_defaults_do_not_make_a_new_configuration():
    same = _project(
        last_used="2030-01-01",
        use_parallel_processing=True,
        check_binary_content=True,
        output_format="markdown",
    )
    assert is_duplicate_config(same, [_project()])
    assert is_duplicate_config(_project(), [_project(project_name="other"), same])


def _saved(folder: Path) -> list[dict]:
    return json.loads((folder / "config.json").read_text())["configurations"]


def _snapshots(folder: Path) -> list[Path]:
    return sorted((folder / "output").rglob("*.md"))


def test_new_ignore_patterns_are_saved_and_used(folder, answers):
    name = folder.name
    old = _project(folder, project_name=name, output_pattern=f"{name}_contents-{{time}}.md")
    save_config({"configurations": [old], "last_directory": str(folder)})
    # Keep the folder, create new, keep all defaults, add the pattern *.log, done, no copy
    answers("n", "4", *["y"] * 8, "3", "1", "*.log", "5", "n")

    main([])

    assert [c["ignore_patterns"] for c in _saved(folder)] == [[], ["*.log"]]
    text = _snapshots(folder)[0].read_text()
    assert "### a.py" in text
    assert "### b.log" not in text


def test_a_real_duplicate_runs_the_configuration_it_equals(folder, answers):
    name = folder.name
    other = _project(folder, project_name=name, output_pattern="other-{time}.md")
    same = _project(folder, project_name=name, output_pattern=f"{name}_contents-{{time}}.md")
    save_config({"configurations": [other, same], "last_directory": str(folder)})
    answers("n", "5", *["y"] * 7, "n", "n")

    main([])

    assert len(_saved(folder)) == 2
    assert [path.name.split("-")[0] for path in _snapshots(folder)] == [f"{name}_contents"]
