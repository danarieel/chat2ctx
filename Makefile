.PHONY: install test lint compile check

install:
	python -m pip install -e ".[dev]"

compile:
	python -m compileall -q src tests

test:
	python -m pytest -q

lint:
	ruff check .

check: compile lint test
	chat2ctx scan . --exclude tests --exclude sample --exclude .git
