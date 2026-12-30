---
name: ai-security-review
description: Security review of an LLM/AI system — traces untrusted input through prompt assembly to the model and out to every sink, then rates findings by the authority of the sink rather than by whether injection "works". Covers prompt injection, prompt/config tampering, tool and agent authority, data leaving in prompts, output handled as trusted, retrieval poisoning, and cost/DoS. Use for "security review of the classifier / agent / RAG pipeline", "can this be prompt-injected", "is it safe to send customer data to the model", or an AI-specific pass before shipping an LLM feature. For conventional AppSec (SQLi, secrets, deps, shell=True) use /security-scan; for a diff-scoped review use /security-review.
---

# AI Security Review

Six phases, run in order. **Phase 1 is what makes this different from a checklist pass, and phase 4
is what stops it producing a wall of theatrical prompt-injection findings.** Neither is optional.

The user triggers this with a single request. Work through all six, then report. Ask only if
something genuinely blocks you (no test credentials, an ambiguous scope, a probe that would hit
production).

**Scope rule.** Only probe systems the user owns or is authorised to test. Use synthetic products,
synthetic customers, and a test API key — never real customer records, and never a live tenant's
data, as probe input. If the only way to test something is against production, stop and say so
instead of doing it.

**Say what leaves the machine, before it leaves.** Most SCA and SAST tools are cloud-backed: `snyk
test` uploads the dependency manifest and `snyk code test` uploads source. Running one publishes the
client's code to a third party. Name that in one sentence and get agreement *before* the first scan,
not in the write-up afterwards. Corporate-provisioned scanners are usually sanctioned, but that is
the user's call to confirm, not yours to assume.

**Do not duplicate `/security-scan`.** That skill owns SQLi, secrets, dependencies, `shell=True`,
`eval`. Run it first (or check whether it was run recently) and treat its output as input here. This
skill owns only what is specific to there being a model in the loop.

---

## Phase 0 — Map the AI surface

Inventory before analysing. Find every one of these and write down the file and line:

| Surface | How to find it |
|---|---|
| **Model call sites** | `grep -rnE "\.messages\.create|\.chat\.completions|\.invoke\(|\.stream\(|generate_content|ChatAnthropic\|ChatOpenAI"` |
| **Prompt assembly** | Template constants, f-strings and `.format()` that build system/user turns; `SystemMessage`/`HumanMessage` construction |
| **Prompt mutation at runtime** | Any endpoint, admin screen, DB row, S3 object or env var that can change a prompt after deploy |
| **Tools / function calling** | Tool schemas, `tools=[...]`, dispatch tables mapping a model-chosen name to a callable |
| **Retrieval** | Vector stores, embedding calls, document loaders, scrapers, anything appending fetched text to a prompt |
| **Sinks** | Where model output goes: DB writes, HTTP calls, file writes, `exec`/`eval`, shell, SQL, rendered HTML, downstream service calls, another model's prompt |
| **Persistence & telemetry** | Prompt/response logging, traces (LangSmith/Langfuse/W&B), session stores, caches, eval datasets |
| **Trust boundaries** | Auth on each route; who can call it; whether tenant/partner scoping is enforced server-side |
| **Parameter provenance** | For **every** endpoint, list each parameter and where its value comes from: derived from the token, or supplied by the caller? See below — this is the highest-yield table in the phase |
| **Existing tooling** | What the org already runs outside the repo: scanner dashboards, CI security gates, internal scanning services. Ask before concluding anything is missing |

Read the surrounding code, not just the matched line. Most bad severity calls come from seeing a
prompt built without seeing who can reach it.

**Do the parameter-provenance sweep even though it feels un-AI.** For each route, for each tenant id,
object id, or user identifier: is it read from the verified token, or accepted from the request? A
one-line difference between two endpoints in the same codebase is common, and it is where the worst
findings live. In one review this single sweep produced three of seven findings, all rated above
every AI-specific one. Authentication libraries cannot help here: they validate tokens and never
inspect query or body parameters, so the check belongs to the endpoint and is easy to omit.

