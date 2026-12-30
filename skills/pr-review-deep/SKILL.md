---
name: pr-review-deep
description: Deep PR review that validates claims by running code rather than reading it — runs the project's own gates, writes throwaway probe scripts to test each claim empirically, then adversarially challenges its own findings for false positives and inflated severity before reporting. Drives a Hunk session for inline evidence and closes with a short plain-language summary. Use for "review PR #N", "deep look into this PR", "validate these changes / test that nothing broke", or any review where the PR asserts behaviour worth proving. For a quick skim of a small diff, use /review instead.
---

# Deep PR Review

Six phases, run in order. **Phase 4 is what makes this different from a reading-based review, and
phase 5 is what keeps it honest.** Neither is optional.

The user triggers this with a single request. Do not ask permission between phases — work through
all six, then report. Ask only if something genuinely blocks you (missing credentials, a destructive
step, an ambiguous scope).

---

## Phase 1 — Context

```bash
gh pr view <N> --json number,title,author,body,baseRefName,headRefName,additions,deletions,changedFiles,commits,labels,url
gh pr view <N> --json reviews,comments        # prior reviews
gh issue view <linked-issue>                  # the problem it claims to solve
git fetch origin main <pr-branch>
git diff origin/main...origin/<pr-branch>
```

- **Read the linked issue.** It states the acceptance criteria the PR must meet. A PR can be
  internally consistent and still not solve the issue.
- **Read prior review comments, including bot ones and any marked "suppressed" or "outdated".**
  A suppressed bot comment is often a real finding nobody triaged.
- **Read the surrounding source, not just the diff.** Most severity misjudgements come from
  reviewing a hunk without its neighbours (see "precedent" in phase 5).

## Phase 2 — Extract the claims

Write down, explicitly, every factual assertion the PR makes — from the body, the commit messages,
the docstrings, and the checklist. Phrase each as something that is either true or false.

> "redaction reaches every sink" · "applies to both json and text" · "tests pass, ruff + mypy clean"
> · "default changes nothing" · "no duplicated matching logic" · "new public API has tests"

This list drives phases 3 and 4. A claim you never wrote down is a claim you will not test.

## Phase 3 — Run the project's own gates

Find them in `CLAUDE.md` / `AGENTS.md` / `CONTRIBUTING.md` — do not guess the commands.
Typically lint, type-check, and the full suite.

**Discipline: never report a failure without first proving it belongs to the PR.**
Check out the base branch (or a clean worktree) and re-run. Stale editable installs, pruned optional
extras, and missing local credentials all masquerade as PR breakage.

**Also reconcile test *counts*, not just pass/fail.** If the collected total moves between runs,
find out why before continuing. A drop of a few tests usually means an optional dependency changed
state — and "N passed" reads as green while silently covering less.

## Phase 4 — Probe: test each claim by running it

Write a throwaway script (`/tmp/<pr>/probe.py` or equivalent). One function per claim, each printing
PASS/FAIL plus the evidence. Include probes you *expect* to fail — those are how you find the gaps.

Cover, at minimum:

- **Each claim from phase 2**, directly.
- **The stated failure mode** — trigger it deliberately and watch what happens.
- **Hostile inputs** — empty, huge, malformed, unicode, concurrent, re-entrant.
- **The negative case** — does the feature actually stay off when it is supposed to be off?
- **End-to-end wiring** — if a parameter is threaded through layers, drive it from the outermost
  public entry point, not the inner function.

Two traps that make a probe lie to you:

1. **False pass — the code under test never ran.** A probe asserting "the secret is absent" passes
   trivially if nothing was ever logged. **Always include a baseline control**: run once with the
   feature off and assert the bad thing *is* present, then on and assert it is gone. If the control
   does not fail, the probe proves nothing.
2. **Masking — a different layer hid the effect.** An adjacent defence can absorb your test input and
   make a real gap invisible. Choose probe inputs that only the component under test can handle, and
   when a probe passes unexpectedly, ask which other layer might have caught it.

