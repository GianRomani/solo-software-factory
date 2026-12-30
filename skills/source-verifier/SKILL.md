---
name: source-verifier
description: >-
  Audit a draft note, technical spec, or research summary for citation integrity,
  source provenance, orphan references, and unsupported quantitative claims.
  Adapted from Companion-Inc/feynman's verifier protocol (harness-agnostic).
---

# Source Verifier

Run an adversarial provenance and citation pass over a draft document before publishing or merging.

## Core Checklist

1. **Anchor factual claims:** Every concrete factual or quantitative claim must trace to a specific source. Hedged/opinion statements do not require citations.
2. **Verify URLs resolve to the claimed content:** Confirm each URL returns a valid page and does not redirect to unrelated content. Flag or replace `404`/dead links.
3. **Verify meaning, not topic overlap:** A citation is valid only if the source actually supports the specific number, quote, attribution, or conclusion attached to it.
4. **No orphan citations, no orphan sources:** Every inline citation must appear in `## References`, and every entry in `## References` must be referenced or used in the body.
5. **Refuse fake certainty:** Do not use words like `verified`, `confirmed`, or `reproduced` unless the underlying check or evidence is explicitly shown.
6. **Audit numbers and attributions:** Scan for percentages, benchmarks, timelines, and company-specific claims (e.g., "X uses Y"). Attribute company-specific practices to that company rather than generalizing them to the whole industry.

## Output Format

Return a concise audit report before applying edits:
- **Orphan sources / orphan citations**
- **Broken or mismatched URLs**
- **Unsupported or over-generalized claims** (quoting the exact sentence + suggested fix)
