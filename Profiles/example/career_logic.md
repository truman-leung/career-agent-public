# Career Logic - System Configuration

> **Document Type:** Agent Configuration File
> **Consumers:** Curator (Ingestion Agent), Strategist (Reasoning Agent), Orchestrator
> **Status:** Synthetic Worked Example
> **Owner:** Jordan Park

## 1. Candidate Profile

| Attribute | Value |
|---|---|
| Name | Jordan Park |
| Current Role | Senior Revenue Operations Analyst, B2B SaaS |
| Current All-In TC | $104,000 CAD |
| Location | Calgary, AB |
| Open to US-Remote | Yes, if the employer can hire in Canada |
| Work Authorization | Canadian citizen |
| Notice Period | 3 weeks |

## 2. Compensation Rules

### 2.1 Hard Floors & Targets

| Rule | Value | Notes |
|---|---|---|
| **Base salary floor** | $95,000 CAD | Avoid stepping backward for analyst-level or coordinator-heavy roles. |
| **Total compensation target** | $120,000 CAD | Target band for RevOps manager, GTM systems, or business operations roles. |
| **USD conversion** | 1.34 CAD/USD | Working assumption for US-listed roles. |
| **STRATEGIC LATERAL OVERRIDE** | **$105,000-$118,000 TC** | Acceptable if the role materially expands CRM architecture, CPQ, lifecycle automation, or cross-functional systems ownership. |

## 3. Seniority Rules

### 3.2 Title Include List

- Senior Revenue Operations Analyst
- Revenue Operations Manager
- Sales Operations Manager
- GTM Systems Manager
- Business Operations Manager
- CRM Manager
- Customer Operations Manager
- Process Improvement Manager

### 3.3 Title Exclude List

- Associate
- Junior
- Intern
- Co-op
- SDR
- BDR
- Account Executive
- Director
- VP
- Chief

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A - B2B SaaS Workflow and Revenue Platforms:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| Northline Workflow | `https://careers.example.com/northline-workflow` | Greenhouse | Strong fit for CRM, routing, and lifecycle automation roles. |
| HarborStack | `https://careers.example.com/harborstack` | Lever | Good fit when the role blends analytics, RevOps, and systems ownership. |

**Tier 1B - Field Service, Logistics, and Customer Delivery Platforms:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| RouteSignal | `https://careers.example.com/routesignal` | Workday | Good fit for process, dispatch, and service-ops systems roles. |
| ParcelGrid | `https://careers.example.com/parcelgrid` | Ashby | Strong fit for customer lifecycle and exception-management operations. |

**Tier 2 - Marketplace and Subscription Businesses:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| BrightCart | `https://careers.example.com/brightcart` | Greenhouse | Good fit for funnel operations and renewal process ownership. |
| LoftLane | `https://careers.example.com/loftlane` | Lever | Good fit for growth operations and internal systems roles. |

## 6. Domain Exclusion List

- Pure quota-carrying sales roles
- Agency or consulting roles with no internal systems ownership
- Gambling, crypto, payday lending, or predatory lending
- Roles requiring deep software engineering execution as the primary job
- Roles centered on outbound prospecting, SDR management, or commission-heavy compensation

## 9. LinkedIn Search Configuration

| Parameter | Values |
|---|---|
| **Keywords** | "Revenue Operations Manager", "Senior Revenue Operations Analyst", "Sales Operations Manager", "GTM Systems Manager", "CRM Manager", "Business Operations Manager" |
| **Locations** | Calgary / Canada / Remote |
| **Recency** | `r604800` |
| **Seniority** | `4`, `5` |
| **Job type** | `F` |

## 10. Source Priority Order

1. Direct B2B SaaS and workflow-platform career pages
2. LinkedIn
3. Marketplace, logistics, and customer-platform postings

## 14. Machine-Parseable L0 Rules

```json
{
  "comp_floor_cad": 95000,
  "tc_target_cad": 120000,
  "usd_to_cad_rate": 1.34,
  "lateral_range_cad": [105000, 118000],
  "lateral_eligible_tiers": ["1A", "1B", "2"],
  "fintech_tier": "2",
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level", "SDR", "BDR", "Account Executive"],
  "title_include": ["Revenue Operations", "Sales Operations", "GTM Systems", "Business Operations", "CRM Manager", "Customer Operations"],
  "seniority_include": ["Senior", "Lead", "Principal", "Manager"],
  "domain_exclude_keywords": ["gambling", "casino", "crypto", "blockchain", "cryptocurrency", "tobacco", "vaping", "adult content", "pornography", "mlm", "multi-level marketing", "payday lending", "predatory lending"],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {},
  "clearance_us_discard_keywords": ["US clearance", "US Secret", "US Top Secret", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}
```
