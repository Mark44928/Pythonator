PYTHON ?= python
PREFIX ?= $(shell if [ -n "$$TERMUX_VERSION" ]; then echo "$$PREFIX"; elif [ -n "$$HOME" ]; then echo "$$HOME/.local"; fi)

.PHONY: help check test eval tui-smoke install uninstall

help:
	@echo "make check     run all tests"
	@echo "make test      run the unittest suite"
	@echo "make eval      run a headless smoke test"
	@echo "make tui-smoke run the Textual TUI smoke test (skips without textual)"
	@echo "make install   pip install into $(PREFIX)"
	@echo "make uninstall pip uninstall"

check: test eval tui-smoke

test:
	$(PYTHON) -m unittest discover -s tests -q

eval:
	XDG_CONFIG_HOME=$(TMPDIR)/pythonator-check-config $(PYTHON) -m pythonator --eval "2+3*4"

tui-smoke:
	$(PYTHON) tests/tui_smoke.py

install:
	$(PYTHON) -m pip install .

uninstall:
	$(PYTHON) -m pip uninstall -y pythonator
