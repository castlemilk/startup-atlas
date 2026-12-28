# Field completeness and freshness

Generated 2026-12-28 from revision 25515e24 by `npm run report:field-completeness` (scripts/field-completeness-report.mjs). Do not edit by hand.

Field-level completeness for #89 (OPS-01): per reviewed entity kind, the share of records carrying each field, counted against the records in the reviewed files (observed denominators). Freshness buckets each record's review stamp by age at the report date: fresh ≤ 7 days, recent 8–30 days, stale > 30 days.

## Startups (startup-research.json)

Records: 2687

Freshness: 360 fresh, 2294 recent, 33 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 2687 | 2687 | 100 |
| website | 2161 | 2687 | 80.4 |
| founded_year | 2092 | 2687 | 77.9 |
| hq_city | 2101 | 2687 | 78.2 |
| hq_country | 2364 | 2687 | 88 |
| source | 2687 | 2687 | 100 |
| founders (≥1) | 2554 | 2687 | 95.1 |
| funding_rounds (≥1) | 1514 | 2687 | 56.3 |
| profile_facts (≥1) | 1688 | 2687 | 62.8 |
| articles (≥1) | 81 | 2687 | 3 |

## Founders (across startups)

Records: 5623

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| linkedin | 1400 | 5623 | 24.9 |
| photo_url | 1744 | 5623 | 31 |
| blurb | 170 | 5623 | 3 |
| socials (≥1) | 1452 | 5623 | 25.8 |
| source | 5623 | 5623 | 100 |

## Partners (partners-reviewed.json)

Records: 213

Freshness: 213 fresh, 0 recent, 0 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| description | 213 | 213 | 100 |
| website | 211 | 213 | 99.1 |
| source | 213 | 213 | 100 |
| aliases (≥1) | 59 | 213 | 27.7 |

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

Freshness: 0 fresh, 5 recent, 11 stale, 0 undated.

| Field | Present | Total | % |
| --- | ---: | ---: | ---: |
| people (≥1) | 11 | 16 | 68.8 |
| companies (≥1) | 14 | 16 | 87.5 |
| geography | 16 | 16 | 100 |
| type | 16 | 16 | 100 |