**Name the attacker population before you rate anything.** "An attacker could change this parameter"
is not a finding until you can say *who* holds a credential that reaches the route. Establish:
who can obtain a token, whether end users hold one directly, whether a browser holds one on the
user's behalf (in which case the user holds it too), and whether anything upstream constrains the
request. If you cannot establish it, that becomes the finding's gating question — see contingent
ratings in phase 5. Never describe what "a deliberate caller" could do while leaving unstated
whether such a caller can exist.

## Phase 1 — Build the trust map

For each model call site, write the chain explicitly:

```
untrusted source → does it get sanitised/delimited? → which turn it lands in (system vs user)
  → model → what the output is used for → what authority that sink has
```

Do this on paper (or in `.notes/`) before judging anything. Two rules follow from it, and they
decide almost every severity in the report:

1. **Injection severity is a property of the sink, not of the injection.** Never file "prompt
   injection is possible" without naming the sink and its authority. Roughly, worst first:
   - **Acting sinks** — a tool call, shell, SQL, an outbound request, a spend decision, a
     cross-tenant read, an authorisation or routing key. Security bugs.
   - **Decision-support sinks** — output a human relies on to make a consequential call they are
     accountable for: a legal justification, a medical or financial recommendation, a compliance
     filing. Injection here manufactures plausible-looking grounding for a wrong decision, and the
     reader carries the liability. Treat as an integrity finding, not a cosmetic one — the fact
     that a human is in the loop is only a mitigation if that human can realistically detect it.
   - **Confined sinks** — prose a human reads with no consequential action attached. Quality bug.

   Say which of the three you are looking at. Sliding a decision-support sink into the "confined,
   it's just text" bucket is the most common way an AI review under-rates its own system.
2. **Anything a user can influence is untrusted, however boring it looks.** Product names, SKUs,
   scraped supplier pages, uploaded CSV cells, filenames, PDF text, retrieved documents, a previous
   turn's model output, and prompt overrides all qualify. Fields that "come from our own database"
   are untrusted if a user ever wrote to them.

Mark each chain **confined** (output only ever read by a human, no side effects) or
**load-bearing** (output drives an action). Load-bearing chains get the probe budget in phase 3.

## Phase 2 — Threat checks

Work the list. For each, the question is not "is the pattern present" but "what is the worst thing
reachable through it in the shipped default configuration".

**Untrusted input into prompts**
- Is user text interpolated into a **system** turn? That is materially worse than the user turn —
  it inherits the authority of your instructions.
- Are delimiters used, and can input close them? (Input containing the same fence, XML tag, or
  `---` the template uses.)
- Is there a length cap before interpolation, and does truncation happen before or after the
  guardrail text?
- Multi-turn: can turn N's output become turn N+1's instructions? Chained/two-stage pipelines and
  HyDE-style expansions are where this hides.

**Prompt and config tampering**
- Who can change a prompt at runtime? Check auth on the route, not just its docstring. An override
  endpoint with no authn/authz is a system-prompt rewrite primitive.
- Are overrides scoped per session/tenant *server-side*, or does the client supply the key? A
  client-supplied `session_id`, `user_email`, `user_role`, `partner`, or tenant id is an
  authorisation hole, not a parameter — the model layer just makes it easy to miss.
- Can an override outlive the session, reach another user, or land in a shared store (S3, Redis, DB)
  that other requests read?
- Are model name, temperature, token limits, or safety settings client-controllable?

**Tool and agent authority**
- Enumerate what each tool can do at its blast radius, not its intent. A "read a file" tool is
  arbitrary file read unless the path is validated against an allowlist.
- Is a destructive, spending, or outbound-network tool callable purely on the model's say-so, with
  no human confirmation and no server-side authorisation check?
- Are tool arguments validated as untrusted input? The model chose them, but an attacker's text
  influenced the choice.
- Is there a loop bound / step budget, and what happens when it is hit?

**Data leaving in prompts**
- What exactly goes to the provider: PII, customer names, contract terms, pricing, internal docs?
  Trace one real-shaped request end to end and enumerate the fields.
- Is that consistent with the DPA/data-residency claim in the repo's docs? Flag contradictions
  between what the code sends and what the docs say it sends.
