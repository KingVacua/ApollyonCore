# Local checks. The shared pre-push hook runs `make test` when it finds no npm
# or pytest setup, so this target is what gates a push.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: test

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v
