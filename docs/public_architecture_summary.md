# Public Architecture Summary

> **Version:** 0.2.0
> **Purpose:** Portfolio-safe overview of the Career Agent system design.

Revision history:

- **v0.2.0:** Reframed the exported system narrative around source capture, deterministic screening, and structured review while keeping the detailed private operating model out of the public mirror.
- **v0.1.0:** Introduced the public-safe architecture summary for the sanitized export and documented the Phase 1 public/private documentation split.

This document explains the system shape without publishing the full private HLD,
internal prompts, acquisition heuristics, or detailed runtime telemetry
contracts.

## What The System Does

Career Agent turns roles from public career sites and employer job pages into a
reviewable shortlist.

At a high level, it has four jobs:

1. capture role data into stable evidence packets
2. screen and normalize the intake with deterministic Python
3. run bounded model-assisted review where judgment helps
4. materialize reports and review outputs for humans

## Public-Safe Architecture View

```mermaid
flowchart LR
    A["Public Career Surfaces"] --> B["Source Capture and Evidence Packaging"]
    B --> C["Deterministic Screening and Persistence"]
    C --> D["Structured Review Layer"]
    D --> E["Ranked Reports and Review Outputs"]
    F["Candidate Profiles"] --> B
    F --> D
```

## Design Principles

- human review stays in the loop
- deterministic Python owns persistence, normalization, validation, and report materialization
- model output is bounded by explicit contracts instead of hidden autonomy
- failures should explain why the system stopped, not pretend success
- candidate-specific inputs stay separate from shared runtime configuration

## What The Public Repo Still Shows Clearly

- explicit decomposition between capture, screening, review, and reporting
- deterministic vs model-assisted boundaries
- profile-based configuration and synthetic demo inputs
- public-safe validation flows and legal packaging
- a workflow that is demoable without exposing the full internal operator playbook

## What Stays Private

The public repo does not ship the full design package. The following stay
private to the working repo:

- the full HLD and PRDs
- the exact acquisition logic and provider-specific handling
- the detailed prompt surfaces and scoring heuristics
- the full recovery and operator workflow model
- the most reconstructive runtime and test surfaces

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
