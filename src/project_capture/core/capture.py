"""
Improved capture module with streaming output, better error handling, and modern Python features.
No async dependencies required.
"""

import codecs
import json
import logging
import mmap
import os
import re
import stat
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO, cast

import pathspec

from project_capture.core.constants import (
    BINARY_EXTENSIONS,
    CONFIG_FILE,
    DEFAULT_LOG_FILE,
    LANGUAGE_MAP,
    VERSION_CONTROL_NAMES,
)
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.types import ProjectContentsResult, is_valid_app_config

# The logger that configure_logging() connects to the log file
logger = logging.getLogger("snapshot")

# How every snapshot starts
SNAPSHOT_START = re.compile(
    r"# Project Snapshot: .*\r?\n\r?\n(<project_contents>\r?\n)?## Directory Tree\r?\n"
)


def is_own_file(path: Path, content: str) -> bool:
    """Whether this tool wrote the file: an earlier snapshot, its log or its settings."""
    if path.name == DEFAULT_LOG_FILE:
        return True
    if path.name == CONFIG_FILE:
        try:
            config = json.loads(content)
        except ValueError:
            return False
        return is_valid_app_config(config) and bool(config["configurations"])
    return SNAPSHOT_START.match(content) is not None


@dataclass
class FileResult:
    """Result of processing a single file."""

    path: Path
    content: str = ""
    processed: bool = True
    skipped: bool = False
    own: bool = False
    error: str | None = None
    size: int = 0
    lines: int = 0


@dataclass
class CaptureStatistics:
    """Statistics for the capture operation."""

    processed_files: int = 0
    skipped_files: int = 0
    total_lines: int = 0
    total_size: int = 0
    errors: list[str] = field(default_factory=list)
    file_types: dict[str, int] = field(default_factory=dict)
    start_time: float = field(default_factory=time.time)

    @property
    def elapsed_time(self) -> float:
        return time.time() - self.start_time


@contextmanager
def atomic_write(target_path: Path, mode: str = "w", encoding: str = "utf-8") -> Iterator[TextIO]:
    """
    Context manager for atomic file writes.
    Writes to a temporary file and moves it to the target on success.
    """
    target_path.parent.mkdir(parents=True, exist_ok=True)

    # Create temporary file in the same directory for atomic rename
    temp_fd, temp_path = tempfile.mkstemp(
        dir=target_path.parent, prefix=f".{target_path.name}.", suffix=".tmp"
    )

    try:
        with os.fdopen(temp_fd, mode, encoding=encoding) as f:
            yield cast(TextIO, f)

        # Atomic rename on success
        Path(temp_path).replace(target_path)

    except BaseException:
        # Clean up temporary file on error, and when the user stops the program
        with suppress(OSError):
            Path(temp_path).unlink()
        raise


class PatternMatcher:
    """Ignore patterns, applied as git does to a folder and everything below it."""

    # Comes after every pattern and every path. So a pattern only matches a whole path and not a
    # folder above it, and pathspec does not drop white space at the end. No file name contains it.
    END = "\0"

    def __init__(self, lines: Iterable[str], folder: Path) -> None:
        self.folder = folder
        self.invalid: list[str] = []
        self._patterns: list[tuple[pathspec.Pattern, bool]] = []

        for line in lines:
            # A backslash belongs to the character after it. Spaces at the end need one to count.
            parts = re.findall(r"\\?.", line)
            while parts[-1:] == [" "]:
                parts.pop()
            # A slash at the end limits the pattern to folders
            folders_only = parts[-1:] == ["/"]
            if folders_only:
                parts.pop()
            # Old versions of pathspec drop white space at the start as well
            if parts and parts[0].isspace():
                parts[0] = "\\" + parts[0]
            pattern = "".join(parts)
            # Everything below a folder. With END after it, "/**" would stop at the first level.
            if pattern.endswith("/**"):
                pattern += "/*"
            # A backslash with nothing after it is an error, and must not take END instead
            if parts[-1:] != ["\\"]:
                pattern += self.END
            try:
                compiled = pathspec.GitIgnoreSpec.from_lines([pattern]).patterns
            except (ValueError, re.error):
                self.invalid.append(line)
                continue
            self._patterns.extend((each, folders_only) for each in compiled)

    @classmethod
    def from_file(cls, path: Path, folder: Path) -> "PatternMatcher":
        """Read a .gitignore file. A line that is no valid pattern has no effect, as in git."""
        text = ""
        try:
            if path.is_file():  # Reading a pipe waits forever
                # Skips a byte order mark, and reads names that are not UTF-8 like os.walk does
                text = path.read_bytes().decode("utf-8-sig", errors="surrogateescape")
        except OSError as e:
            logger.warning(f"Error reading {path}: {e}")

        # Only one carriage return belongs to the line end: "Icon\r\r\n" means the file "Icon\r"
        matcher = cls([line.removesuffix("\r") for line in text.split("\n")], folder)
        for line in matcher.invalid:
            logger.warning(f"Invalid pattern in {path}: {line!r}")
        return matcher

    def ignores(self, path: Path, is_folder: bool) -> bool | None:
        """What the last pattern that matches the path says, or None if there is none."""
        name = path.relative_to(self.folder).as_posix() + self.END
        for pattern, folders_only in reversed(self._patterns):
            if (is_folder or not folders_only) and pattern.match_file(name):
                return pattern.include
        return None


