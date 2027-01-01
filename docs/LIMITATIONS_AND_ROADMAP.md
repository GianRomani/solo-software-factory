# Limitations & Future Ideas

This kit is intentionally thin (`Build to Delete`) and designed for **solo developers** without paid SaaS dependencies (tested on GitHub Free). Below are the known limitations today and concrete, low-complexity ideas for future iterations.

## 1. Deterministic PR Risk Classifier (`bin/critic-review.py`)
Currently, `classify_pr_risk()` inspects **file paths**, **file count**, and **changed line count** only.

- **Limitation — Path-only, not diff-content-aware:** Adding a dangerous sink (`subprocess.run(..., shell=True)`, `eval(`, `DROP TABLE`, `pickle.loads`) inside an ordinary helper file like `src/utils.py` (<150 lines) classifies as `MEDIUM` instead of `HIGH`.
  - *Future idea:* Scan added `+` diff lines against a small sink regex table to auto-promote to `HIGH`.
- **Limitation — Global path rules only:** Every project has repo-specific "crown-jewel" modules (e.g., `scoring.py`, `billing.py`) that generic regexes do not recognize.
  - *Future idea:* Support an optional repo-local `.agents/risk-rules.json` file that extends the built-in high-risk globs.
- **Limitation — Local-only visibility:** The risk tier currently prints locally when running `critic-review.py --classify-only` or `make critic`.
  - *Future idea:* Add a zero-cost GitHub Actions step that writes a compact `LOW` / `MEDIUM` / `HIGH` risk card into `$GITHUB_STEP_SUMMARY` on every PR.

## 2. Same-Repo Holdouts & Private-Repo Rulesets
- **Limitation — Same-repo workflow tampering:** On GitHub Free **private** repos, server-side Branch Protection / Repository Rulesets and `CODEOWNERS` enforcement are unavailable (they require GitHub Pro for private repos, though they are **free** on public repos). In a same-repo setup, a PR can still modify `.github/workflows/ci.yml` itself, and an agent can read `tests/holdout/` to hardcode against fixtures.
  - *Mitigation included today:* `worktree-loop.py` halts unattended runs touching `.github/workflows/` or `tests/holdout/`, `critic-review.py` flags them as `HIGH` risk, and `holdout-e2e` runs pytest isolated (`--noconftest`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, immutable `tests/holdout/pytest.ini`).
  - *Free upgrade for high-stakes private apps (auth/payments):* Use [`templates/project-starter/ci.companion-holdout-job.yml`](../templates/project-starter/ci.companion-holdout-job.yml) to store holdout tests in a separate private companion repo checked out read-only via a Deploy Key ($0 on GitHub Free).

## 3. Agent Sandboxing & External PR Reviewers
- **OS-level sandboxing for non-`agy` CLIs:** `git worktree` isolates the working directory, but shares `.git` metadata. For untrusted unattended loops with `claude`, `codex`, or `gemini`, pair `worktree-loop.py` with OS/container confinement (e.g., `@anthropic-ai/sandbox-runtime` or Docker Sandboxes).
- **GitHub-native PR review comments:** Today, critic reviews run pre-PR locally. A future optional add-on is enabling **Gemini Code Assist for GitHub** (free for individual accounts) or a path-filtered GitHub Action running `critic-review.py` only on `HIGH`-risk PRs.

## 4. Optional Issue-Tracker Integrations & Solo vs. Team Scale
- **Issue trackers (Future improvement):** Core templates stay tracker-agnostic (GitHub Issues works out of the box). Optional opt-in integrations for **Linear**, **Jira**, or **GitHub Projects** (e.g., Dependabot-to-issue sync and PR auto-linking) are planned as clean add-on modules rather than hardcoded defaults.
- **Solo vs. Team Scale ("Not-Solo" Heavy Machinery):** This repository intentionally omits heavyweight multi-team machinery so the solo default remains fast and easy to delete (`Build to Delete`). When evolving into a multi-developer / team-scale software factory (or spinning up a dedicated team repo), consider adding:
  - **Multi-stage spec state machines** (SpecKit / Kiro / BMAD-style versioned `specs/<feature>/` pipelines: `requirements.md` → `design.md` → `tasks.md` → `verification.md` gated by CI and `spec-approved` PR labels).
  - **Formal / machine-checkable contracts** (OpenAPI / JSON Schema / Protobuf drift & breaking-change checks like `oasdiff`/`buf`, Gherkin/YAML acceptance scenarios in a read-only companion holdout repo, and property-based or TLA+ state-machine checks for critical workflows).
  - **Harness-level hard enforcement (`PreToolUse` policy hooks)** that intercept `edit_file` / `write_file` across a standardized team harness to block edits without a linked, lint-clean spec (with an explicit `#spike` branch prefix that blocks PR merge).
  - **Server-side governance & observability** (merge queues, org-wide `CODEOWNERS` matrices, GitHub Repository Rulesets, automated CI "Blind Implementer" review comments on `specs/` PRs, Digital Twin Universes, and centralized OTel/Langfuse telemetry for spec-block rates and spend budgets).
