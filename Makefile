.PHONY: setup run lint format typecheck clean help

PYTHON   := python3
VENV     := .venv
PIP      := $(VENV)/bin/pip
PYTHON_V := $(VENV)/bin/python

# Detect Windows (via COMSPEC) and adjust paths
ifeq ($(OS),Windows_NT)
    PIP      := $(VENV)/Scripts/pip
    PYTHON_V := $(VENV)/Scripts/python
endif

##
## Setup
##

setup: $(VENV)/bin/python  ## Create virtual environment and install dependencies
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "Setup complete. Activate with:  source $(VENV)/bin/activate"

$(VENV)/bin/python:
	$(PYTHON) -m venv $(VENV)

dev-setup: setup  ## Install dependencies + development tools (ruff, pyright)
	$(PIP) install ruff pyright

##
## Run
##

run:  ## Launch the annotator (no arguments — open dataset from inside the app)
	$(PYTHON_V) main.py

run-demo:  ## Launch with the example dataset and schema
	$(PYTHON_V) main.py dataset --schemas schemas/bottles.json

##
## Code quality
##

lint:  ## Run ruff linter
	$(VENV)/bin/ruff check annotator/ main.py

format:  ## Auto-format code with ruff
	$(VENV)/bin/ruff format annotator/ main.py

typecheck:  ## Run pyright static type checker
	$(VENV)/bin/pyright annotator/

check: lint typecheck  ## Run all checks

##
## Docker
##

docker-build:  ## Build the Docker image
	docker build -t annotator .

docker-run:  ## Run the container (requires a running X11 display)
	docker compose up

##
## Utilities
##

clean:  ## Remove cache files and build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache htmlcov .coverage dist build *.egg-info

help:  ## Show this help message
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	    awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'
