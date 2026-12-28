PYTHON ?= python

.PHONY: install test compile check clean

install:
	$(PYTHON) -m pip install -e .

test:
	$(PYTHON) -m unittest discover -s tests -v

compile:
	$(PYTHON) -m compileall -q src tests

check: compile test
	$(PYTHON) -m pip check

clean:
	rm -rf dist build src/*.egg-info .pytest_cache
