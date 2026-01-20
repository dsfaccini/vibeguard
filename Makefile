.PHONY: install format lint typecheck all

install:
	uv sync --group lint

format:
	uv run ruff format
	uv run ruff check --fix

lint:
	uv run ruff format --check
	uv run ruff check

typecheck:
	uv run pyright

all: format lint typecheck
