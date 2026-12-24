"""Ignore patterns select the same files as git does."""

import logging
import os
import shutil
import subprocess
import threading

import pytest

from project_capture.core.capture import save_project_contents
from project_capture.core.exceptions import ProjectSnapshotError

ON_WINDOWS = os.name == "nt"

# .gitignore files by folder, all other files, and the files that are not ignored
CASES = {
    "folder at any depth": (
        {"": "build/\n"},
        ["a.py", "build/x.o", "src/build/y.o", "src/buildings/z.py"],
        ["a.py", "src/buildings/z.py"],
    ),
    "folder pattern does not match a file": (
        {"": "build/\n"},
        ["src/build", "build/x"],
        ["src/build"],
    ),
    "all but one folder": (
        {"": "/*\n!/src/\n"},
        ["a.py", "src/b.py", "src/deep/c.py", "docs/d.md"],
        ["src/b.py", "src/deep/c.py"],
    ),
    "only one kind of file": (
        {"": "*\n!*/\n!*.py\n"},
        ["a.py", "a.log", "src/b.py", "src/c.log"],
        ["a.py", "src/b.py"],
    ),
    "all in a folder but one file": (
        {"": "logs/*\n!logs/keep.txt\ntmp/**\n!tmp/keep.txt\n"},
        ["logs/keep.txt", "logs/x.log", "tmp/keep.txt", "tmp/deep/x"],
        ["logs/keep.txt", "tmp/keep.txt"],
    ),
    "one star is one level, two stars are all": (
        {"": "one/*\n!one/open/\nall/**\n!all/open/\nb**\n"},
        ["one/x", "one/open/y", "all/x", "all/open/y", "bar", "c/bar", "c/a"],
        ["one/open/y", "c/a"],
    ),
    "nothing comes back from an ignored folder": (
        {"": "build/\n!build/keep.txt\n!keep.txt\n"},
        ["build/keep.txt", "keep.txt"],
        ["keep.txt"],
    ),
    "the last match wins": (
        {"": "*.log\n!important.log\nold/important.log\n"},
        ["a.log", "important.log", "old/important.log", "new/important.log"],
        ["important.log", "new/important.log"],
    ),
    "a subfolder has its own file": (
        {"web": "/dist\nnode_modules\n.env\n"},
        ["dist/a", ".env", "web/dist/b", "web/src/dist/c", "web/lib/node_modules/d", "www/.env"],
        ["dist/a", ".env", "web/src/dist/c", "www/.env"],
    ),
    "a subfolder overrides the folders above it": (
        {"": "*.log\n*.tmp\n", "web": "!keep.log\n", "web/deep": "keep.log\n!x.tmp\n"},
        ["keep.log", "web/keep.log", "web/x.tmp", "web/deep/keep.log", "web/deep/x.tmp"],
        ["web/keep.log", "web/deep/x.tmp"],
    ),
    "the file of an ignored folder is not read": (
        {"": "web/\n", "web": "!*\n"},
        ["a.py", "web/b.py"],
        ["a.py"],
    ),
    "comments, blank lines, spaces and Windows line ends": (
        {"": "# *.py\r\n\r\n*.log\r\nbuild/  \r\n"},
        ["a.py", "b.log", "build/c"],
        ["a.py"],
    ),
    "white space at the start belongs to the name": (
        {"": " a.log\n\tb.log\n"},
        ["a.log", " a.log", "b.log"],
        ["a.log", "b.log"],
    ),
    "a backslash with nothing after it": (
        {"": "a\\\nb\\/\n*.log\n"},
        ["a", "b/x", "c.log"],
        ["a", "b/x"],
    ),
    "only the last carriage return belongs to the line end": (
        {"": "Icon\r\r\n*.log\r*.txt\n"},
        ["Icon/a.py", "b.log", "c.txt"],
        ["Icon/a.py", "b.log", "c.txt"],
    ),
}
if not ON_WINDOWS:
    CASES["spaces that belong to the name"] = (
        {"": "b\\ \nc.txt   \nd /\ne\\ /  \nf\t/\ng\\   \n"},
        ["b", "b ", "c.txt", "d/x", "d /x", "e/x", "e /x", "f/x", "f\t/x", "g", "g "],
        ["b", "d/x", "e/x", "f/x", "g"],
    )
    CASES["other white space that belongs to the name"] = (
        {"": "Icon\r\r\na\t\nb\\\t\n"},
        ["Icon", "Icon\r", "a", "a\t", "b", "b\t"],
        ["Icon", "a", "b"],
    )
    CASES["a bracket that is not closed"] = ({"": "a[ /\nb[\t\n"}, ["a /x", "b\t"], ["a /x", "b\t"])
    CASES["two backslashes stand for one"] = (
        {"": "a\\\\  \nb\\\\\\ \nc\\\\ /\n"},
        ["a", "a\\", "a\\ ", "b\\", "b\\ ", "c\\/x", "c\\ /x"],
        ["a", "a\\ ", "b\\", "c\\/x"],
    )


def _project(folder, rules, files):
    for name in files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x\n")
    for where, text in rules.items():
        (folder / where).mkdir(parents=True, exist_ok=True)
        content = text if isinstance(text, bytes) else text.encode()
        (folder / where / ".gitignore").write_bytes(content)
    return folder


