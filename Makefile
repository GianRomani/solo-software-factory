.PHONY: check test critic agentshield

check:
	bash -n install.sh bin/sync-skills.sh bin/agentshield-check.sh
	@if command -v shellcheck >/dev/null 2>&1; then \
		shellcheck install.sh bin/sync-skills.sh bin/agentshield-check.sh; \
	fi
	@if command -v uvx >/dev/null 2>&1; then \
		uvx ruff@0.17.0 check . && uvx ruff@0.17.0 format --check .; \
	else \
		ruff check . && ruff format --check .; \
	fi

test:
	python3 -m unittest discover -s tests -v

critic:
	python3 bin/critic-review.py --base main

agentshield:
	bin/agentshield-check.sh .
