.PHONY: check test

check:
	bash -n install.sh bin/setup-project.sh bin/sync-skills.sh bin/agentshield-check.sh
	@if command -v ruff >/dev/null 2>&1; then \
		ruff check bin tests && ruff format --check bin tests; \
	else \
		uvx ruff@0.17.0 check bin tests && uvx ruff@0.17.0 format --check bin tests; \
	fi

test:
	python3 -m unittest discover -s tests -v
