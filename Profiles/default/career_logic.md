# Career Logic — System Configuration

> **Document Type:** Agent Configuration File
> **Consumers:** Curator (Ingestion Agent), Strategist (Reasoning Agent), Orchestrator
> **Status:** Starter Template
> **Owner:** Replace with candidate name

## 1. Candidate Profile

| Attribute | Value |
|---|---|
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
|---|---|---|
| **Base salary floor** | $0 CAD | Replace with the candidate minimum |
| **Total compensation target** | $0 CAD | Replace with target total compensation |
| **USD conversion** | 1.35 CAD/USD | Replace if needed |
| **STRATEGIC LATERAL OVERRIDE** | **$0–$0 TC** | Replace only if lateral moves can make strategic sense |

## 3. Seniority Rules

### 3.2 Title Include List



> Managed by `career-agent sync-career-logic`. Edit Section 14 JSON instead of this list.

- Product Manager
- Product Lead
- Technical PM
- Technical Product Manager

### 3.3 Title Exclude List



> Managed by `career-agent sync-career-logic`. Edit Section 14 JSON instead of this list.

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
- Systems Administrator
- SysAdmin
- Member of Technical Staff
- MTS
- IT Support
- Infrastructure
- Infrastructure Engineer
- Site Reliability
- SRE

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A — Example Tier:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| Example Company | `https://example.com/careers` | Greenhouse | Replace with a real target company. |

## 9. LinkedIn Search Configuration

| Parameter | Values |
|---|---|
| **Keywords** | "Senior Product Manager", "Technical Product Manager" |
| **Locations** | Toronto / Canada |
| **Recency** | `r86400` |
| **Seniority** | `4` |
| **Job type** | `F`, `C` |

## 14. Machine-Parseable L0 Rules

This section is consumed by `scripts/l0_filter.py`. Keep it in sync with the human-readable rules above.

```json
{
  "comp_floor_cad": 0,
  "tc_target_cad": 0,
  "usd_to_cad_rate": 1.35,
  "lateral_range_cad": [0, 0],
  "lateral_eligible_tiers": ["1A", "1C", "1D", "2"],
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level", "Systems Administrator", "SysAdmin", "Member of Technical Staff", "MTS", "IT Support", "Infrastructure", "Infrastructure Engineer", "Site Reliability", "SRE"],
  "title_include": ["Product Manager", "Product Lead", "Technical PM", "Technical Product Manager"],
  "seniority_include": ["Senior", "Staff", "Principal", "Lead"],
  "domain_exclude_keywords": [],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {},
  "clearance_us_discard_keywords": ["US clearance", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}
```
