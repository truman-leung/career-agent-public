# Versioning Methodology

> **Version:** 0.1.0
> **Purpose:** Single source of truth for how version numbers are defined, stored, and updated across the Career Agent repo.

Revision history:

- **v0.1.0:** Reset app and document revisions to semantic versioning starting at `0.1.0` while preserving the separate app-version, persisted-record provenance, and document-version domains.
- **legacy v1.1:** Standardized the shared agent workflow for app-version bumps, persisted-record provenance version bumps, and versioned document revision bumps.
- **legacy v1.0:** Introduced the dedicated repo-wide versioning methodology document.

## Version Types

This repo uses three distinct version concepts. They must stay separate.

### 1. App Version

- Source of truth: [career_agent/__init__.py](/path/to/career-agent/career_agent/__init__.py)
- Field: `career_agent.__version__`
- Format: semantic versioning (`MAJOR.MINOR.PATCH`)
- Current use: live operational telemetry such as:
  - `CURATOR_PROGRESS` log lines
  - packet traces
  - Gemma traces
  - top-level local Curator run payloads
- Bump this when the shipped application/runtime behavior changes in a way operators or maintainers should be able to identify in logs and traces.
- Do not hardcode app-version strings in logging or trace code. Import `career_agent.__version__`.
- If code changes materially alter runtime behavior, telemetry, routing, planner execution, persistence helpers, or operator-visible CLI/runtime flow, that normally warrants an app-version bump.

### 2. Persisted Record Provenance Version

- Source of truth: helper-owned persistence defaults such as [career_agent/curator_persistence.py](/path/to/career-agent/career_agent/curator_persistence.py)
- Field: `metadata.curator_version`
- Current use: persisted job-record provenance and downstream raw-ingestion compatibility checks
- This is not the same as `app_version`.
- Bump this only when the persisted record contract, provenance requirements, or downstream compatibility expectations materially change.
- Do not bump `metadata.curator_version` just because runtime behavior, benchmarks, planner logic, or logging changed.
- If helper-written record shape, required provenance fields, or compatibility semantics change, update the owning code, compatibility tests, and docs together.

### 3. Document Version

- Source of truth: each versioned doc’s own header and revision/change history
- Format: semantic versioning (`MAJOR.MINOR.PATCH`)
- Current examples:
  - [docs/curator_browser_backends.md](/path/to/career-agent/docs/curator_browser_backends.md)
  - [Curator Agent/PRD/PRD_Curator_Ingestion_Agent_v1.md](/path/to/career-agent/Curator%20Agent/PRD/PRD_Curator_Ingestion_Agent_v1.md)
  - [Curator Agent/curator_instructions.md](/path/to/career-agent/Curator%20Agent/curator_instructions.md)
  - [hld_career_agent.md](/path/to/career-agent/hld_career_agent.md)
- Doc versions track document revision history, not package/runtime telemetry version.
- Doc versions now use semver-style revision numbers starting from `0.1.0`; they still remain independent from `career_agent.__version__`.
- Bump a doc version whenever its governed behavior, workflow, telemetry contract, architecture description, or diagrams materially change.
- Versioned docs should record the change in both the header summary and the revision/change history section in the same edit.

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
- Keep this methodology centralized. Agents should point back to this document instead of creating one-off versioning rules elsewhere.

## Agent Rules

- Always use [docs/versioning.md](/path/to/career-agent/docs/versioning.md) as the canonical repo versioning policy.
- When changing telemetry or runtime logs, use `career_agent.__version__` rather than duplicating a string literal.
- When changing persisted-record provenance rules, update the code that owns `metadata.curator_version`, the downstream compatibility tests, and the relevant docs together.
- When updating any versioned doc, also update its revision/change history entry in the same change.
- If a change touches app versioning methodology itself, update this document and `AGENTS.md` together.
