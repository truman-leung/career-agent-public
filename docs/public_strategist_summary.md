# Public Review Summary

> **Version:** 0.2.0
> **Purpose:** Portfolio-safe summary of the structured review layer.

Revision history:

- **v0.2.0:** Reframed the exported summary around structured review and materialization boundaries instead of the private internal layer naming.
- **v0.1.0:** Introduced the public-safe review-layer summary for the sanitized export.

This layer takes prepared job records plus candidate-specific evidence and
produces structured review output that deterministic Python can rank, render,
and present for human review.

## Responsibilities

- accept one prepared record at a time
- combine the record with candidate-specific evidence and policy rules
- emit structured review output instead of free-form prose
- leave final ranking, persistence, and report materialization to deterministic code

## Public-Safe Design Notes

The exported review surface is intentionally constrained:

- the model does not own the final ranked output
- the output contract is validated after generation
- manual and automated review modes share the same data shape
- candidate profile inputs remain separate from shared runtime settings

The public repo does not publish the full review prompt, the most revealing
decision rules, or the complete private operating workflow around review
handoffs.

## Why It Matters

The point of the review layer is to use model judgment where it helps while
still keeping the overall workflow auditable. A human should be able to inspect
what was reviewed, what evidence was selected, what the contract required, and
where deterministic code still governed the final outcome.

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