class FileProcessor:
    """Handles file reading and content processing."""

    def __init__(
        self,
        check_binary_content: bool = True,
        max_file_size: int = 100_000_000,  # 100MB
        mmap_threshold: int = 1_000_000,  # 1MB
    ):
        self.check_binary_content = check_binary_content
        self.max_file_size = max_file_size
        self.mmap_threshold = mmap_threshold

    def is_binary(self, path: Path) -> bool:
        """Check if a file is binary."""
        # Fast extension check
        if path.suffix.lower() in BINARY_EXTENSIONS:
            return True

        # Content check if enabled
        if self.check_binary_content:
            try:
                with path.open("rb") as f:
                    chunk = f.read(8192)
                    # Check for null bytes
                    if b"\0" in chunk:
                        return True
                    # Try UTF-8 decode. The chunk may end in the middle of a character.
                    decoder = codecs.getincrementaldecoder("utf-8")()
                    try:
                        decoder.decode(chunk, final=len(chunk) < 8192)
                    except UnicodeDecodeError:
                        return True
            except Exception:
                return True

        return False

    def read_file(self, path: Path) -> tuple[str, int]:
        """Read file content and return (content, line_count)."""
        file_size = path.stat().st_size

        if file_size > self.max_file_size:
            raise ProjectSnapshotError(f"File too large ({file_size} bytes)")

        if self.is_binary(path):
            raise ProjectSnapshotError("Binary file detected")

        # Use mmap for large files
        if file_size > self.mmap_threshold:
            try:
                with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                    content = m.read().decode("utf-8", errors="replace")
            except Exception as e:
                logger.debug(f"mmap failed for {path}: {e}, using regular read")
                content = path.read_text(encoding="utf-8", errors="replace")
        else:
            content = path.read_text(encoding="utf-8", errors="replace")

        # Count lines efficiently
        line_count = content.count("\n")
        if content and not content.endswith("\n"):
            line_count += 1

        return content, line_count

    def format_file_content(self, path: Path, content: str) -> str:
        """Format file content for output."""
        language = LANGUAGE_MAP.get(path.suffix.lower()) or LANGUAGE_MAP.get(path.name.lower(), "")

        # Ensure proper line ending
        if not content.endswith("\n"):
            content += "\n"

        # The fence has to be longer than any run of backticks in the file, which could close it
        longest = max((len(run) for run in re.findall("`+", content)), default=0)
        fence = "`" * max(3, longest + 1)
        return f"{fence}{language}\n{content}{fence}\n\n"


