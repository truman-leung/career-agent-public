# Public Capture Summary

> **Version:** 0.2.0
> **Purpose:** Portfolio-safe summary of the source-capture and evidence-packaging layer.

Revision history:

- **v0.2.0:** Reframed the exported summary around source capture and evidence packaging instead of the private internal layer naming.
- **v0.1.0:** Introduced the public-safe capture-layer summary for the sanitized export.

This layer turns roles from public career sites and employer job pages into
structured candidate records that downstream screening and review stages can
reason about.

## Responsibilities

- gather role data from public employer-controlled job surfaces
- package enough evidence to support downstream review and debugging
- normalize identity and job metadata into stable record shapes
- stop cleanly when the system encounters ambiguity, duplication, or broken inputs
- preserve machine-readable reasons for why a role advanced, stopped, or was skipped

## Public-Safe Design Notes

The exported repo intentionally shows the existence of:

- multiple acquisition paths for different surface shapes
- deterministic normalization before later review stages
- explicit duplicate handling and bounded retry behavior
- structured telemetry and stop reasons for human inspection

The public repo intentionally does not publish the most reconstructive details
of how the system collects from each surface or how the private operator model
decides between internal recovery paths.

## Why It Matters

The hard problem is not just finding a role link. It is deciding when the
system has collected enough trustworthy evidence, when a surface is ambiguous,
when a record is a duplicate, and when the right behavior is to fail closed and
surface the uncertainty clearly.

That is why the capture layer exists as a distinct system concern rather than a
thin scraper wrapper.

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
