# Project Capture Architecture

## Overview

Project Capture is a Python-based tool designed to create AI-optimized snapshots of codebases. It uses a modular architecture with clear separation of concerns.

## Directory Structure

```
project_capture/
├── src/
│   └── project_capture/
│       ├── cli/          # Command-line interface
│       ├── core/         # Core capture logic
│       └── web/          # Web interface (Streamlit)
├── tests/
│   ├── unit/            # Unit tests
│   └── integration/     # Integration tests
└── docs/                # Documentation
```

## Core Components

### 1. Capture Engine (`core/capture.py`)

- **StreamingCapture**: Main class that orchestrates the capture process
- **FileProcessor**: Handles individual file processing
- **PatternMatcher**: Applies the patterns of a `.gitignore` file to its folder the way git does
- Uses threading for parallel processing
- Implements streaming output to handle large projects efficiently

### 2. Configuration Management (`core/config.py`)

- Manages project configurations
- Supports multiple configurations per directory
- Persists settings in `config.json`

### 3. Output

`save_project_contents` in `core/capture.py` writes one markdown snapshot. There is no second formatter package.

## Key Design Decisions

### Memory Efficiency

- **Ordered output**: File sections follow the sorted path list. Workers return their own results. The calling thread writes them.
- **Memory Mapping**: Large files (>1MB) use mmap for efficient reading

### Performance

- **Parallel Processing**: ThreadPoolExecutor for concurrent file processing
- **Ignored Folders**: Never entered, so a large ignored folder costs nothing
- **Sorted Output**: Deterministic file ordering for consistency

### Error Handling

- **Graceful Degradation**: Individual file errors don't stop the capture
- **Detailed Logging**: Comprehensive error tracking
- **Atomic Writes**: Temporary files prevent corruption

## Data Flow

1. **Configuration Loading**: Load project settings from config.json
2. **Pattern Compilation**: Build ignore patterns from gitignore files
3. **File Discovery**: Walk directory tree, filtering ignored paths
4. **Parallel Processing**: Read files on a pool. `executor.map` yields results in path order.
5. **Write**: The calling thread writes those results, then records counts.
6. **Statistics Collection**: Counts are updated on the calling thread after each write.

## Security Considerations

- **Path Sanitization**: All paths validated before processing
- **Binary Detection**: Extension and content-based detection
- **No Size Limit**: A large text file is captured in full, unless an ignore pattern leaves it out
