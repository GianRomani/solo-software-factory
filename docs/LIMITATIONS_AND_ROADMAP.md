# Limitations & Future Ideas

This kit is intentionally thin (`Build to Delete`) and designed for **solo developers** without paid SaaS dependencies (tested on GitHub Free). Below are the known limitations today and concrete, low-complexity ideas for future iterations.

## 1. Deterministic PR Risk Classifier (`bin/critic-review.py`)
Currently, `classify_pr_risk()` inspects **file paths**, **file count**, and **changed line count** only.

- **Limitation — Path-only, not diff-content-aware:** Adding a dangerous sink (`subprocess.run(..., shell=True)`, `eval(`, `DROP TABLE`, `pickle.loads`) inside an ordinary helper file like `src/utils.py` (<150 lines) classifies as `MEDIUM` instead of `HIGH`.
  - *Future idea:* Scan added `+` diff lines against a small sink regex table to auto-promote to `HIGH`.
- **Limitation — Global path rules by default:** Generic built-in regexes do not know repo-specific "crown-jewel" modules (e.g., `scoring.py`, `billing.py`) or semantic domain rules unless configured.
  - *Mitigation included today:* Repos can opt in to `.agents/risk-rules.json` (extra `HIGH`-risk path regexes) and `.agents/critic-rubric.md` (supplemental semantic checklist), both loaded strictly from the trusted base ref and protected under `.agents/`, and bootstrapped interactively via `skills/design-gates/`.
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
- **Solo vs. Team Scale:** This repository intentionally omits enterprise/multi-team machinery (merge queues, org-wide CODEOWNERS matrices, Digital Twin Universes, centralized OTel/Langfuse spend governance). If team-scale presets are added later, they will stay opt-in so the solo default remains easy to understand and delete.

## 5. Reactive Gate-Creation Loop (Future Idea)
- **Bootstrap vs. Reactive gate evolution:** Today, `skills/design-gates/` bootstraps project-specific gates interactively (deterministic `make check` scripts, `.agents/risk-rules.json`, `.agents/critic-rubric.md`) and `skills/retro/` captures manual post-session takeaways.
  - *Future idea:* Add a bounded **Reactive gate-creation loop** (e.g., a fleet chore or structured `retro` workflow) that ingests recurring PR review comments or critic `BLOCK` receipts, automatically drafts a candidate deterministic regression gate (with pass/fail fixtures) or `.agents/critic-rubric.md` bullet, and opens a human-reviewed Draft PR to harden the repo over time.