def _captured(folder, **options):
    output = folder.parent / "snap.md"
    options = {"use_local_gitignore": False, "max_workers": 1, **options}
    result = save_project_contents(folder, output, "demo", False, **options)
    lines = output.read_bytes().decode().split("\n")
    names = [line[4:] for line in lines if line.startswith("### ")]
    if ON_WINDOWS:
        names = [name.rstrip("\r").replace("\\", "/") for name in names]
    return sorted(name for name in names if not name.endswith(".gitignore")), result


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "proj").mkdir()
    return tmp_path / "proj"


@pytest.mark.parametrize(("rules", "files", "kept"), CASES.values(), ids=CASES)
def test_snapshot_holds_the_files_that_are_not_ignored(folder, rules, files, kept):
    assert _captured(_project(folder, rules, files))[0] == sorted(kept)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.parametrize(("rules", "files", "kept"), CASES.values(), ids=CASES)
def test_git_agrees_with_these_cases(folder, rules, files, kept):
    _project(folder, rules, files)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q", str(folder)], env=env, check=True)
    listing = subprocess.run(
        ["git", "-C", str(folder), "ls-files", "-coz", "--exclude-standard"],
        env=env,
        check=True,
        capture_output=True,
    )
    names = listing.stdout.decode().split("\0")
    assert sorted(n for n in names if n and not n.endswith(".gitignore")) == sorted(kept)


def test_entered_patterns_come_before_every_gitignore(folder):
    rules = {"": "*.log\ntmp/\n", "web": "!b.log\n*.py\n!docs/\n"}
    _project(folder, rules, ["a.log", "tmp/x", "web/b.log", "web/c.py", "web/docs/d"])
    entered = ["!a.log", "!tmp/", "b.log", "!web/c.py", "docs/"]
    assert _captured(folder, additional_patterns=entered)[0] == ["a.log", "tmp/x", "web/c.py"]


def test_project_files_are_only_read_when_asked(folder):
    _project(folder, {"": "a.log\n", "web": "b.log\n"}, ["a.log", "web/b.log"])
    assert _captured(folder, use_project_gitignore=False)[0] == ["a.log", "web/b.log"]


def test_the_working_folder_adds_its_patterns(folder, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _project(folder, {"": "!keep.log\n"}, ["a.log", "keep.log", "web/b.tmp"])
    assert _captured(folder, use_local_gitignore=True)[0] == ["a.log", "keep.log", "web/b.tmp"]
    (tmp_path / ".gitignore").write_text("*.log\n*.tmp\n")
    assert _captured(folder, use_local_gitignore=True)[0] == ["keep.log"]


@pytest.mark.parametrize(
    "text",
    [
        b"\xef\xbb\xbf*.log\n",
        b"caf\xe9/\n*.log\n",
        b"broken\\\n[z-a]\n*.log\n",
        b"x\\/\n!/\n!\n/\n*.log\n",
    ],
    ids=["byte order mark", "not UTF-8", "invalid pattern", "only a slash"],
)
def test_an_odd_line_does_not_stop_the_snapshot(folder, text):
    _project(folder, {"": text}, ["a.py", "b.log"])
    assert _captured(folder)[0] == ["a.py"]


def test_an_invalid_pattern_is_named_in_the_log(folder, caplog):
    _project(folder, {"": "# comment \\\nbroken\\\n"}, ["a.py"])
    with caplog.at_level(logging.WARNING):
        _captured(folder)
    assert "broken\\" in caplog.text
    assert "comment" not in caplog.text


@pytest.mark.skipif(ON_WINDOWS, reason="needs named pipes")
def test_a_named_pipe_is_not_read_for_patterns(folder):
    _project(folder, {}, ["web/a.py"])
    os.mkfifo(folder / "web" / ".gitignore")
    results = []
    run = threading.Thread(target=lambda: results.append(_captured(folder)), daemon=True)
    run.start()
    run.join(timeout=10)
    assert results, "still waiting for the pipe"
    names, result = results[0]
    assert names == ["web/a.py"]
    assert "Not a regular file" in result["errors"][0]


@pytest.mark.skipif(ON_WINDOWS, reason="needs symbolic links")
def test_a_link_to_an_ignore_file_only_counts_at_the_top(folder):
    _project(folder, {}, ["a.py", "b.log", "web/a.py", "web/b.log"])
    for name, link in (("py", folder / "web" / ".gitignore"), ("log", folder / ".gitignore")):
        rules = folder.parent / name
        rules.write_text(f"*.{name}\n")
        link.symlink_to(rules)
    assert _captured(folder)[0] == ["a.py", "web/a.py"]


def test_an_invalid_pattern_of_the_user_is_an_error(folder):
    _project(folder, {}, ["a.py"])
    with pytest.raises(ProjectSnapshotError, match=r"Invalid ignore pattern: secret\\$"):
        _captured(folder, additional_patterns=["*.log", "secret\\"])


@pytest.mark.skipif(ON_WINDOWS or os.geteuid() == 0, reason="every folder can be read")
def test_an_ignored_folder_is_not_opened(folder):
    _project(folder, {"": "node_modules/\n"}, ["a.js", "node_modules/b.js"])
    (folder / "node_modules").chmod(0)
    try:
        names, result = _captured(folder)
    finally:
        (folder / "node_modules").chmod(0o755)
    assert names == ["a.js"]
    assert result["errors"] == []
