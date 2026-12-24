"""The web interface, run by Streamlit's own test runner."""

import json
import logging
from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import project_capture
from project_capture.core.capture import FileProcessor
from project_capture.core.constants import MAX_CONFIGS_PER_PROJECT

APP = Path(project_capture.__file__).parent / "web" / "app.py"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text("x = 1\n")
    yield Path.cwd()
    for handler in logging.getLogger("snapshot").handlers:
        handler.close()


def _entry(directory, name, **settings):
    return {
        "project_name": name,
        "directory": str(directory),
        "output_pattern": f"{name}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": "2026-01-01",
        **settings,
    }


def _open(folder, *configurations):
    (folder / "config.json").write_text(json.dumps({"configurations": configurations}))
    return AppTest.from_file(str(APP), default_timeout=60).run()


def _saved(folder):
    return json.loads((folder / "config.json").read_text())["configurations"]


def _click(app, label):
    next(button for button in app.button if button.label == label).click()
    app.run()
    assert not app.exception


def _select(app, start):
    box = app.selectbox[0]
    box.select(next(option for option in box.options if option.startswith(start)))
    app.run()
    assert not app.exception


def _snapshots(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.md"))


def test_a_configuration_saved_earlier_can_be_used(folder):
    app = _open(folder, _entry(folder, "demo"))
    _click(app, "Generate Snapshot")
    assert "Snapshot generated!" in app.success[0].value
    assert _snapshots(folder) == ["output/demo/demo.md"]
    assert app.code[-1].value == str(folder / "output" / "demo" / "demo.md")


def test_the_selected_configuration_is_the_one_that_runs(folder):
    app = _open(folder, _entry(folder, "alpha"), _entry(folder, "beta"))
    app.radio[0].set_value("Edit").run()
    _click(app, "Save Configuration")  # alpha
    _select(app, "2. beta")
    assert "**Project Name:** beta" in [text.value for text in app.markdown]
    _click(app, "Generate Snapshot")
    assert _snapshots(folder) == ["output/beta/beta.md"]


def test_a_folder_can_be_written_the_short_way(folder):
    app = _open(folder, _entry(".", "demo"))
    assert app.selectbox[0].options == ["1. demo (demo.md)", "Create New"]
    app.text_input[0].set_value(".").run()
    assert app.selectbox[0].options == ["1. demo (demo.md)", "Create New"]
    _select(app, "Create New")
    assert app.text_input[1].value == folder.name


def test_configurations_with_the_same_name_are_told_apart(folder):
    first = _entry(folder, "same", output_pattern="one.md")
    second = _entry(folder, "same", output_pattern="two.md")
    app = _open(folder, first, second)
    _select(app, "2. same")
    _click(app, "Generate Snapshot")
    assert _snapshots(folder) == ["output/same/two.md"]
    app.radio[0].set_value("Delete").run()
    assert not app.success
    _click(app, "Confirm Deletion")
    assert app.success[0].value == "Configuration deleted!"
    assert not app.run().success
    assert [c["output_pattern"] for c in _saved(folder)] == ["one.md"]


def test_a_double_click_does_not_delete_a_second_configuration(folder):
    app = _open(folder, _entry(folder, "one"), _entry(folder, "two"))
    app.radio[0].set_value("Delete").run()
    _click(app, "Confirm Deletion")
    assert [c["project_name"] for c in _saved(folder)] == ["two"]
    assert app.radio[0].value == "Use"
    assert [button.label for button in app.button] == ["Generate Snapshot"]


def test_another_folder_shows_its_own_configurations(folder):
    other = folder / "other"
    other.mkdir()
    app = _open(folder, _entry(folder, "alpha"), _entry(other, "gamma"))
    app.radio[0].set_value("Edit").run()
    _click(app, "Save Configuration")
    app.text_input[0].set_value(str(other)).run()
    assert not app.exception
    assert app.selectbox[0].value == "1. gamma (gamma.md)"
    assert app.radio[0].value == "Use"


def test_the_settings_of_the_configuration_are_used(folder):
    project = folder / "project"
    project.mkdir()
    for name in ("one.py", "two.py", "three.py"):
        (project / name).write_text(f"# this is {name}\n")
    (folder / ".gitignore").write_text("one.py\n")
    (project / ".gitignore").write_text("two.py\n")
    settings = {"use_local_gitignore": False, "use_project_gitignore": False}
    app = _open(folder, _entry(project, "demo", ignore_patterns=["three.py"], **settings))
    app.text_input[0].set_value(str(project)).run()
    _click(app, "Generate Snapshot")
    text = (folder / "output" / "demo" / "demo.md").read_text()
    assert [name for name in ("one", "two", "three") if f"# this is {name}.py" in text] == [
        "one",
        "two",
    ]


def test_files_that_failed_are_listed(folder, monkeypatch):
    def fail(self, path):
        raise PermissionError(f"no access to {path.name}")

    monkeypatch.setattr(FileProcessor, "read_file", fail)
    app = _open(folder, _entry(folder, "demo"))
    _click(app, "Generate Snapshot")
    assert app.warning[0].value == "Some errors occurred:"
    assert "no access to a.py" in app.code[-1].value


def test_nothing_is_generated_without_a_configuration(folder):
    app = _open(folder)
    _click(app, "Generate Snapshot")
    assert app.error[0].value == "Please select or create a configuration first."
    assert _snapshots(folder) == []


def test_the_configuration_stays_selected_when_its_date_changes(folder):
    app = _open(folder, _entry(folder, "alpha"), _entry(folder, "beta"))
    app.session_state["last_config"] = _entry(folder, "beta")  # As if saved before midnight
    app.run()
    _click(app, "Generate Snapshot")
    assert app.run().selectbox[0].value == "2. beta (beta.md)"


def test_using_a_configuration_keeps_it_from_being_replaced(folder):
    names = [f"c{number}" for number in range(MAX_CONFIGS_PER_PROJECT)]
    app = _open(folder, *[_entry(folder, name) for name in names])
    _click(app, "Generate Snapshot")
    assert _saved(folder)[0]["last_used"] == datetime.now().strftime("%Y-%m-%d")
    _select(app, "Create New")
    _click(app, "Save Configuration")
    assert "It replaced the oldest" in app.success[0].value
    assert [c["project_name"] for c in _saved(folder)] == ["c0", *names[2:], folder.name]
    assert app.selectbox[0].value.startswith(f"{MAX_CONFIGS_PER_PROJECT}. {folder.name}")


def test_editing_keeps_the_settings_that_the_form_does_not_show(folder):
    hidden = {"use_parallel_processing": False, "check_binary_content": False}
    app = _open(folder, _entry(folder, "demo", **hidden))
    app.radio[0].set_value("Edit").run()
    app.text_input[1].input("renamed")
    _click(app, "Save Configuration")
    assert app.success[0].value == "Configuration saved!"
    today = datetime.now().strftime("%Y-%m-%d")
    renamed = _entry(folder, "demo", **hidden) | {"project_name": "renamed", "last_used": today}
    assert _saved(folder) == [renamed]


def test_ignore_patterns_are_edited_as_text(folder):
    app = _open(folder, _entry(folder, "demo", ignore_patterns=["*.one", "*.two", "*.three"]))
    app.radio[0].set_value("Edit").run()
    assert app.text_area[0].value == "*.one\n*.two\n*.three"
    app.text_area[0].input("*.two\n\n!keep.two\n*.three\n")
    _click(app, "Save Configuration")
    assert _saved(folder)[0]["ignore_patterns"] == ["*.two", "!keep.two", "*.three"]
    _click(app, "Save Configuration")
    assert _saved(folder)[0]["ignore_patterns"] == ["*.two", "!keep.two", "*.three"]


def test_text_that_was_not_saved_stays_with_its_configuration(folder):
    other = folder / "other"
    other.mkdir()
    app = _open(folder, _entry(folder, "one"), _entry(folder, "two"), _entry(other, "one"))
    app.radio[0].set_value("Edit").run()
    # A browser keeps text that was typed for as long as the field has the same id
    ids = [app.text_area[0].id]
    _select(app, "2. two")
    ids.append(app.text_area[0].id)
    app.text_input[0].set_value(str(other)).run()
    assert app.selectbox[0].value == "1. one (one.md)"
    app.radio[0].set_value("Edit").run()
    ids.append(app.text_area[0].id)
    assert len(set(ids)) == 3
