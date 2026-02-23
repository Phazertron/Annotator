# Contributing to Annotator

Thank you for taking the time to contribute. This document explains how to set up a development environment, the conventions used in the codebase, and the process for submitting changes.

---

## Table of Contents

1. [Setting up the development environment](#setting-up-the-development-environment)
2. [Project layout](#project-layout)
3. [Coding conventions](#coding-conventions)
4. [Running the application](#running-the-application)
5. [Submitting changes](#submitting-changes)
6. [Reporting bugs](#reporting-bugs)
7. [Suggesting features](#suggesting-features)

---

## Setting up the development environment

```bash
# Clone the repository
git clone https://github.com/your-username/annotator.git
cd annotator

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Install development extras (linting, formatting)
pip install ruff pyright
```

---

## Project layout

```
annotator/          Python package — all application code lives here
  canvas/           QGraphicsView/Scene and rendering
  commands/         Undo/redo command objects
  io/               File I/O (sidecar JSON, backup, export)
  models/           Pure data models (no Qt dependencies where possible)
  panels/           Dock and tab panel widgets
  tools/            Mouse interaction tools (box, point, select)
icons/              UI icons (toolbar, system)
schemas/            Example annotation schemas (JSON)
main.py             CLI entry point
requirements.txt    Runtime dependencies
```

---

## Coding conventions

- **Python version**: 3.10+
- **Formatting**: Follow [PEP 8](https://peps.python.org/pep-0008/). Run `ruff format .` before committing.
- **Linting**: `ruff check .` — fix all reported issues before submitting.
- **Type hints**: Use `from __future__ import annotations` and annotate all public function signatures. Run `pyright` to verify.
- **Qt imports**: Use `PyQt5` only. Do not mix with PyQt6 or PySide.
- **No global state**: Keep application state on `MainWindow` or in the model layer. Avoid module-level mutable globals.
- **Signals over callbacks**: Panels communicate with `MainWindow` through `pyqtSignal`s — not by holding references to each other.
- **Model/View separation**: `annotator/models/` must not import from `annotator/panels/` or Qt widgets.
- **Sidecar format stability**: Any change to the sidecar JSON schema must be accompanied by a migration step in `annotator/io/migration.py`.
- **Comments**: Write comments only where the logic is non-obvious. Prefer clear variable and function names over explanatory comments.

---

## Running the application

```bash
# Minimal — no schemas pre-loaded, use File > Open Schema inside the app
python main.py /path/to/your/images

# With schemas
python main.py /path/to/your/images --schemas schemas/example.json

# Multiple schemas
python main.py /path/to/your/images --schemas schemas/a.json schemas/b.json
```

---

## Submitting changes

1. **Fork** the repository and create a branch from `main`:
   ```bash
   git checkout -b feature/my-feature
   # or
   git checkout -b fix/issue-123
   ```

2. **Make your changes** following the conventions above.

3. **Test manually**: Launch the app, exercise the changed code paths with a real image folder. There is currently no automated test suite — see the Roadmap in [README.md](README.md) for planned test coverage.

4. **Commit** with a clear message in the imperative mood:
   ```
   Add polygon annotation tool

   Implements freehand polygon drawing in the canvas. Coordinates are stored
   as a flat list in sidecar JSON under the "polygon" key.
   ```

5. **Open a Pull Request** against `main`. Describe:
   - What the change does
   - Why it is needed
   - How you tested it
   - Any open questions or trade-offs

6. A maintainer will review and may request changes before merging.

---

## Reporting bugs

Please open a GitHub Issue and include:

- Operating system and Python version
- Steps to reproduce the problem
- The full traceback if the app crashes (run from a terminal so you can copy it)
- A minimal schema JSON and sample image if relevant

---

## Suggesting features

Open a GitHub Issue with the `enhancement` label. Describe the use case first — what task are you trying to accomplish and why is it currently difficult? Feature requests that solve a specific real-world annotation problem are most likely to be prioritised.
