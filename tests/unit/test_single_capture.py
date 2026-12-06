import ast
from pathlib import Path

SRC = Path("src/project_capture")


def test_save_project_contents_is_defined_once():
    found = []
    for path in Path("src").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "save_project_contents"
            ):
                found.append(path.as_posix())
    assert found == ["src/project_capture/core/capture.py"], (
        "save_project_contents lives in project_capture.core.capture. "
        f"Delete the extra definitions: {found}"
    )


def test_no_unwired_capture_side_modules():
    assert not (SRC / "core" / "capture_legacy.py").exists(), (
        "Use project_capture.core.capture. Do not add capture_legacy.py."
    )
    assert not (SRC / "core" / "capture_async_legacy.py").exists(), (
        "Use project_capture.core.capture. Do not add capture_async_legacy.py."
    )
    assert not (SRC / "formats").exists(), (
        "Capture writes markdown in project_capture.core.capture. "
        "Do not add a formats package nothing calls."
    )
    assert not (SRC / "core" / "security.py").exists(), (
        "Do not add a secret scanner nothing calls. Wire it into capture or leave it out."
    )