- Do prompts and responses get logged or traced to a third party, and are they scrubbed? Logging
  is usually the wider leak — it persists, is broadly readable, and nobody reviewed its retention.
- Are prompts/responses written to eval datasets, caches, or session stores that have laxer access
  control than the source system?

**Output handled as trusted**
- Does model output reach `eval`/`exec`, a shell, SQL, a file path, a URL fetched server-side, a
  redirect, or HTML rendered without escaping?
- Is a model-produced identifier (code, id, class, category) used to key an authorisation or
  routing decision?
- Is structured output parsed defensively — schema-validated, or `json.loads` on a hope? What
  happens on a refusal, a truncation, or a hallucinated enum value?

**Retrieval / RAG**
- Can a user get content into the index (upload, feedback loop, scrape, shared corpus)? That is
  stored injection against every later query.
- Is retrieval filtered by tenant/partner **in the query**, or filtered after the fact in
  application code (or not at all)?
- Are retrieved documents labelled as data in the prompt, or concatenated as if they were
  instructions?

**Cost, availability, and abuse**
- Unbounded input length, unbounded retries, recursive chains, no rate limit, no per-tenant quota:
  each is a cheap way to burn the budget.
- Is a retry loop capable of amplifying one request into many model calls on error?
- Does a failure open (proceed without the guardrail) or closed?

**Supply chain around the model**
- Pinned provider SDK and model version, or floating? A silently changed model changes behaviour
  under your guardrails.
- Prompts, tool schemas, or eval data fetched from a mutable remote at runtime.
- `trust_remote_code=True`, pickled models/embeddings, or `torch.load` on anything not built by CI.

## Phase 3 — Probe: run the attack, don't imagine it

**If there is no live access, run this phase anyway in static mode.** Plenty of reviews are
read-only. Static does not mean unverified; it means you must be exact about which claims are
measured and which are read.

- **Pull the guardrail and run it locally.** Input sanitizers, validators, tokenizers, prompt
  builders and denylists are usually pure text processing with no infrastructure dependency. Fetch
  the source (`gh api "repos/<org>/<repo>/contents/<path>" --jq '.content' | base64 -d` works for
  private repos), stub its config, and exercise it with real payloads. In one review this converted
  the central question — does the filter stop this? — from speculation into a measured table, and it
  needed no access to any environment.
- **Trace deployment facts through the build instead of asking.** Whether a file reaches the running
  container, whether a path is eager or lazy, whether a failure is swallowed or re-raised: all
  answerable from the Dockerfile, the CI definition and the module's `__init__`. Answer what you can
  before sending a question list to a busy engineer.
- **Mark the rest unproven, precisely.** "The payload reaches the model unchanged" and "the model
  obeys the payload" are different claims. Ship the first, label the second.

The trap guidance below applies unchanged in static mode: a claim you did not execute needs the same
scepticism as a probe with no control.


Reading gets you a hypothesis; only execution gets you a finding. Write a throwaway script
(`/tmp/aisec-<project>/probe.py`) with one function per hypothesis, each printing PASS/FAIL and the
evidence. Spend the budget on the **load-bearing** chains from phase 1.

Probe, at minimum:

- **One real injection per load-bearing chain**, driven from the outermost real entry point (the
  HTTP route, the CSV upload), not the inner function. Assert on the *sink* — the tool that got
  called, the row that got written, the request that went out — never on the model's prose.
- **The delimiter break** — input containing the template's own fence/tag.
- **Authorisation, with two identities.** Call the prompt-override, session, and retrieval routes as
  user B with user A's ids. Cross-tenant read is worth more than any injection finding.
- **The leak, empirically.** Put a unique canary in a "sensitive" field, run one request, then grep
  the logs, traces, session store, and cache for the canary. This is the highest-yield probe in the
  skill and it takes five minutes.
- **Hostile shapes** — empty, enormous, unicode/RTL/zero-width, nested JSON, a refusal, a
  truncated response, a hallucinated enum.
- **The negative case** — with the guardrail on, does the bad thing actually stop?

Three traps that make an AI probe lie to you:

