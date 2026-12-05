# Field completeness and freshness

Generated 2026-12-05 from revision 56f0089a by `npm run report:field-completeness` (scripts/field-completeness-report.mjs). Do not edit by hand.

Field-level completeness for #89 (OPS-01): per reviewed entity kind, the share of records carrying each field, counted against the records in the reviewed files (observed denominators). Freshness buckets each record's review stamp by age at the report date: fresh ≤ 7 days, recent 8–30 days, stale > 30 days.

## Startups (startup-research.json)

Records: 248

Freshness: 215 fresh, 33 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 248 | 248 | 100 |
| website | 236 | 248 | 95.2 |
| founded_year | 178 | 248 | 71.8 |
| hq_city | 150 | 248 | 60.5 |
| hq_country | 153 | 248 | 61.7 |
| source | 248 | 248 | 100 |
| founders (≥1) | 239 | 248 | 96.4 |
| funding_rounds (≥1) | 98 | 248 | 39.5 |
| profile_facts (≥1) | 108 | 248 | 43.5 |
| articles (≥1) | 70 | 248 | 28.2 |

## Founders (across startups)

Records: 539

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| linkedin | 298 | 539 | 55.3 |
| photo_url | 313 | 539 | 58.1 |
| blurb | 166 | 539 | 30.8 |
| socials (≥1) | 342 | 539 | 63.5 |
| source | 539 | 539 | 100 |

## Partners (partners-reviewed.json)

Records: 211

Freshness: 211 fresh, 0 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 211 | 211 | 100 |
| website | 209 | 211 | 99.1 |
| source | 211 | 211 | 100 |
| aliases (≥1) | 55 | 211 | 26.1 |

## Partner-profile people (partner-profiles.json)

Records: 22

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| role | 22 | 22 | 100 |
| source | 22 | 22 | 100 |
| photo | 22 | 22 | 100 |
| linkedin | 21 | 22 | 95.5 |

## Partner-profile companies (partner-profiles.json)

Records: 202

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| source | 202 | 202 | 100 |
| logo | 11 | 202 | 5.4 |
| logo_source | 11 | 202 | 5.4 |

## Partner profiles (freshness by checked)

Records: 16

Freshness: 5 fresh, 11 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| people (≥1) | 11 | 16 | 68.8 |
| companies (≥1) | 14 | 16 | 87.5 |
| geography | 16 | 16 | 100 |
| type | 16 | 16 | 100 |
