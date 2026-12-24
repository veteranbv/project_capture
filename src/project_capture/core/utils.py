import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import pyperclip
from pathvalidate import sanitize_filename as validate_filename

from project_capture.core.exceptions import ProjectSnapshotError


def configure_logging(log_file: str = "project_snapshot.log") -> logging.Logger:
    """
    Configure logging settings for the application.

    Args:
        log_file (str, optional): Path to the log file. Defaults to "project_snapshot.log".

    Returns:
        logging.Logger: Configured logger instance
    """
    logger = logging.getLogger("snapshot")
    logger.setLevel(logging.INFO)

    # Clear any existing handlers
    if logger.handlers:
        logger.handlers.clear()

    # File handler for logging to a file
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Add console handler if running from command line
    if sys.stdin.isatty():
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)
        console_format = logging.Formatter("%(levelname)s: %(message)s")
        console_handler.setFormatter(console_format)
        logger.addHandler(console_handler)

    return logger


def copy_to_clipboard(text: str) -> bool:
    """
    Copy the given text to the system clipboard.

    Args:
        text (str): Text to copy to clipboard

    Returns:
        bool: True if successful, False otherwise
    """
    try:
        pyperclip.copy(text)
        return True
    except Exception as e:
        logging.error(f"Error copying to clipboard: {e!s}")
        return False


def sanitize_filename(filename: str) -> str:
    """
    Sanitize the filename to ensure it's valid and safe.

    Args:
        filename (str): Filename to sanitize

    Returns:
        str: Sanitized filename
    """
    return str(validate_filename(filename))


def full_path(folder: str | Path) -> Path:
    """
    Get the full path of a folder that was typed, for example as ".", ".." or "~/work".

    Links are kept, because they can point to another folder tomorrow.

    Args:
        folder (str | Path): The folder as it was typed

    Returns:
        Path: The full path
    """
    path = Path.cwd() / os.path.expanduser(folder)  # noqa: PTH111
    # A path that does not exist stays as it is. Without "missing/.." it would be another folder.
    if ".." in path.parts and os.path.isdir(path):  # noqa: PTH112
        # It goes up from where a link leads, so everything before the last one is resolved
        end = len(path.parts) - path.parts[::-1].index("..")
        path = Path(*path.parts[:end]).resolve().joinpath(*path.parts[end:])
    return path


def get_subdirectories(path: str | Path) -> list[Path]:
    """
    Get all subdirectories in the given path.

    Args:
        path (str | Path): The directory path to scan

    Returns:
        List[Path]: List of subdirectory paths
    """
    try:
        return [d for d in Path(path).iterdir() if d.is_dir()]
    except (PermissionError, FileNotFoundError) as e:
        logging.error(f"Error getting subdirectories of {path}: {e!s}")
        return []


def get_output_path(project_name: str, output_pattern: str, base_dir: Path | None = None) -> Path:
    """
    Get the output file path based on the project name and output pattern.

    Args:
        project_name (str): The name of the project
        output_pattern (str): The output filename pattern, with {time} and {project_name}
        base_dir (Optional[Path]): Base directory for output. Defaults to current working directory.

    Returns:
        Path: The full output file path
    """
    timestamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    try:
        output_filename = output_pattern.format(time=timestamp, project_name=project_name)
    except (AttributeError, LookupError, TypeError, ValueError) as e:
        raise ProjectSnapshotError(
            f"Invalid output pattern: {output_pattern} (it can contain {{time}} and {{project_name}})"
        ) from e

    if base_dir is None:
        base_dir = Path.cwd()

    output_path = base_dir / "output" / project_name / output_filename
    return output_path
