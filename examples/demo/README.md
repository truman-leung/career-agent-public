# Demo-Safe Walkthrough

> **Version:** 0.2.0
> **Purpose:** Demo-safe onboarding walkthrough for the synthetic public example.

Revision history:

- **v0.2.0:** Reworked the public walkthrough around the reduced exported command surface and removed the more reconstructive preparation step from the public demo story.
- **v0.1.0:** Added version metadata and the repo-wide legal notice to the demo walkthrough.

This folder contains a synthetic review input fixture for the public repo.

It is meant for onboarding and testing only:

- no personal candidate data
- no live scraped job descriptions
- no generated runtime outputs checked into git

## 1. Seed the synthetic input fixture

Copy the synthetic filtered batch into the runtime contracts directory:

```bash
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
```

## 2. Export a structured review bundle

```bash
./career-agent evaluate --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

## 3. Inspect the generated review bundle

The exported repo will write a structured review bundle under the profile-scoped
staging area. Review the queue and template files before generating model
responses.

## 4. Materialize reports

After producing valid JSON responses for the exported review bundle, run:

```bash
./career-agent report --date 2026-04-03 --profile example
```

## Notes

- Keep `data/` and `logs/` out of git.
- Treat this fixture as synthetic sample input only.
- Replace the shipped profiles before running a real job-search workflow.

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
