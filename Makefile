# Convenience targets. Everything here is also a plain `pgai-tester` command —
# see the README if you would rather not use make.

.PHONY: help install test lint check doctor scenarios dry-run call report verify catalog clean

SCENARIO ?= weekend_appointment_request
CALL ?=

help:
	@echo "install    install the package and dev dependencies"
	@echo "check      run tests, linter and scenario validation"
	@echo "doctor     verify the environment is ready to place real calls"
	@echo "scenarios  list all scenarios"
	@echo "dry-run    render a scenario without calling   (SCENARIO=<id>)"
	@echo "call       place one real call                 (SCENARIO=<id>)"
	@echo "report     assemble BUG_REPORT.md from evaluated calls"
	@echo "verify     check the submission is complete"
	@echo "catalog    regenerate docs/SCENARIO_CATALOG.md"

install:
	pip install -e ".[dev]"

test:
	pytest -q

lint:
	ruff check .

check: test lint
	pgai-tester validate-scenarios

doctor:
	pgai-tester doctor

scenarios:
	pgai-tester list-scenarios

dry-run:
	pgai-tester dry-run --scenario $(SCENARIO)

call:
	pgai-tester call --scenario $(SCENARIO)

report:
	pgai-tester report

verify:
	pgai-tester verify

catalog:
	python scripts/generate_scenario_catalog.py

clean:
	rm -rf .pytest_cache .ruff_cache build dist src/*.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
