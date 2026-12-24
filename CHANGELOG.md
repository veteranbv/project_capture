# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- A `config.json` that belongs to another program, or has a mistake in it, is no longer replaced
- A configuration that differs only in its ignore, gitignore or performance settings is no longer dropped as a duplicate
- The directory tree lists folders above their contents
- Text files are no longer left out as binary when a character crosses the 8 KB that are checked
- Files keep their exact content, also Markdown files and files with code fences in them
- `.git`, `.hg` and `.svn`, earlier snapshots and the tool's own log and settings are left out
- A missing folder, an unreadable folder and a named pipe are reported, and errors reach the log file
- Ignore patterns select the same files as git, for example with `/*` and `!/src/`
- `.gitignore` files in subfolders of the project count too
- A `.gitignore` line that is not a valid pattern or not UTF-8 no longer stops the snapshot
- The web interface uses the configuration that is selected, without saving it first
- The web interface writes snapshots to `output/` in the working folder and shows where they are
- Editing in the web interface keeps settings it does not show, and no longer removes a second ignore pattern
- A double click on "Confirm Deletion" in the web interface no longer deletes two configurations
- `python -m project_capture.cli`, `--help` and `--version` work, and the options leave no log file behind
- The project folder can be typed as `.`, `..` or `~/work`
- Output patterns can contain `{project_name}`, as `config.json.example` shows, and an invalid pattern is named
- Patterns from an ignore file are imported the way git reads them
- The command line tool shows names and patterns with square brackets, and ends without a traceback on Ctrl-C
- The examples and `run_tests.sh` run again, and `capture_project_contents` accepts paths as text
- `make test-unit` and `make test-integration` find the tests, and `make clean` leaves `venv` and `.git` alone
- The documentation and the package metadata only name commands, files and addresses that exist
- Type checkers find the types of the installed package
- `make build`, `make security` and `make pre-commit` work after the setup

## [0.2.0] - 2025-01-16

### Added

- Modern Python project structure with src-layout
- Comprehensive development tooling (ruff, mypy, pre-commit)
- GitHub Actions CI/CD pipeline
- Streaming output for memory efficiency
- Atomic file writes to prevent corruption
- Enhanced statistics tracking (file types, sizes, line counts)
- Pattern caching for improved performance
- Progress callback support
- Makefile for common development tasks
- CONTRIBUTING.md with contribution guidelines
- pyproject.toml for modern Python packaging

### Changed

- Migrated from requirements.txt to pyproject.toml
- Restructured project to use src-layout
- Consolidated three capture implementations into one
- Improved error handling and recovery
- Enhanced binary file detection
- Updated imports to use new package structure

### Fixed

- Memory efficiency issues with large projects
- Binary file detection accuracy
- Import path issues

### Removed

- Redundant capture module implementations
- Legacy requirements.txt file

## [0.1.0] - 2024-02-24

### Added

- Initial release
- CLI interface with Rich library
- Web interface with Streamlit
- Basic project snapshot functionality
- Gitignore pattern support
- Syntax highlighting for 50+ languages
- Configuration persistence
- Parallel file processing
- Memory mapping for large files
- Custom ignore patterns
- Template system for common project types
