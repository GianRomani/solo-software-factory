# Golden-Path Project Starter Templates

Inspectable templates powering [`bin/setup-project.py`](../../bin/setup-project.py).

## Included Defaults
- **Repo contract & architecture:** Concise `AGENTS.md` (<100 lines), committed `docs/ARCHITECTURE.md`, and committed `docs/adr/` (`README.md` + `_template.md`).
- **Local scratch notebook:** Gitignored `.notes/` (`decisions/`, `reviews/`, `knowledge/`, `_nlspec-template.md`) + `.gitignore` guard.
- **Pre-commit:** Hygiene, `gitleaks`, `typos`, `ruff-check`/`ruff-format`/`mypy` (Python), guarded `biome`/`tsc` (TS/Web).
- **CI (40-char SHA-pinned, matched to repo CI):** `actionlint`, pre-commit, concise tests (`pytest -q --tb=short --no-header`, `node --test`), Semgrep SAST (`p/default`, `--metrics=off`), Trivy (`vuln,misconfig,secret`), optional AgentShield (`--with-agentshield`), optional base-branch-pinned holdout E2E (`--with-holdout`), and a private companion holdout recipe (`ci.companion-holdout-job.yml`).
- **Supply chain:** Dependabot with 7-day cooldown (`uv`, `npm`, `github-actions`), `[tool.uv] exclude-newer = "7 days"` slopsquatting guard, and emoji-free PR template.

## Usage

```bash
# Scaffold a brand-new project under $PROJECTS_ROOT/<name> (default ~/projects/<name>)
setup-project.py --new my-app --stack python --with-agentshield --with-holdout

# Retrofit an existing repo safely (preserves existing CI, AGENTS.md/CLAUDE.md, docs/adr, and .notes/)
# Add --no-docs for content/vault repos where a top-level docs/ folder would be published.
setup-project.py --retrofit /path/to/my-repo --stack python --dry-run
setup-project.py --retrofit /path/to/my-repo --stack python
```
