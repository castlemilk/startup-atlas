# Field completeness and freshness

Generated 2026-11-29 from revision 52444b1 by `npm run report:field-completeness` (scripts/field-completeness-report.mjs). Do not edit by hand.

Field-level completeness for #89 (OPS-01): per reviewed entity kind, the share of records carrying each field, counted against the records in the reviewed files (observed denominators). Freshness buckets each record's review stamp by age at the report date: fresh ≤ 7 days, recent 8–30 days, stale > 30 days.

## Startups (startup-research.json)

Records: 61

Freshness: 61 fresh, 0 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 61 | 61 | 100 |
| website | 60 | 61 | 98.4 |
| founded_year | 28 | 61 | 45.9 |
| hq_city | 56 | 61 | 91.8 |
| hq_country | 57 | 61 | 93.4 |
| source | 61 | 61 | 100 |
| founders (≥1) | 61 | 61 | 100 |
| funding_rounds (≥1) | 58 | 61 | 95.1 |
| profile_facts (≥1) | 61 | 61 | 100 |
| articles (≥1) | 41 | 61 | 67.2 |

## Founders (across startups)

Records: 141

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| linkedin | 98 | 141 | 69.5 |
| photo_url | 98 | 141 | 69.5 |
| blurb | 139 | 141 | 98.6 |
| socials (≥1) | 124 | 141 | 87.9 |
| source | 141 | 141 | 100 |

## Partners (partners-reviewed.json)

Records: 207

Freshness: 207 fresh, 0 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 207 | 207 | 100 |
| website | 207 | 207 | 100 |
| source | 207 | 207 | 100 |
| aliases (≥1) | 51 | 207 | 24.6 |

## Partner-profile people (partner-profiles.json)

Records: 22

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| role | 22 | 22 | 100 |
| source | 22 | 22 | 100 |
| photo | 22 | 22 | 100 |
| linkedin | 21 | 22 | 95.5 |

## Partner-profile companies (partner-profiles.json)

Records: 46

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| source | 46 | 46 | 100 |
| logo | 11 | 46 | 23.9 |
| logo_source | 11 | 46 | 23.9 |

## Partner profiles (freshness by checked)

Records: 11

Freshness: 11 fresh, 0 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| people (≥1) | 11 | 11 | 100 |
| companies (≥1) | 9 | 11 | 81.8 |
| geography | 11 | 11 | 100 |
| type | 11 | 11 | 100 |
