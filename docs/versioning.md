# Versioning Methodology

> **Version:** 0.2.0
> **Purpose:** Public-safe versioning guide for the exported Career Agent repo.

Revision history:

- **v0.2.0:** Abstracted the public wording around runtime stages and kept the examples focused on the shipped public workflow surface.
- **v0.1.3:** Removed references to the private export-governance docs and kept the public examples focused on shipped public docs only.
- **v0.1.2:** Replaced private-file references with public-safe examples and clarified the public/private boundary for versioned design docs.
- **v0.1.1:** Added the repo-wide license and intellectual property notice to the publicly shipped documentation set.
- **v0.1.0:** Reset app and document revisions to semantic versioning starting at `0.1.0` while preserving the separate app-version, persisted-record provenance, and document-version domains.

## Version Types

This repo uses three distinct version concepts. They must stay separate.

### 1. App Version

- Source of truth: `career_agent.__version__` in `career_agent/__init__.py`
- Field: `career_agent.__version__`
- Format: semantic versioning (`MAJOR.MINOR.PATCH`)
- Current use: live operational telemetry such as:
  - `CURATOR_PROGRESS` log lines
  - packet traces
  - planner traces
  - top-level local run payloads
- Bump this when the shipped application/runtime behavior changes in a way operators or maintainers should be able to identify in logs and traces.

### 2. Persisted Record Provenance Version

- Source of truth: helper-owned persistence defaults such as `career_agent/curator_persistence.py`
- Field: `metadata.curator_version`
- Current use: persisted job-record provenance and downstream raw-ingestion compatibility checks
- This is not the same as `app_version`.
- Bump this only when the persisted record contract, provenance requirements, or downstream compatibility expectations materially change.

### 3. Document Version

- Source of truth: each versioned doc’s own header and revision/change history
- Format: semantic versioning (`MAJOR.MINOR.PATCH`)
- Public-safe examples in this exported repo:
  - `docs/public_architecture_summary.md`
  - `docs/public_curator_summary.md`
  - `docs/public_strategist_summary.md`
  - `docs/script_catalog.md`
- Some detailed internal design docs remain private in the full-fidelity source repo and are intentionally replaced by public-safe summaries here.

## Update Rules

- Keep the three version types independent unless a change truly affects more than one layer.
- A runtime/logging change may require:
  - app-version bump
  - doc-version bumps
  - no `metadata.curator_version` bump
- A persisted-record schema or provenance change may require:
  - `metadata.curator_version` bump
  - doc-version bumps
  - optional app-version bump if operators need the change surfaced in runtime telemetry
- A doc-only clarification usually requires:
  - doc-version bump only

## Shared Agent Workflow

- Start from the change itself, not from a version number. Decide which version domains are affected, then bump only those domains.
- When app/runtime behavior changes:
  - bump `career_agent.__version__`
  - update any telemetry/logging that should surface that version
  - bump the affected versioned docs
  - do not bump `metadata.curator_version` unless persisted-record compatibility also changed
- When persisted-record compatibility changes:
  - bump `metadata.curator_version`
  - update downstream compatibility logic/tests
  - bump the affected versioned docs
  - optionally bump `career_agent.__version__` if operators should distinguish the runtime in logs/traces
- When only documentation/spec wording or diagrams change:
  - bump the affected document version(s)
  - do not bump app or record-provenance versions unless behavior changed too
- Keep this methodology centralized. Agents should point back to `docs/versioning.md` instead of creating one-off versioning rules elsewhere.

## Agent Rules

- Always use `docs/versioning.md` as the canonical repo versioning policy.
- When changing telemetry or runtime logs, use `career_agent.__version__` rather than duplicating a string literal.
- When changing persisted-record provenance rules, update the code that owns `metadata.curator_version`, the downstream compatibility tests, and the relevant docs together.
- When updating any versioned doc, also update its revision/change history entry in the same change.
- If a change touches app versioning methodology itself, update this document and the private source-of-truth instructions together.

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
