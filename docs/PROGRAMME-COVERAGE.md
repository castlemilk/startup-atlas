# Programme coverage by state and type

Generated 2026-12-28 from revision 25515e24 by `npm run report:programme-coverage` (scripts/programme-coverage-report.mjs). Do not edit by hand.

Coverage for #80 (CRAWL-03): the reviewed programme source inventory in `data/program-sources.json` with scan completeness from `data/crawl-source-state.json`, and accepted (published) opportunities from `data/catalogue.json` counted by type and country scope. Opportunities carry country scope only, so state coverage is read from the sources: an AU-scoped opportunity applies in every state, and a state counts as covered when a reviewed state-specific source exists for it. Candidate counts are recorded per crawl run, not per state, and are not estimated here.

## Summary

Reviewed programme sources: 21 (21 in scan state, 17 succeeded at least once, 5 currently failing). Published opportunities: 124 across 8 types. AU-scoped opportunities: 44. Scope unknown: 41.

Australian states/territories with a state-specific reviewed source: 8 of 8. Recorded gaps: none.

## Australian states and territories

National sources (scope "Australia", applying in every state): 1. AU-scoped opportunities applying in every state: 44.

| State / territory | State-specific sources | Succeeded | Status |
| --- | ---: | ---: | --- |
| New South Wales | 1 | 1 | Covered |
| Victoria | 2 | 2 | Covered |
| Queensland | 1 | 1 | Covered |
| South Australia | 1 | 1 | Covered |
| Western Australia | 2 | 2 | Covered |
| Tasmania | 1 | 1 | Covered |
| Australian Capital Territory | 1 | 1 | Covered |
| Northern Territory | 2 | 0 | Covered |

## New Zealand

Reviewed sources mentioning New Zealand in scope: 1. Published opportunities scoped NZ: 9 (all shared with AU scope; there is no NZ-only programme source yet).

## Accepted opportunities by type

| Type (kind) | Opportunities |
| --- | ---: |
| Founder programmes | 59 |
| Funding finders | 19 |
| Cloud credits | 12 |
| Business tools | 8 |
| Developer tools | 8 |
| AI model credits | 7 |
| GPU & inference | 7 |
| Data & analytics | 4 |

## Accepted opportunities by country scope

An opportunity counts once per country code in its scope list, so multi-country opportunities appear under each of their countries and the column sums above the opportunity total.

| Country code | Opportunities |
| --- | ---: |
| AU | 44 |
| UNKNOWN | 41 |
| IN | 10 |
| NZ | 9 |
| SG | 9 |
| GB | 6 |
| CA | 5 |
| US | 5 |
| WORLD | 4 |
| BR | 3 |
| FR | 2 |
| JP | 2 |
| KR | 1 |
| ZA | 1 |

## Reviewed source inventory and scan completeness

| Source | Scope | State | Last success | Consecutive failures |
| --- | --- | --- | --- | ---: |
| Google for Startups Asia Pacific accelerators (`google-apac`) | Asia Pacific | — | 2026-12-24 | 0 |
| Australian grants and programmes finder (`au-grants`) | Australia | — | 2026-12-24 | 0 |
| Startmate programmes and offerings (`startmate-offerings`) | Australia and New Zealand | — | 2026-12-24 | 0 |
| Energy Innovation Fund ACT (`act-energy-innovation-fund`) | Australia: Australian Capital Territory | Australian Capital Territory | 2026-12-24 | 0 |
| NSW Government grants and funding finder (`nsw-grants-finder`) | Australia: New South Wales | New South Wales | 2026-12-24 | 0 |
| Ignite Program NT (`ignite-nt`) | Australia: Northern Territory | Northern Territory | — | 24 |
| Ignite Program Guidelines (18 June 2026) (`ignite-nt-guidelines`) | Australia: Northern Territory | Northern Territory | — | 24 |
| Female Founders Co-Investment Fund QLD (`qld-female-founders`) | Australia: Queensland | Queensland | 2026-12-24 | 0 |
| Seed-Start Grant Program SA (`sa-seed-start`) | Australia: South Australia | South Australia | 2026-12-24 | 0 |
| Accelerating Trade Grant Program TAS (`tas-accelerating-trade`) | Australia: Tasmania | Tasmania | 2026-12-08 | 10 |
| Innovation Victoria accelerator programmes (`victoria-accelerators`) | Australia: Victoria | Victoria | 2026-12-24 | 0 |
| Innovation Victoria pre-accelerator programmes (`victoria-pre-accelerators`) | Australia: Victoria | Victoria | 2026-12-24 | 0 |
| Carbon Innovation Grants Program — Round 3 (`wa-carbon-innovation-grants-r3`) | Australia: Western Australia | Western Australia | 2026-12-24 | 0 |
| Carbon Innovation Grants Program Round 3 documents (updated 4 November 2026) (`wa-carbon-innovation-grants-r3-documents`) | Australia: Western Australia | Western Australia | 2026-12-24 | 0 |
| Canada NRC IRAP support (`canada-irap`) | Canada | — | — | 24 |
| Innovative Solutions Canada AI governance challenge (`canada-isc-ai-governance`) | Canada | — | — | 24 |
| Google for Startups programme directory (`google-directory`) | Global | — | 2026-12-24 | 0 |
| Startup India government schemes (`india-schemes`) | India | — | 2026-12-24 | 0 |
| Startup SG programmes (`singapore-sg`) | Singapore | — | 2026-12-24 | 0 |
| UK innovation funding finder (`uk-innovate`) | United Kingdom | — | 2026-12-24 | 0 |
| Pathways to Funding (`uk-pathways-funding`) | United Kingdom: Newcastle, Northumberland and North Tyneside | — | 2026-12-24 | 0 |
