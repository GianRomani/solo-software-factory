# Golden-Path Project Starter Templates

Inspectable templates powering `bin/setup-project.sh`.

## Included Defaults
- **Repo contract:** Concise `AGENTS.md` (<60 lines, reactive-growth rule) + `.agents/skills.json` (repo-local skill overrides only; global skills stay symlinked by `install.sh`).
- **Upstream spec:** `nlspec-10line.md.tmpl` (10-line NLSpec template for changes touching >3 files).
- **Local notebook:** `.notes/` (`decisions/`, `reviews/`, `knowledge/`) + `.gitignore` guard.
- **Pre-commit:** Hygiene, `gitleaks`, `typos`, `ruff-check`/`ruff-format`/`mypy` (Python), `biome`/`tsc`/`prettier` (TS/Web).
- **CI (40-char SHA-pinned):** `actionlint`, pre-commit, concise tests (`pytest -q --tb=short --no-header`), Semgrep SAST (`p/default`, `--metrics=off`), Trivy (`vuln,misconfig,secret`), optional AgentShield (`--with-agentshield`), optional `main`-pinned holdout E2E (`--with-holdout`), and a `$0` private companion holdout recipe (`ci.companion-holdout-job.yml`).
- **Supply chain:** Dependabot with 7-day cooldown (`uv`, `npm`, `github-actions`), `[tool.uv] exclude-newer = "7 days"` slopsquatting guard, optional Linear Dependabot sync (`--with-linear`), and emoji-free PR template.

## Usage

```bash
# Scaffold a brand-new project under $PROJECTS_ROOT/<name> (default ~/projects/<name>)
setup-project.sh --new my-app --stack python --with-agentshield --with-holdout

# Retrofit an existing repo safely (preserves existing CI, AGENTS.md, and .notes/)
setup-project.sh --retrofit /path/to/my-repo --stack python --dry-run
setup-project.sh --retrofit /path/to/my-repo --stack python
```
