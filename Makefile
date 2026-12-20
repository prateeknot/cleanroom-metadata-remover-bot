.DEFAULT_GOAL := help
PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

.PHONY: help install install-dev test check run profile cli demo docker-build docker-up docker-down clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Create a virtualenv and install runtime dependencies
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt

install-dev: ## Install runtime + development dependencies
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements-dev.txt

test: ## Run the full test suite
	$(BIN)/python -m pytest

check: ## Validate configuration from .env and exit
	$(BIN)/python -m bot --check

run: ## Start the bot with long polling
	$(BIN)/python -m bot

profile: ## Publish commands, descriptions and menu button via the Bot API
	$(BIN)/python scripts/configure_bot.py

cli: ## Inspect or clean a local image without Telegram
	$(BIN)/python scripts/clean_file.py --help

demo: ## Regenerate the demo report cards and batch archive
	$(BIN)/python scripts/build_demo.py

docker-build: ## Build the container image
	docker build -t cleanroom-metadata-remover-bot:1.2.1 .

docker-up: ## Start the bot with docker compose
	docker compose up -d --build

docker-down: ## Stop the compose stack
	docker compose down

clean: ## Remove caches and build artefacts
	rm -rf .pytest_cache .ruff_cache .mypy_cache build dist *.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
