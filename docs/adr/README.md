# Architecture Decision Records (ADRs)

Durable architectural decisions for `solo-software-factory` live here in Git so both humans and agents can understand *why* boundaries exist and detect drift over time.

> **Rule of thumb:** Put durable architectural decisions in committed `docs/adr/NNNN-<slug>.md`. Put ephemeral feature specs and session scratch notes in local gitignored `.notes/`.

## Index

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-thin-stdlib-build-to-delete.md) | Thin Stdlib Scripts Over Custom Orchestration (Build to Delete) | Accepted |
| [0002](0002-three-layer-verification-and-holdouts.md) | Three-Layer Verification, Risk-Proportional Review & Holdout E2E | Accepted |
| [0003](0003-portable-skills-and-supply-chain-baseline.md) | Harness-Agnostic Skills & Supply-Chain Security Baseline | Accepted |
| [0004](0004-repo-local-gates-and-bootstrap.md) | Repo-Local Project Gates & Trust Boundary | Accepted |

Copy [`_template.md`](_template.md) to add a new ADR.
