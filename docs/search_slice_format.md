# LinkedIn Search Slice Format

LinkedIn search configuration uses **structured search slices** defined in `Profiles/{slug}/career_logic.md` section 9.2. The Curator builds query URLs directly from these slices — no prose is parsed at runtime.

## Schema

Each slice is a JSON object in the `### 9.2 Search Slices` fenced block:

```json
{
  "label": "string (required)",
  "keywords": "string (required) — Boolean LinkedIn query",
  "geoId": "string | number — numeric LinkedIn region ID (preferred over text location)",
  "f_TPR": "string — recency filter (r86400 / r604800 / r2592000)",
  "f_WT": "string — workplace type (1=On-site, 2=Remote, 3=Hybrid; comma-separate for multiple)",
  "f_E": "string — seniority level (4=Mid-Senior, 5=Director, 6=Executive)",
  "f_JT": "string — job type (F=Full-time, C=Contract; comma-separate for multiple)",
  "f_SB2": "string — salary tier (1/$40K+ to 9/$200K+)",
  "sortBy": "string — DD=Date, R=Relevance",
  "f_AL": "string — 'true' for Easy Apply only"
}
```

`label` and `keywords` are required. All other fields are optional.

## Recency and CLI `--timeframe`

If `f_TPR` is present in the slice, it takes precedence. If omitted, the CLI `--timeframe` flag maps to a default recency:

| `--timeframe` | Default `f_TPR` |
|---|---|
| `day` | `r86400` |
| `week` | `r604800` |
| `month` | `r2592000` |

## GeoId Reference

| Region | `geoId` |
|---|---|
| Toronto, Ontario, Canada | `100025096` |
| Canada (national) | `101174742` |
| United States | `103644278` |

Use `geoId` instead of text `location` — numeric IDs are stable across LinkedIn UI changes.

## Salary Tiers (`f_SB2`)

| Value | Approximate Floor |
|---|---|
| `1` | $40,000+ |
| `3` | $80,000+ |
| `5` | $120,000+ |
| `7` | $160,000+ |
| `9` | $200,000+ |

## Example Slices

```json
[
  {
    "label": "senior_pm_toronto_hybrid",
    "keywords": "(\"Senior Product Manager\" OR \"Staff PM\") NOT Banking NOT Finance",
    "geoId": "100025096",
    "f_TPR": "r604800",
    "f_WT": "2,3",
    "f_E": "4",
    "f_SB2": "6",
    "sortBy": "DD"
  },
  {
    "label": "ai_pm_canada_remote",
    "keywords": "(\"LLM\" OR \"Generative AI\" OR \"Agentic\") AND \"Product Manager\"",
    "geoId": "100025096",
    "f_TPR": "r2592000",
    "f_WT": "2",
    "f_E": "4",
    "sortBy": "DD"
  }
]
```

## Parsing

`career_agent/career_logic.py::parse_search_slices()` reads the JSON block from section 9.2 and returns a list of slice dicts. Slices missing a `keywords` field are silently dropped.

`career_agent/curator_context.py::build_curator_context()` iterates slices and constructs one `linkedin_query` packet per slice using `quote_plus` for the keywords value and raw string values for all other params.
