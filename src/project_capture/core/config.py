import json
import logging
from datetime import datetime
from pathlib import Path
from typing import cast

from project_capture.core.capture import atomic_write
from project_capture.core.constants import CONFIG_FILE, MAX_CONFIGS_PER_PROJECT
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.types import (
    AppConfig,
    ProjectConfig,
    is_valid_app_config,
    is_valid_project_config,
)
from project_capture.core.utils import full_path

logger = logging.getLogger("snapshot")

# What a configuration means when it leaves these settings out
OPTIONAL_SETTINGS = {
    "use_parallel_processing": True,
    "check_binary_content": True,
    "output_format": "markdown",
}


def _with_gitignore_defaults(raw: dict) -> dict:
    completed = dict(raw)
    completed.setdefault("use_local_gitignore", True)
    completed.setdefault("use_project_gitignore", True)
    return completed


def _not_usable(config_file: str, problem: str) -> ProjectSnapshotError:
    return ProjectSnapshotError(
        f"{config_file} {problem}. It was not changed. "
        "Correct it, move it, or run Project Snapshot from another folder."
    )


def load_config(config_file: str = CONFIG_FILE) -> AppConfig:
    """
    Read the saved configurations.

    A file that cannot be used raises an error. Treating it as empty would let the next save
    replace it, and a config.json often belongs to another program.
    """
    path = Path(config_file)
    if not path.exists():
        return {"configurations": []}

    try:
        loaded = json.loads(path.read_bytes())
    except (OSError, ValueError) as e:
        raise _not_usable(config_file, f"cannot be read ({e})") from e

    if not isinstance(loaded, dict) or not isinstance(loaded.get("configurations"), list):
        raise _not_usable(config_file, "is not a Project Snapshot configuration")

    loaded["configurations"] = [
        _with_gitignore_defaults(item) if isinstance(item, dict) else item
        for item in loaded["configurations"]
    ]
    for number, item in enumerate(loaded["configurations"], start=1):
        if not is_valid_project_config(item):
            raise _not_usable(config_file, f"has a mistake in configuration {number}")
    if not is_valid_app_config(loaded):
        raise _not_usable(config_file, "has a setting of the wrong type")

    return cast(AppConfig, loaded)


def save_config(config: AppConfig, config_file: str = CONFIG_FILE) -> None:
    if not is_valid_app_config(config):
        raise ProjectSnapshotError("Refusing to save an invalid configuration")
    load_config(config_file)  # Raises if the file there is not ours to replace
    try:
        with atomic_write(Path(config_file).resolve()) as f:
            json.dump(config, f, indent=4)
    except OSError as e:
        logger.error(f"Error writing to {config_file}: {e}")
        raise ProjectSnapshotError(f"Failed to save configuration: {e}") from e


def create_default_config(root_directory: str | Path) -> ProjectConfig:
    """
    Create a default configuration for a project.

    Args:
        root_directory (str | Path): The root directory of the project.

    Returns:
        ProjectConfig: A default configuration.
    """
    project_name = Path(root_directory).name
    timestamp = "{time}"

    config = {
        "project_name": project_name,
        "directory": str(root_directory),
        "output_pattern": f"{project_name}_contents-{timestamp}.md",
        "include_in_prompt": True,
        "use_local_gitignore": True,
        "use_project_gitignore": True,
        "ignore_patterns": [],
        "last_used": datetime.now().strftime("%Y-%m-%d"),
    }

    if not is_valid_project_config(config):
        raise ProjectSnapshotError("Failed to create valid default configuration")

    return config


def configurations_of(config: AppConfig, folder: str | Path) -> list[ProjectConfig]:
    """The configurations of a folder. Older versions saved it as it was typed, such as "."."""
    return [c for c in config["configurations"] if full_path(c["directory"]) == full_path(folder)]


def is_duplicate_config(new_config: ProjectConfig, existing_configs: list[ProjectConfig]) -> bool:
    """Whether one of the existing configurations has all the same settings. The date is not one."""

    def settings(config: ProjectConfig) -> dict[str, object]:
        folder = full_path(config["directory"])
        return {**OPTIONAL_SETTINGS, **config, "directory": folder, "last_used": None}

    return any(settings(config) == settings(new_config) for config in existing_configs)


def add_configuration(app_config: AppConfig, new_config: ProjectConfig) -> None:
    """
    Add a new configuration, managing the maximum number of configurations per project.

    Args:
        app_config (AppConfig): The application configuration.
        new_config (ProjectConfig): The new configuration to add.
    """
    matching_configs = configurations_of(app_config, new_config["directory"])

    if len(matching_configs) >= MAX_CONFIGS_PER_PROJECT:
        # Remove the oldest configuration for this project
        oldest_config = min(
            matching_configs,
            key=lambda x: datetime.strptime(x["last_used"], "%Y-%m-%d"),
        )
        app_config["configurations"].remove(oldest_config)
        logger.info(f"Removed oldest configuration for {new_config['project_name']}")

    app_config["configurations"].append(new_config)
    logger.info(f"Added new configuration for {new_config['project_name']}")


def update_configuration(app_config: AppConfig, index: int, updated_config: ProjectConfig) -> None:
    """
    Update an existing configuration.

    Args:
        app_config (AppConfig): The application configuration.
        index (int): The index of the configuration to update.
        updated_config (ProjectConfig): The updated configuration.
    """
    if 0 <= index < len(app_config["configurations"]):
        app_config["configurations"][index] = updated_config
        logger.info(f"Updated configuration for {updated_config['project_name']}")
    else:
        raise ProjectSnapshotError(f"Invalid configuration index: {index}")


def delete_configuration(app_config: AppConfig, index: int) -> None:
    """
    Delete a configuration.

    Args:
        app_config (AppConfig): The application configuration.
        index (int): The index of the configuration to delete.
    """
    if 0 <= index < len(app_config["configurations"]):
        deleted_config = app_config["configurations"].pop(index)
        logger.info(f"Deleted configuration for {deleted_config['project_name']}")
    else:
        raise ProjectSnapshotError(f"Invalid configuration index: {index}")
