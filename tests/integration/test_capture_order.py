import time
from pathlib import Path
from unittest.mock import patch

from project_capture.core.capture import save_project_contents


def test_file_sections_follow_sorted_paths_when_later_files_finish_first(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("A\n")
    (project / "b.txt").write_text("B\n")
    (project / "c.txt").write_text("C\n")
    output = tmp_path / "snap.md"
    original = Path.read_text

    def slow_read(self, *args, **kwargs):
        if self.name == "a.txt":
            time.sleep(0.4)
        elif self.name == "b.txt":
            time.sleep(0.2)
        return original(self, *args, **kwargs)

    with patch.object(Path, "read_text", slow_read):
        result = save_project_contents(
            project,
            output,
            "demo",
            False,
            use_local_gitignore=False,
            use_project_gitignore=False,
            max_workers=3,
        )

    text = output.read_text()
    assert text.index("### a.txt") < text.index("### b.txt") < text.index("### c.txt")
    assert result["file_types"].get(".txt") == 3


def test_snapshot_omits_its_temp_file_when_output_is_inside_the_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("A\n")
    output = project / "snap.md"

    kwargs = {
        "include_in_prompt": False,
        "use_local_gitignore": False,
        "use_project_gitignore": False,
        "max_workers": 1,
    }
    save_project_contents(project, output, "demo", **kwargs)
    save_project_contents(project, output, "demo", **kwargs)

    text = output.read_text()
    assert "### a.txt" in text
    assert ".tmp" not in text
    assert "### snap.md" not in text
