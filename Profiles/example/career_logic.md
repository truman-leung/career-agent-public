# Career Logic — Synthetic Worked Example

> **Document Type:** Agent Configuration File
> **Consumers:** Source Capture, Structured Review, Historical Orchestration
> **Status:** Public Synthetic Example
> **Owner:** Casey Morgan (synthetic example)

All values in this file are synthetic demo inputs for the public repo.

## 1. Candidate Profile

| Attribute | Value |
| --- | --- |
| Name | Casey Morgan |
| Current Role | Senior Business Analyst, Service Transformation |
| Current All-In TC | $132,000 CAD (synthetic demo value) |
| Location | Canada (remote-friendly) |
| Open to US-Remote | Yes, remote-first only |
| Work Authorization | Canadian citizen |
| Notice Period | 4 weeks |

## 2. Compensation Rules

### 2.1 Hard Floors & Targets

| Rule | Value | Notes |
| --- | --- | --- |
| **Base salary floor** | $118,000 CAD | Synthetic demo floor for platform and operations roles. |
| **Total compensation target** | $145,000 CAD | Synthetic demo target for health-platform and implementation roles. |
| **USD conversion** | 1.35 CAD/USD | Working assumption for US-listed roles. |
| **STRATEGIC LATERAL OVERRIDE** | **$115,000-$135,000 TC** | Acceptable for a role that materially strengthens platform or implementation experience. |

## 3. Seniority Rules

### 3.2 Title Include List

> Keep this prose aligned with Section 14 JSON if you customize the template.

- Business Analyst
- Business Systems Analyst
- Implementation Lead
- Product Operations
- Platform Operations
- Regulatory Operations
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
- Account Executive
- Marketing
- Sales

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A — Health Platform and Workflow Targets:**

| Company | Career Page URL | ATS Platform | Notes |
| --- | --- | --- | --- |
| Northshore Health Platform | `https://careers.example.com/northshore-health-platform` | Greenhouse | Strong fit for workflow and platform operations roles. |
| Civic Health Services | `https://careers.example.com/civic-health-services` | Workday | Good fit for implementation and modernization roles. |
| Clearpath Benefits Exchange | `https://careers.example.com/clearpath-benefits-exchange` | Lever | Strong fit for regulated operations and reporting roles. |

## 6. Domain Exclusion List

- Pure sales roles
- Revenue-only roles without workflow or platform ownership
- Gambling, crypto, payday lending, or predatory lending
- Roles requiring direct clinical licensure

## 9. LinkedIn Search Configuration

| Parameter | Values |
| --- | --- |
| **Keywords** | "Senior Business Analyst", "Lead Business Analyst", "Implementation Lead", "Product Operations Manager", "Regulatory Operations Manager" |
| **Locations** | Canada |
| **Recency** | `r604800` |
| **Seniority** | `4`, `5` |
| **Job type** | `F` |

## 10. Source Priority Order

1. Direct health-platform career pages
2. LinkedIn
3. Public-sector digital health and benefits modernization postings

## 14. Machine-Parseable L0 Rules

```json
{
  "comp_floor_cad": 118000,
  "tc_target_cad": 145000,
  "usd_to_cad_rate": 1.35,
  "lateral_range_cad": [115000, 135000],
  "lateral_eligible_tiers": ["1A", "1B", "1C", "2"],
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level", "Account Executive", "Marketing", "Sales"],
  "title_include": ["Business Analyst", "Business Systems Analyst", "Implementation Lead", "Product Operations", "Platform Operations", "Regulatory Operations", "Program Manager"],
  "routing_include_phrases": ["Business Systems Analyst", "Implementation Lead", "Product Operations", "Program Manager"],
  "routing_category_regexes": ["\\bbusiness systems\\b", "\\bimplementation\\b", "\\boperations\\b", "\\bprogram\\b"],
  "routing_family_queries": ["Operations", "Program", "Implementation"],
  "seniority_include": ["Senior", "Lead", "Principal", "Manager"],
  "domain_exclude_keywords": ["gambling", "casino", "crypto", "blockchain", "cryptocurrency", "tobacco", "vaping", "adult content", "pornography", "mlm", "multi-level marketing", "payday lending", "predatory lending"],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {},
  "clearance_us_discard_keywords": ["US clearance", "US Secret", "US Top Secret", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}
```
