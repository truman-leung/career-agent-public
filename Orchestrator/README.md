# Career Agent — Legacy Orchestrator

> **Version:** 0.2.0
> **Purpose:** Public-safe historical note for the deprecated orchestrator surface.

Revision history:

- **v0.2.0:** Reframed the shipped command list around the reduced public workflow surface instead of the fuller private operator command set.
- **v0.1.2:** Replaced private source-tree references with a public-safe historical note and clarified that the exported orchestrator file is now a stub.
- **v0.1.1:** Generalized the scheduling and hosting language from a platform-specific home-lab reference to a generic self-hosted Linux runtime description.
- **v0.1.0:** Added version metadata, clarified the Phase 1 public/private doc split, and added the repo-wide legal notice to the legacy orchestrator README.

This directory is retained for historical reference only.

The active architecture no longer uses the monolithic orchestrator as the
supported execution surface. The supported v2 workflow is:

- `./career-agent compile`
- `./career-agent filter`
- `./career-agent evaluate`
- `./career-agent report`
- `./career-agent run`

The exported public repo keeps this directory only as a historical artifact.
The detailed historical PRD and internal prompt/context surfaces remain private
to the full-fidelity source repo.

## What Still Ships Publicly

- `Orchestrator/orchestrator.py` — a historical stub that explains the deprecation
- `Orchestrator/com.example.career-agent.plist` — a launchd-style schedule example kept for historical context

## Current Note

Use the supported v2 CLI commands and the public summary docs for the current
system shape. Do not treat this directory as the supported runtime path.

## Historical Scheduling Example

### macOS (launchd)

```bash
cp com.example.career-agent.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.example.career-agent.plist
launchctl start com.example.career-agent
```

### Linux (cron — self-hosted Linux runtime)

```bash
0 6 * * * cd /path/to/career-agent && python3 orchestrator.py >> logs/cron.log 2>&1
```

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
