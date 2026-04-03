# Career Logic - System Configuration

> **Document Type:** Agent Configuration File
> **Consumers:** Curator (Ingestion Agent), Strategist (Reasoning Agent), Orchestrator
> **Status:** Synthetic Worked Example
> **Owner:** Casey Morgan

## 1. Candidate Profile

| Attribute | Value |
|---|---|
| Name | Casey Morgan |
| Current Role | Senior Business Analyst, Service Transformation |
| Current All-In TC | $138,000 CAD |
| Location | Toronto, ON |
| Open to US-Remote | Yes, remote-first only |
| Work Authorization | Canadian citizen |
| Notice Period | 4 weeks |

## 2. Compensation Rules

### 2.1 Hard Floors & Targets

| Rule | Value | Notes |
|---|---|---|
| **Base salary floor** | $125,000 CAD | Avoid moving backward on compensation for a lateral BA role. |
| **Total compensation target** | $155,000 CAD | Target band for health tech platform, implementation, or operations roles. |
| **USD conversion** | 1.35 CAD/USD | Working assumption for US-listed roles. |
| **STRATEGIC LATERAL OVERRIDE** | **$130,000-$145,000 TC** | Acceptable for a role that materially strengthens health tech product/platform experience. |

## 3. Seniority Rules

### 3.2 Title Include List

- Senior Business Analyst
- Lead Business Analyst
- Business Systems Analyst
- Product Operations Manager
- Platform Operations Manager
- Implementation Lead
- Regulatory Operations Manager
- Program Manager

### 3.3 Title Exclude List

- Associate
- Junior
- Intern
- Co-op
- Account Executive
- Director
- VP
- Chief

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A - Health Tech Platforms:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| Helix Health Cloud | `https://careers.example.com/helix-health-cloud` | Greenhouse | Workflow, implementation, and platform operations target. |
| Cedar Path Health | `https://careers.example.com/cedar-path-health` | Lever | Strong fit when role combines operations and product execution. |

**Tier 1B - Public Service and Regulated Delivery:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| Civic Health Services | `https://careers.example.com/civic-health-services` | Workday | Good fit for implementation and health-system modernization roles. |
| Meridian Benefits Exchange | `https://careers.example.com/meridian-benefits-exchange` | Ashby | Good fit for regulated workflow and reporting work. |

## 6. Domain Exclusion List

- Pure sales roles
- Revenue-only roles without workflow or platform ownership
- Gambling, crypto, payday lending, or predatory lending
- Roles requiring direct clinical licensure

## 9. LinkedIn Search Configuration

| Parameter | Values |
|---|---|
| **Keywords** | "Senior Business Analyst", "Lead Business Analyst", "Implementation Lead", "Product Operations Manager", "Regulatory Operations Manager", "HealthTech Business Analyst" |
| **Locations** | Toronto / Canada |
| **Recency** | `r604800` |
| **Seniority** | `4`, `5` |
| **Job type** | `F` |

## 10. Source Priority Order

1. Direct health tech company career pages
2. LinkedIn
3. Public-sector digital health and benefits modernization postings

## 14. Machine-Parseable L0 Rules

```json
{
  "comp_floor_cad": 125000,
  "tc_target_cad": 155000,
  "usd_to_cad_rate": 1.35,
  "lateral_range_cad": [130000, 145000],
  "lateral_eligible_tiers": ["1A", "1B", "1C", "2"],
  "fintech_tier": "2",
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level", "Account Executive"],
  "title_include": ["Business Analyst", "Business Systems Analyst", "Implementation Lead", "Product Operations", "Platform Operations", "Regulatory Operations", "Program Manager"],
  "seniority_include": ["Senior", "Lead", "Principal", "Manager"],
  "domain_exclude_keywords": ["gambling", "casino", "crypto", "blockchain", "cryptocurrency", "tobacco", "vaping", "adult content", "pornography", "mlm", "multi-level marketing", "payday lending", "predatory lending"],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {},
  "clearance_us_discard_keywords": ["US clearance", "US Secret", "US Top Secret", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}
```
