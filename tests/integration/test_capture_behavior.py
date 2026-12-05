from project_capture.core.capture import save_project_contents


def test_snapshot_keeps_text_skips_binary_and_honors_gitignore(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "hello.py").write_text("print('hi')\n")
    (project / "notes.log").write_text("noise\n")
    (project / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (project / ".gitignore").write_text("*.log\n")
    output = tmp_path / "snap.md"

    result = save_project_contents(
        project,
        output,
        "demo",
        True,
        use_local_gitignore=False,
        use_project_gitignore=True,
        max_workers=1,
    )

    text = output.read_text()
    assert "### hello.py" in text
    assert "print('hi')" in text
    assert "<project_contents>" in text
    assert "</project_contents>" in text
    assert "notes.log" not in text
    assert "Binary file, content not displayed." in text
    assert result["processed"] == 2
    assert result["skipped"] == 1
    assert result["errors"] == []
    assert result["output_path"] == str(output)


def test_additional_patterns_exclude_files(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "keep.py").write_text("keep\n")
    (project / "drop.txt").write_text("drop\n")
    output = tmp_path / "snap.md"

    result = save_project_contents(
        project,
        output,
        "demo",
        False,
        additional_patterns=["*.txt"],
        use_local_gitignore=False,
        use_project_gitignore=False,
        max_workers=1,
    )

    text = output.read_text()
    assert "keep.py" in text
    assert "drop.txt" not in text
    assert "<project_contents>" not in text
    assert result["processed"] == 1
    assert result["skipped"] == 0
