.DEFAULT_GOAL := help

.PHONY: help test test-cov lint typecheck

help: ## Show this help message
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*?##/ { printf "  %-20s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

test: ## Run tests
	uv run pytest

test-all: ## Run tests for all backends
	uv run pytest --db=all

test-cov: ## Run tests with coverage report
	uv run pytest --cov=sqln --cov-report=term-missing

lint: ## Lint code (ruff check + format check)
	uv run ruff check src/sqln tests
	uv run ruff format --check src/sqln tests

types: ## Type checking
	uv run mypy src/sqln tests
