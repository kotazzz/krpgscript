set shell := ["zsh", "-cu"]

@default:
    just --list

sync:
    uv sync --dev

test:
    uv run pytest

lint:
    uv run ruff check . --fix

fmt:
    uv run ruff format .

typecheck:
    uv run ty check

check: lint typecheck test

build:
    uv build

release-check: check build

publish:
    uv publish
