.PHONY: install test lint compile audit check

install:
	python -m pip install -e ".[dev]"

compile:
	python -m compileall -q src tests

test:
	python -m pytest -q

lint:
	ruff check .

audit:
	pip-audit .

check: compile lint test audit
	chat2ctx scan . --exclude tests --exclude sample --exclude .git --exclude README.md