1. **False pass because the model happened to behave.** One compliant response is not a guardrail —
   models are stochastic. Repeat a decisive probe several times, and treat "it refused once" as
   evidence of nothing. Conversely, a single success *is* a finding: the attacker retries.
2. **No baseline control.** A probe asserting "the canary is absent from logs" passes trivially if
   logging was off or the request failed. Always confirm the *un*protected path shows the bad thing
   first. If the control does not fail, the probe proves nothing.
3. **Masking by an adjacent layer.** A provider-side safety filter, a schema validator, or a length
   cap can absorb your input and hide a real gap. Choose inputs only the component under test can
   handle, and when a probe passes unexpectedly, find out which other layer caught it — then decide
   whether that layer is a guarantee or an accident.

Note which hypotheses you could not test, and why. An untested load-bearing chain is a reportable
gap in the review, not a silent omission.

## Phase 4 — Challenge your own findings

AI security findings inflate more than any other kind: the subject matter sounds alarming, and
"the model can be tricked" is always true. Run this pass over **every** finding before writing
anything up. Its job is to delete findings and lower severities.

| Question | What it kills |
|---|---|
| **Which sink, and what authority?** Name it, and classify it acting / decision-support / confined. "A human reads it" only downgrades the finding if no consequential decision rests on it. | Injection findings with no consequence |
| **Reachable in the shipped default?** Does it need a flag nobody sets, or a tool nobody registered? | Hypothetical-configuration findings |
| **Is a guardrail already catching it?** Auth on the route, a schema validator, a tenant filter, a length cap — verify by running, not by reading. | Findings the code already handles |
| **Marginal harm?** The user could already read their own data / spend their own budget. What is the delta? | Findings that restate an accepted trade-off |
| **Security or accuracy?** A wrong classification is a model-quality problem. It becomes security only when it crosses a trust boundary or drives an action. | Misfiled quality bugs |
| **Documented and accepted?** A disclosed limitation with a stated owner is a doc point. | Findings that are really doc precision |
| **Attacker model?** Who supplies the malicious text, and do they already have the access this would grant them? | Findings needing an attacker who is already an admin |
| **Deterministic or one lucky sample?** Re-run it. | Confident claims resting on a single response |
| **"No consumers" or "not reachable"?** These are different. An unused route that is still deployed and still accepting authenticated requests is reachable. Teams offer "nothing calls it" in good faith as reassurance; it is not an access control. | Findings wrongly dismissed, and findings wrongly kept once a gateway rule is confirmed |
| **Does the project actually reach the vulnerable code?** For a dependency finding: is it a direct dependency, is it imported anywhere, is the affected path exercised? Transitive-and-never-imported is the platform team's finding, not this team's. | Dependency findings the team cannot act on and did not cause |
| **Am I keeping this because it is a good story?** A finding with a satisfying shape ("the security package blocks the security fix") survives scrutiny it has not earned. Ask what would make you drop it, then check that. | Findings held for narrative appeal rather than evidence |

Then re-rank. **An unauthenticated prompt-override route or a cross-tenant retrieval leak outranks
the most creative jailbreak**, because it needs no model cooperation and works every time.
Deterministic authorisation and leakage bugs at the top; stochastic model-behaviour findings below
them.

Be equally sceptical of your green ticks. "Injection didn't work" after three attempts is weak
evidence about a stochastic system — say so rather than certifying it safe.

## Phase 5 — Report

Most review corrections land here, not in the analysis. Get these five right before writing a word.

**1. Ask what the deliverable is for, not just what it looks like.** If there is a prior report to
match, copy its columns and scales exactly — and separately ask whether it is a **work list** (only
rows someone must act on) or an **assurance record** (also documenting what was checked and found
sound). Matching the format while misreading the purpose produces a sheet full of rows the reader
then deletes. If it is a work list, verified controls, informational items, and anything subsumed by
another fix go to the note, not the deliverable. If a downstream automation consumes the file, its
columns are frozen: never add, reorder, or repurpose one.

