# Career Logic — Starter Template

> **Document Type:** Agent Configuration File
> **Consumers:** Source Capture, Structured Review, Historical Orchestration
> **Status:** Public Starter Template
> **Owner:** Replace with candidate name

This public starter file is intentionally generic. Replace the candidate-specific values before
using it for a real search workflow.

## 1. Candidate Profile

| Attribute | Value |
| --- | --- |
| Name | Replace with candidate name |
| Current Role | Replace with current role |
| Current All-In TC | Replace with compensation |
| Location | Replace with primary location |
| Open to US-Remote | Replace with yes/no and constraints |
| Work Authorization | Replace with work authorization |
| Notice Period | Replace with notice period |

## 2. Compensation Rules

### 2.1 Hard Floors & Targets

| Rule | Value | Notes |
| --- | --- | --- |
| **Base salary floor** | $0 CAD | Replace with the candidate minimum. |
| **Total compensation target** | $0 CAD | Replace with the candidate target. |
| **USD conversion** | 1.35 CAD/USD | Replace if needed. |
| **STRATEGIC LATERAL OVERRIDE** | **$0-$0 TC** | Replace only if lateral moves can make strategic sense. |

## 3. Seniority Rules

### 3.2 Title Include List

> Keep this prose aligned with Section 14 JSON if you customize the template.

- Product Manager
- Product Operations
- Business Systems Analyst
- Program Manager

### 3.3 Title Exclude List

> Keep this prose aligned with Section 14 JSON if you customize the template.

- Director
- VP
- Vice President
- Chief
- Head of
- Junior
- Associate
- Intern
- Co-op
- Entry Level

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A — Example Tier:**

| Company | Career Page URL | ATS Platform | Notes |
| --- | --- | --- | --- |
| Example Company | `https://example.com/careers` | Greenhouse | Replace with a real target company. |

## 9. LinkedIn Search Configuration

| Parameter | Values |
| --- | --- |
| **Keywords** | "Product Manager", "Business Systems Analyst" |
| **Locations** | Replace with target locations |
| **Recency** | `r604800` |
| **Seniority** | `4`, `5` |
| **Job type** | `F` |

## 14. Machine-Parseable L0 Rules

```json
{
  "comp_floor_cad": 0,
  "tc_target_cad": 0,
  "usd_to_cad_rate": 1.35,
  "lateral_range_cad": [0, 0],
  "lateral_eligible_tiers": ["1A", "1B", "1C", "2"],
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level"],
  "title_include": ["Product Manager", "Product Operations", "Business Systems Analyst", "Program Manager"],
  "seniority_include": ["Senior", "Lead", "Principal", "Manager"],
  "domain_exclude_keywords": [],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {},
  "clearance_us_discard_keywords": ["US clearance", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}
```
