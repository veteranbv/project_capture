"""A snapshot shows every project file as it is, and nothing that is not part of the project."""

import json
import logging
import os
import threading
from itertools import pairwise

import pytest
from markdown_it import MarkdownIt

from project_capture.core.capture import StreamingCapture, save_project_contents
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.utils import configure_logging

NOT_ON_WINDOWS = pytest.mark.skipif(os.name == "nt", reason="not available on Windows")


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    return folder


def _write(folder, files):
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())


def _snapshot(folder, output=None, **options):
    output = output or folder.parent / "snap.md"
    options = {"use_local_gitignore": False, "max_workers": 1, **options}
    result = save_project_contents(folder, output, "demo", True, **options)
    return output.read_text(encoding="utf-8"), result


def _sections(text):
    """The files of a snapshot and their content, as a Markdown reader sees them."""
    sections, name = {}, None
    tokens = MarkdownIt("commonmark").parse(text)
    for previous, token in pairwise(tokens):
        if previous.type == "heading_open" and previous.tag == "h3":
            name = token.content.replace("\\", "/")  # Windows paths
        elif token.type == "fence" and name:
            sections[name] = token.content
            name = None
    return sections


def _tree(text):
    return text.split("## Directory Tree\n\n```\n")[1].split("```\n")[0]


def test_tree_lists_every_folder_above_what_is_in_it(project):
    _write(project, dict.fromkeys(["a/b/c/one.py", "a/b/two.py", "a/three.py", "z.py"], "1\n"))
    assert _tree(_snapshot(project)[0]) == (
        "proj/\n"
        "    a/\n"
        "        b/\n"
        "            c/\n"
        "                one.py\n"
        "            two.py\n"
        "        three.py\n"
        "    z.py\n"
    )


FILES = {
    "code.py": '"""Example:\n\n```python\nrun()\n```\n"""\nLAST = 1\n',
    "four.txt": "````\n```\n````\n",
    "README.md": "# Title\n\n- one_two *three*\n\n```sh\nmake test\n```\n\nSee [docs](https://x.y/a_b).\n",
    "after.py": "AFTER = 1\n",
}


def test_files_come_out_exactly_as_they_are(project):
    _write(project, FILES)
    assert _sections(_snapshot(project)[0]) == FILES


@pytest.mark.parametrize("character", ["é", "€", "😀"])
def test_text_is_kept_when_a_character_crosses_the_checked_part(project, character):
    size = len(character.encode())
    files = {f"{n}.txt": "x" * (8192 - n) + character + "\n" for n in range(size + 1)}
    _write(project, files)
    text, result = _snapshot(project)
    assert _sections(text) == files
    assert result["skipped"] == 0


def test_files_that_are_not_text_are_still_skipped(project):
    _write(project, {"latin.txt": b"caf\xe9", "long.txt": b"x" * 9000 + b"\0", "nul.dat": b"a\0b"})
    text, result = _snapshot(project)
    # Only the first 8 KB are checked, so a NUL byte after them goes unnoticed
    assert result["skipped"] == 2
    assert text.count("Binary file, content not displayed.") == 2


def test_version_control_data_is_never_part_of_the_project(project):
    secret = "https://user:TOKEN@example.com/x.git"
    _write(
        project,
        {
            ".git/config": secret,
            "module/.git": f"gitdir: {secret}\n",
            ".hg/hgrc": secret,
            "old/.svn/entries": secret,
            ".gitignore": "!.git/\n!.git\n",
            ".github/ci.yml": "on: push\n",
            "git/a.py": "1\n",
        },
    )
    text, _ = _snapshot(project)
    assert "TOKEN" not in text
    assert sorted(_sections(text)) == [".github/ci.yml", ".gitignore", "git/a.py"]


def test_what_the_tool_wrote_itself_is_left_out(project, monkeypatch):
    monkeypatch.chdir(project)
    settings = {
        "project_name": "demo",
        "directory": str(project),
        "output_pattern": "{time}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": "2020-01-01",
    }
    kept = {
        "README.md": "# Project Snapshot: a tool\n\nText.\n",
        "output/report.txt": "written by hand\n",
        "web/config.json": '{"configurations": [], "port": 1}\n',
        "api/config.json": '["not ours"]\n',
        "cli/config.json": "not even JSON\n",
    }
    _write(project, kept)
    _write(project, {"config.json": json.dumps({"configurations": [settings]})})
    _write(project, {"project_snapshot.log": "INFO\n"})

    texts = [
        _snapshot(project, project / "output" / "demo" / f"{n}.md", max_workers=n + 1)[0]
        for n in range(3)
    ]

    assert _sections(texts[0]) == kept
    assert texts[1] == texts[0]
    assert texts[2] == texts[0]
    assert "demo/" not in _tree(texts[2])


def test_a_folder_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(ProjectSnapshotError, match="gone"):
        _snapshot(tmp_path / "gone")
    assert not (tmp_path / "snap.md").exists()


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="every folder can be read by this user"
)
def test_a_folder_that_cannot_be_read_is_reported(project):
    _write(project, {"a.py": "1\n", "locked/b.py": "2\n"})
    (project / "locked").chmod(0)
    try:
        text, result = _snapshot(project)
    finally:
        (project / "locked").chmod(0o755)
    assert list(_sections(text)) == ["a.py"]
    assert len(result["errors"]) == 1
    assert "locked" in result["errors"][0]


@NOT_ON_WINDOWS
def test_a_named_pipe_does_not_hang_the_snapshot(project):
    _write(project, {"a.py": "1\n"})
    os.mkfifo(project / "pipe")
    results = []
    run = threading.Thread(target=lambda: results.append(_snapshot(project)), daemon=True)
    run.start()
    run.join(timeout=10)
    assert results, "still waiting for the pipe"
    text, result = results[0]
    assert _sections(text)["a.py"] == "1\n"
    assert "Not a regular file" in result["errors"][0]


@NOT_ON_WINDOWS
def test_the_log_file_names_the_file_that_failed(project, tmp_path):
    (project / "broken").symlink_to(project / "gone")
    configure_logging(str(tmp_path / "run.log"))
    try:
        _snapshot(project)
    finally:
        for handler in logging.getLogger("snapshot").handlers:
            handler.close()
        logging.getLogger("snapshot").handlers.clear()
    assert "broken" in (tmp_path / "run.log").read_text()


def test_an_interrupted_snapshot_leaves_nothing_behind(project, monkeypatch):
    def interrupted(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(StreamingCapture, "_write_directory_tree", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _snapshot(project, project / "output" / "snap.md")
    assert list((project / "output").iterdir()) == []


def test_files_known_by_name_get_a_language(project):
    _write(project, {"Dockerfile": "FROM x\n", "Makefile": "a:\n", ".gitignore": "x\n"})
    text, _ = _snapshot(project)
    for language in ("dockerfile", "makefile", "gitignore"):
        assert f"```{language}\n" in text
