.PHONY: check test

check:
	bash -n install.sh bin/sync-skills.sh bin/agentshield-check.sh
	@if command -v ruff >/dev/null 2>&1; then \
		ruff check . && ruff format --check .; \
	else \
		uvx ruff@0.17.0 check . && uvx ruff@0.17.0 format --check .; \
	fi

test:
	python3 -m unittest discover -s tests -v