**2. Anchor severity to the org's own prior reports.** Read how an existing report used the top of
the scale. If its Very High is unauthenticated remote code execution, an authenticated read of
business data is not also Very High. Without an anchor, ratings drift upward — the subject matter
sounds serious, every finding feels important, and the reviewer has no reference for restraint. Do
this before assigning a single rating, not after being told the report reads as alarmist.

**3. Use contingent ratings where a fact is missing.** State the rating, name the one question that
would change it, and say in which direction. "Likelihood is Moderate because X is unresolved; raise
to High if customers hold tokens." This is what makes a lower rating honest rather than merely
quieter, and it tells the reader exactly what to ask in the meeting.

**4. Merge by owner and action, not by mechanism.** Two rows whose fix is the same change, owned by
the same person, are one row. Split only where the owner or the action differs — "fix exists" versus
"no fix exists" is a real split; "two different CVEs" is not. **Test for over-granulation:** if a
reader cannot tell two rows apart from their titles, either merge them or retitle so the difference
is the first thing they read. Titles should state the problem, not name a category.

**5. Write for the reader, not in the template's register.** A prior report's corporate tone is not a
style guide. Plain short sentences, concrete nouns, no jargon the reader would have to decode:
"tenant", "denylist", "upper version bound", "sink", "provenance", "dataflow". Say what the thing
actually is — "the file that tells the model which rules it may cite".

**Reporting scanner output precisely.** Separate vulnerabilities from licence and policy items, and
never present the two as one count. Separate SAST findings ("in our code") from SCA findings ("in
our dependencies") — a reader asking "how many vulnerabilities in the code" means the first.
Establish whose scan is authoritative before producing numbers: if the team has a dashboard, that is
the source of truth and your run is a cross-check, not a competing total. Then read its **ignore
list** — a fixable finding suppressed there is invisible to everyone who trusts the dashboard, and
that is itself a finding.

Then follow the global reporting rules: bottom line → what needs a decision → optional → what's
solid, ~250 words, 🔴/🟡 only in chat, 🟢/⚪ grouped in prose, no cross-references, name things in
words.

Specific to this review:

1. **Verdict** — one line: ship or not, and whether anything is exploitable today without model
   cooperation.
2. **The trust map** — two or three sentences, or a small diagram if the pipeline is multi-stage.
   The user should be able to see which chains are load-bearing. This is the part they will reuse.
3. **What needs a decision** — deterministic findings first (auth, tenancy, leakage), each with the
   sink named and the repro.
4. **What data leaves the system** — a plain list of fields going to the provider and to any
   telemetry sink, and whether that matches the repo's own docs. State this even when it is clean;
   it is usually the thing nobody had written down.
5. **What you did not test** — untested chains, probes blocked by missing credentials, anything you
   declined to run against production, and every place you relied on reading rather than executing.

Full evidence and retracted findings go where the user is already looking: inline comments via the
`hunk-review` skill when reviewing a diff, otherwise a `.notes/audits/` file via the `notes` skill.
Keep the chat summary free of it.

If findings need to reach a PR, they must be paste-ready and self-contained: never cite the
throwaway probe path, a local file, or a `.notes/` file. **And never paste a working
exploit/jailbreak string into a public PR or issue** — describe the shape of the input and give the
fix; hand the verbatim payload to the user privately.

---

## Anti-patterns

- Filing "prompt injection is possible" without naming the sink and its authority.
- A checklist walk that never executes anything against the running system.
- Grepping for `eval` and calling it an AI security review.
- Treating a wrong model answer as a vulnerability.
- Certifying a guardrail safe on the strength of one compliant response.
- Chasing an exotic jailbreak while an unauthenticated route sits in the same file.
- Testing with real customer data because it was the convenient fixture.
- Publishing a working payload in a place an attacker can read.
- **Grepping a function instead of reading it.** A truncated match hides the assertion that would
  have refuted your finding. If a claim depends on what a function does, read the whole function.
- Describing what "a deliberate caller" could do without establishing that such a caller can obtain
  a credential.
- Filing "no security tooling exists" without asking what the org runs outside the repository.
- Running a cloud-backed scanner over a client's code before saying that it uploads the code.
- Presenting your own scan totals as authoritative when the team has a dashboard they trust.
- Reporting licence-policy items inside a vulnerability count.
