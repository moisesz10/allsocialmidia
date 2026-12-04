.PHONY: format format-check lint test test-node check

format:
	.venv/bin/ruff format .
	.venv/bin/ruff check --fix .

format-check:
	.venv/bin/ruff format --check .

lint:
	.venv/bin/ruff check .

test:
	.venv/bin/python -m pytest -v

test-node:
	node --test tests/node/*.test.js

check: lint format-check test test-node