class StreamingCapture:
    """
    Main capture engine with streaming output and efficient resource usage.
    """

    def __init__(
        self,
        root_directory: Path,
        output_path: Path,
        project_name: str,
        include_in_prompt: bool = False,
        check_binary_content: bool = True,
        max_workers: int = 10,
        progress_callback: Callable[[int, int], None] | None = None,
    ):
        self.root_directory = root_directory.resolve()
        self.output_path = output_path
        self.project_name = project_name
        self.include_in_prompt = include_in_prompt
        self.max_workers = max_workers
        self.progress_callback = progress_callback

        self.stats = CaptureStatistics()
        self.file_processor = FileProcessor(check_binary_content=check_binary_content)

    def _should_ignore(self, path: Path, is_folder: bool, matchers: list[PatternMatcher]) -> bool:
        """Check if a path should be ignored. The last matcher that knows the path decides."""
        if path.name in VERSION_CONTROL_NAMES:
            return True
        verdicts = (matcher.ignores(path, is_folder) for matcher in reversed(matchers))
        return next((verdict for verdict in verdicts if verdict is not None), False)

    def _walk_sorted(
        self, local: list[PatternMatcher], entered: PatternMatcher, use_project_gitignore: bool
    ) -> Iterator[Path]:
        """Walk directory tree yielding files in sorted order."""
        # Collect all files first for consistent ordering
        all_files = []
        # The .gitignore files that hold in a folder: its own comes after those of the folders above
        matchers_for = {self.root_directory: local}

        def unreadable(error: OSError) -> None:
            self.stats.errors.append(f"{error.filename}: {error}")
            logger.warning(f"Error reading folder {error.filename}: {error}")

        for dirpath, dirnames, filenames in os.walk(self.root_directory, onerror=unreadable):
            current_dir = Path(dirpath)
            matchers = matchers_for.pop(current_dir)
            if use_project_gitignore and ".gitignore" in filenames:
                ignore_file = current_dir / ".gitignore"
                # Git does not follow links to ignore files. This tool always did at the top.
                if current_dir == self.root_directory or not ignore_file.is_symlink():
                    matchers = [*matchers, PatternMatcher.from_file(ignore_file, current_dir)]

            # Filter directories
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not self._should_ignore(current_dir / d, True, [*matchers, entered])
            )
            matchers_for.update((current_dir / d, matchers) for d in dirnames)

            # Collect non-ignored files
            for filename in filenames:
                file_path = current_dir / filename
                if not self._should_ignore(file_path, False, [*matchers, entered]):
                    all_files.append(file_path)

        # Sort by relative path for consistent output
        all_files.sort(key=lambda p: str(p.relative_to(self.root_directory)))
        return iter(all_files)

    def _write_directory_tree(self, output: TextIO, files: list[Path]) -> None:
        output.write("## Directory Tree\n\n```\n")
        output.write(f"{self.root_directory.name}/\n")

        seen_dirs = {Path()}

        for file_path in files:
            rel_path = file_path.relative_to(self.root_directory)

            # parents starts with the innermost folder. The outermost has to be written first.
            for parent in reversed(rel_path.parents):
                if parent not in seen_dirs:
                    seen_dirs.add(parent)
                    output.write(f"{'    ' * len(parent.parts)}{parent.name}/\n")

            output.write(f"{'    ' * len(rel_path.parts)}{file_path.name}\n")

        output.write("```\n\n")

    def _process_file(self, file_path: Path) -> FileResult:
        """Process a single file."""
        result = FileResult(path=file_path)
        rel_path = file_path.relative_to(self.root_directory)

        try:
            # Get file size
            info = file_path.stat()
            result.size = info.st_size
            if not stat.S_ISREG(info.st_mode):
                raise ProjectSnapshotError("Not a regular file")  # Reading a pipe waits forever

            # Read content
            content, line_count = self.file_processor.read_file(file_path)
            result.lines = line_count
            result.own = is_own_file(rel_path, content)

            # Format output
            output_parts = [
                f"### {rel_path}\n\n",
                self.file_processor.format_file_content(file_path, content),
            ]

            result.content = "".join(output_parts)
        except ProjectSnapshotError as e:
            if "Binary file" in str(e):
                result.skipped = True
                result.processed = False
                result.content = (
                    f"### {rel_path}\n\n```\nBinary file, content not displayed.\n```\n\n"
                )
                logger.info(f"Skipped binary file: {rel_path}")
            else:
                result.processed = False
                result.error = str(e)
                result.content = f"### {rel_path}\n\n```\nError: {e}\n```\n\n"
                logger.warning(f"Error processing {rel_path}: {e}")

        except Exception as e:
            result.processed = False
            result.error = str(e)
            result.content = f"### {rel_path}\n\n```\nUnexpected error: {e}\n```\n\n"
            logger.error(f"Unexpected error processing {rel_path}: {e}")

        return result

    def _record(self, result: FileResult) -> None:
        if result.processed:
            self.stats.processed_files += 1
            self.stats.total_lines += result.lines
            self.stats.total_size += result.size
            ext = result.path.suffix.lower()
            self.stats.file_types[ext] = self.stats.file_types.get(ext, 0) + 1
        elif result.skipped:
            self.stats.skipped_files += 1

        if result.error:
            self.stats.errors.append(f"{result.path}: {result.error}")

    def _process_files(self, files: list[Path]) -> list[FileResult]:
        total = len(files)
        results: list[FileResult] = []

        def take(result: FileResult) -> None:
            results.append(result)
            if self.progress_callback:
                self.progress_callback(len(results), total)

        if total == 0 or self.max_workers <= 1:
            for path in files:
                take(self._process_file(path))
            return results

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            for result in executor.map(self._process_file, files):
                take(result)
        return results

    def capture(
        self,
        additional_patterns: list[str] | None = None,
        use_local_gitignore: bool = True,
        use_project_gitignore: bool = True,
    ) -> ProjectContentsResult:
        """
        Capture project with streaming output.
        """
        if not self.root_directory.is_dir():
            raise ProjectSnapshotError(f"Not a folder: {self.root_directory}")

        logger.info(f"Starting capture of: {self.root_directory}")

        entered = PatternMatcher(additional_patterns or [], self.root_directory)
        if entered.invalid:
            raise ProjectSnapshotError(f"Invalid ignore pattern: {', '.join(entered.invalid)}")

        local = []
        if use_local_gitignore:
            local.append(PatternMatcher.from_file(Path.cwd() / ".gitignore", self.root_directory))

        output_resolved = self.output_path.resolve()

        def _is_output_file(path: Path) -> bool:
            try:
                return path.resolve() == output_resolved
            except (OSError, RuntimeError):
                return False

        found = self._walk_sorted(local, entered, use_project_gitignore)
        files = [path for path in found if not _is_output_file(path)]
        results = [result for result in self._process_files(files) if not result.own]

        with atomic_write(self.output_path) as output:
            output.write(f"# Project Snapshot: {self.project_name}\n\n")

            if self.include_in_prompt:
                output.write("<project_contents>\n")

            self._write_directory_tree(output, [result.path for result in results])
            output.write("## File Contents\n\n")
            for result in results:
                output.write(result.content)
                self._record(result)

            if self.include_in_prompt:
                output.write("</project_contents>\n")

        logger.info(
            f"Capture completed in {self.stats.elapsed_time:.2f}s. "
            f"Processed: {self.stats.processed_files}, "
            f"Skipped: {self.stats.skipped_files}, "
            f"Errors: {len(self.stats.errors)}"
        )

        return {
            "processed": self.stats.processed_files,
            "skipped": self.stats.skipped_files,
            "errors": self.stats.errors,
            "total_lines": self.stats.total_lines,
            "total_size": self.stats.total_size,
            "file_types": self.stats.file_types,
            "elapsed_time": self.stats.elapsed_time,
            "output_path": str(self.output_path),
        }


