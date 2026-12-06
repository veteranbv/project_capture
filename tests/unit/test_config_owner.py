import ast
import json
from pathlib import Path

import pytest

from project_capture.core.config import (
    add_configuration,
    is_valid_app_config,
    load_config,
    save_config,
)
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.types import is_valid_project_config

OWNERS = (
    "src/project_capture/core/config.py",
    "src/project_capture/cli/main.py",
    "src/project_capture/web/app.py",
)


def _assigned_names(path: str) -> set[str]:
    tree = ast.parse(Path(path).read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_config_constants_are_assigned_only_in_constants_py():
    for path in OWNERS:
        assigned = _assigned_names(path)
        assert "CONFIG_FILE" not in assigned, path
        assert "MAX_CONFIGS_PER_PROJECT" not in assigned, path


def test_cli_uses_the_shared_config_functions():
    from project_capture.cli.main import (
        add_configuration as cli_add,
    )
    from project_capture.cli.main import (
        delete_configuration as cli_delete,
    )
    from project_capture.cli.main import (
        is_duplicate_config as cli_duplicate,
    )
    from project_capture.cli.main import (
        load_config as cli_load,
    )
    from project_capture.cli.main import (
        save_config as cli_save,
    )
    from project_capture.cli.main import (
        update_configuration as cli_update,
    )
    from project_capture.core import config

    assert cli_add is config.add_configuration
    assert cli_duplicate is config.is_duplicate_config
    assert cli_delete is config.delete_configuration
    assert cli_update is config.update_configuration
    assert cli_load is config.load_config
    assert cli_save is config.save_config


def test_web_uses_the_shared_config_functions():
    from project_capture.core import config
    from project_capture.web import app as web

    assert web.load_config is config.load_config
    assert web.save_config is config.save_config
    assert web.create_default_config is config.create_default_config
    assert web.add_configuration is config.add_configuration
    assert web.delete_configuration is config.delete_configuration


def _project(name: str, day: str, directory: str = "/proj") -> dict:
    return {
        "project_name": name,
        "directory": directory,
        "output_pattern": "{time}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": day,
    }


def test_sixth_config_for_a_directory_drops_only_the_oldest():
    app = {"configurations": []}
    for day in range(1, 6):
        add_configuration(app, _project(f"p{day}", f"2020-01-0{day}"))
    add_configuration(app, _project("other", "2019-01-01", directory="/other"))
    add_configuration(app, _project("p6", "2020-01-06"))

    kept = [item["project_name"] for item in app["configurations"]]
    assert kept == ["p2", "p3", "p4", "p5", "other", "p6"]


def test_project_config_requires_gitignore_flags():
    raw = {
        "project_name": "demo",
        "directory": "/tmp/demo",
        "output_pattern": "demo-{time}.md",
        "include_in_prompt": True,
        "ignore_patterns": [],
        "last_used": "2020-01-01",
    }
    assert is_valid_project_config(raw) is False


def test_load_config_fills_missing_gitignore_flags(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "configurations": [
                    {
                        "project_name": "demo",
                        "directory": "/tmp/demo",
                        "output_pattern": "demo-{time}.md",
                        "include_in_prompt": True,
                        "ignore_patterns": [],
                        "last_used": "2020-01-01",
                    }
                ]
            }
        )
    )

    loaded = load_config(str(path))
    project = loaded["configurations"][0]
    assert project["use_local_gitignore"] is True
    assert project["use_project_gitignore"] is True


def test_save_config_rejects_a_project_missing_gitignore_flags(tmp_path):
    path = tmp_path / "config.json"
    raw = {
        "configurations": [
            {
                "project_name": "demo",
                "directory": "/tmp/demo",
                "output_pattern": "demo-{time}.md",
                "include_in_prompt": True,
                "ignore_patterns": [],
                "last_used": "2020-01-01",
            }
        ]
    }
    assert is_valid_app_config(raw) is False
    with pytest.raises(ProjectSnapshotError):
        save_config(raw, str(path))
    assert not path.exists()