## Phase 5 — Challenge your own findings

Run this pass over **every** finding before writing anything up. Its job is to delete findings and
lower severities. Expect it to change roughly a third of them.

For each finding, ask:

| Question | What it kills |
|---|---|
| **Reachable?** Can the shipped/default configuration even hit this path? Fuzz the real component to find out. | Findings that need a hypothetical custom implementation |
| **Marginal harm?** What is the delta over what already happens without this change? | Findings that restate an existing, intended trade-off |
| **Precedent?** Does the same pattern already exist unflagged elsewhere in this file or module? | Blocking a PR for following its own codebase's convention — that's a separate cleanup, not this PR's fault |
| **Documented?** Is it a disclosed limitation rather than a defect? | Findings that are really doc-precision points |
| **Enough evidence?** Is the claim resting on a handful of hand-picked examples? Property-test it over generated inputs. | Confident claims with thin support |
| **Likelihood vs severity?** Does it need the user to deviate from documented guidance? | Inflated severity on self-inflicted scenarios |

Then re-rank. **The finding that needs no special configuration and no unusual usage outranks the
scary-sounding one that needs three preconditions**, regardless of which felt more alarming first.

Be equally sceptical of your green ticks — a "verified correct" resting on five samples is weaker
than it reads.

## Phase 6 — Report

This phase produces **three artifacts, in order**. The user posts artifact 2 to GitHub themselves,
then comes back later and asks for artifact 3 as a separate request.

**1. Hunk inline comments (for the user's read-along).** Drive a Hunk session via the `hunk-review`
skill. Full reasoning here: evidence, probe results, and any finding retracted in phase 5 with the
reason. Mark every inline finding 🔴/🟡/🟢/⚪. Order them as a story, not by file.

**2. The findings block (a shipping artifact — the user pastes this into the GitHub PR review as
inline comments).** One self-contained entry per finding: **file · line · one plain paragraph ·
optional fix.** Must survive being read by the PR author with no other context — so it obeys the
paste-ready rule below absolutely. Order by what actually matters, not by file. Put items needing no
action below a divider so nothing looks overlooked without inflating the list.

**3. The PR description (only when asked, as a follow-up).** By this point the inline comments are
already on the PR, so keep it **very short — ~180 words** — and refer to them in **one sentence
total** for everything already covered. Do not re-explain those items and do not hedge about whether
they exist. Structure: verdict + what you verified by executing → the two or three things genuinely
needing a decision → one line pointing at the inline comments → one line on what you did not test.

**The chat summary** (when the review lands, before the user asks for a PR description) — short,
plain, and structured as:

1. **Verdict** — one line: merge or not, plus test/lint state.
2. **What it does** — one sentence.
3. **The real gaps** — numbered, one or two plain sentences each.
4. **What's simply missing** — e.g. an untested public API.
5. **Small stuff, your call** — bullets.
6. **What's good** — short and genuine.

Target ~250 words. Use 🔴/🟡 only, on things needing a decision; group 🟢/⚪ items in prose.
**No cross-references** — no finding numbers, no probe IDs. Name things in words. The evidence lives
in the inline comments; don't duplicate it here.

**Every finding must be GitHub-paste-ready.** Findings end up in a PR comment the author reads, so
they must stand alone: **never cite the throwaway probe scripts, local paths, `.notes/` files, or
anything else that exists only in your session.** Where a probe proved something, inline a short
self-contained repro snippet instead — run it verbatim first to confirm it works. Give each finding
a file, a line, one plain paragraph, and an optional fix.

State plainly if you retracted findings and why. Do not report the polished version as if you got
there first pass.

---

## Anti-patterns

- Reading the diff and reasoning about it instead of executing it.
- Reporting a local environment failure as a PR defect.
- Waving off a discrepancy ("probably nothing") instead of chasing it.
- Marking something 🔴 because the subject matter sounds serious rather than because the evidence
  supports it.
- A summary so dense the user cannot tell what to do next.