# Drop-in replacement for the original function
def save_project_contents(
    root_directory: str | Path,
    output_filename: str | Path,
    project_name: str,
    include_in_prompt: bool = False,
    additional_patterns: list[str] | None = None,
    use_local_gitignore: bool = True,
    use_project_gitignore: bool = True,
    use_parallel_processing: bool = True,
    max_workers: int | None = None,
    check_binary_content: bool = True,
    progress_callback: Callable[[int, int], None] | None = None,
) -> ProjectContentsResult:
    """
    Save the contents of a project in one markdown file.

    Args:
        root_directory: The folder of the project
        output_filename: The file to write. Its folder is created if it does not exist.
        project_name: The name of the project in the file
        include_in_prompt: Wrap the contents in tags for an AI prompt
        additional_patterns: Ignore patterns in addition to the .gitignore files
        use_local_gitignore: Use the .gitignore file of the current folder
        use_project_gitignore: Use the .gitignore files of the project
        use_parallel_processing: Read several files at the same time
        max_workers: How many files to read at the same time
        check_binary_content: Find binary files by their content too, not only by their names
        progress_callback: Called with the number of files that are done and the number of all files

    Returns:
        Numbers about the project, the errors and the path of the file
    """
    capture = StreamingCapture(
        root_directory=Path(root_directory),
        output_path=Path(output_filename),
        project_name=project_name,
        include_in_prompt=include_in_prompt,
        check_binary_content=check_binary_content,
        max_workers=max_workers or (10 if use_parallel_processing else 1),
        progress_callback=progress_callback,
    )

    return capture.capture(
        additional_patterns=additional_patterns,
        use_local_gitignore=use_local_gitignore,
        use_project_gitignore=use_project_gitignore,
    )


# Alias for backward compatibility
capture_project_contents = save_project_contents
