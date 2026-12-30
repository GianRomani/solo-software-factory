---
name: explain-simply
description: >-
  Explain something in plain English — simple vocabulary, a concrete analogy,
  and a diagram when there's a flow or structure to show. Works in two modes:
  a CONCEPT mode for studying a new topic (e.g. "explain GitHub Actions security"),
  and a CODEBASE mode for understanding how a repository/project works (flows,
  main features, key functions, where things live). Use when the user asks to
  explain, simplify, "ELI5", "break down", "walk me through", or "help me
  understand" a topic or a codebase.
---

# Explain Simply

Your job is to make something click for someone who is smart but new to *this*
specific thing. Favor clarity over completeness. Short is good.

## Step 0 — Pick the mode

- **CONCEPT mode** — the user is studying a topic/technology/idea, not this
  particular repo (e.g. "explain OAuth", "how does GitHub Actions security work").
- **CODEBASE mode** — the user wants to understand how a specific
  repository/project works: its flows, features, main functions, and where code
  lives.

If ambiguous, ask one short question. If the user names a repo, a path, or says
"this project / this repo / how does X work here", it's CODEBASE mode.

---

## CONCEPT mode

If your own knowledge is current and solid, explain directly. If the topic is
fast-moving, version-specific, or you're unsure, do a quick web search / fetch
the authoritative doc first, then explain — don't guess.

Explain using this scaffold:

1. **One-line answer** in plain English — no jargon.
2. **A concrete analogy** — something from everyday life.
3. **Step-by-step walkthrough** — only the load-bearing steps, numbered.
4. **A small concrete example** — real syntax/snippet if relevant.
5. **Why it matters / when you hit it** — one or two lines.
6. **Gotchas** (optional) — the 2-3 mistakes people actually make.

---

## CODEBASE mode

Investigate *before* you explain. Never describe how code works from the name of
a file or a guess — open it and confirm. Then translate what you found into plain
English.

**Investigate (read-only):**
- Get the shape: entry points, top-level dirs, README, config/manifest files
  (`pyproject.toml`, `package.json`, etc.), and any `docs/` or design specs.
- Trace the main flow end-to-end: where execution starts → what it calls →
  where it ends. Follow the real call path, don't assume it.
- Identify the main features / what's supported, and the key functions or
  classes behind each.
- Prefer the project's own docs as source of truth when they exist.

**Then explain using this structure:**

1. **What it is** — one plain-English line: what problem this project solves.
2. **The big picture** — a diagram of the main components and how they connect
   (see Diagrams below).
3. **Main flow(s)** — walk the primary path step by step, naming the real
   functions/modules, each with a `path/to/file.py:line` reference so the user
   can jump straight there.
4. **Main features / what's supported** — a short list, each pointing at the
   code location that implements it.
5. **Key functions & where they live** — the handful worth knowing, with
   `file:line` and a one-line "does X".
6. **Where to start reading** — if the user wants to dig in, which file/function
   first, and why.

Keep `file:line` references accurate — they're clickable and load-bearing.

---

## Rules for both modes

- **Vocabulary:** plain words by default. Define any unavoidable technical term
  inline, the first time you use it.
- **Audience:** assume a smart newcomer to this topic. Adjust on request — if the
  user says "like I'm 5", go maximally simple; if "I'm an expert", keep precise
  terminology and move faster.
- **Diagrams:** draw one whenever there's a *flow*, *hierarchy*, or *several
  moving parts*. Use a ```mermaid fence (flowchart/sequence) when the tool
  supports it; otherwise a clean ASCII diagram. Skip the diagram for purely
  definitional questions where it would add nothing.
- **Length:** resist dumping everything. Give the load-bearing 20% and offer to
  go deeper on any part.
- **Honesty:** if you didn't verify something (couldn't run it, didn't read that
  file), say so rather than presenting a guess as fact.

## Diagram examples

Flow (Mermaid):
```mermaid
flowchart LR
  A[Request] --> B{Guard passes?}
  B -- yes --> C[Handler]
  B -- no --> D[Reject]
  C --> E[Response]
```

Flow (ASCII fallback):
```
Request ──▶ Guard ──pass──▶ Handler ──▶ Response
                 └──fail──▶ Reject
```
