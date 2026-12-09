# Company metadata review queue

Run saved evidence through the queue to track field coverage within an exact Startup Atlas inventory. Use the reviewed startup overlay and approved-seed CSV from one exact Git revision. Keep the resulting JSON and SQLite checkpoint alongside the saved inputs. This command works offline and writes only the specified local ledger.

```sh
python3 scripts/plan_company_profiles.py \
  --overlay data/startup-research.json --approved data/company-profile-seeds.csv \
  --revision "$ATLAS_REVISION" --limit 100 > "$ATLAS_BATCH_DIR/plan.json"

python3 scripts/review_company_metadata.py \
  --overlay data/startup-research.json --approved data/company-profile-seeds.csv \
  --revision "$ATLAS_REVISION" --batch "$ATLAS_BATCH_DIR/batch.json" \
  --ledger "$ATLAS_BATCH_DIR/coverage.sqlite" --limit 1
```

The saved batch has version `1`, the exact 40-character `revision`, `plan_id` from the planner, a UTC `as_of` timestamp in `YYYY-MM-DDTHH:MM:SSZ` form, a `reviewer` label, and `evidence` and `decisions` arrays. Each evidence entry has an `id`, the exact company `name` from its inventory, a `kind`, a relative JSON `path`, and the file's `sha256`. Include the original `source_url` when there is one. Keep acquisition details, source dates, predicates and excerpts in the original saved artifacts. The revision label describes the review inventory. The operator must take the overlay and graph inputs from that revision.

A batch containing a `published_readback` also supplies `identity_snapshot` with a relative graph JSON `path`, `sha256`, and `snapshot_kind` of `built` or `published`. Save the trusted graph at the same embedded `source_revision`, using the exact Pages artifact or a clean build with `ATLAS_SOURCE_REVISION`. The snapshot supplies the canonical startup ID. Its exact name and website must match the reviewed overlay. A different name or website in the hosted readback requires one cited official alias receipt, and the canonical ID still has to match. Ambiguous identities stay out of published coverage.

### Staging an unpublished company

A batch can also supply `candidate_inventory` with a relative JSON `path` and `sha256`. That file has `version: 1`, the same `revision`, and one to twenty `records`. Each record supplies a stable `candidate:` ID in `id`, the exact `name`, its reviewed official `website`, `identity_source`, UTC `reviewed_at`, and an `identity_note` explaining the match. Prefer an authoritative registry or equivalent primary evidence and keep the original saved review.

The batch uses an exact `identity_snapshot` for deduplication against the overlay and graph, including graph entries outside the overlay. Name and official-host collisions require review before staging. Staged companies support saved review, completed search and hold receipts. Their queue rows use `staged_unpublished` and their field counts use the separate `staged_candidates` cohort. Publishing and approving crawl seeds require their existing workflows.

### Evidence and decisions

| Evidence kind | Saved artifact |
| --- | --- |
| `company_profile_packet` | One ready company's saved crawler packet. The existing replay validates page scope and timestamps. Supported observations stage candidates and preserve references to the original packet. |
| `early_investment_manifest` | A manifest for the existing SEC and attributed-observation adapter with its original digest-bound captures. The startup ID must match the current hosted readback for that company. |

The offline Form D report preserves Item 13's optional `sales_amount_clarification` beside `offered` and `sold` (including for reviewed JSON excerpts). Read it before treating a total as new financing: it can describe previously issued instruments or other amounts already included. An absent note does not establish fresh proceeds. These inputs remain review-only; the adapter does not derive new cash, a named round, or a currency from a clarification.
| `published_readback` | The current hosted startup-tool response with both revisions matching the batch, including the exact startup and its relationships, related entities, funding rows and articles. Capture it separately from the graph identity snapshot. |
| `identity_alias` | One reviewed alternate name and website for the same canonical ID. Supply `version`, `name`, `revision`, `startup_id`, `alias_name`, `alias_website`, `source_url`, `retrieved_at`, and `support`. Use an official source that attests the names and any alternate website. |
| `publication_claim` | A typed receipt tying an interpreted hosted value to its exact field and cited subject. |
| `review` | Saved source-backed review, including conflicting observations, source attribution or specific reasons a field is inapplicable. |
| `search_log` | A typed, completed search receipt for the company and field. |
| `blocked_receipt` | Saved transport, source-access or permission hold and its reason. Keep image permissions and logo holds distinct from discovery. |

Each explicit decision has a company `name`, `dimension`, `disposition`, a list of same-company `evidence` IDs, and a bounded `note`. A `published` decision includes `public_path`, an array of exact object keys and zero-based list indices into the saved readback. For example, `["startup", "id"]` can substantiate identity and `["funding_rounds", 0]` can substantiate the presence of a sourced round. A published biography, founder role, headcount or round participant also needs one `publication_claim` for that same path and source. The receipt has `version: 1`, `revision`, `name`, `dimension`, `public_path`, `subject_id`, `source_url`, UTC `retrieved_at`, `support`, and a field-specific `value`.

- A founder biography cites the linked person-specific page, the founder ID, and `value` with `bio_url` and `title`. The support identifies that person from the page.
- A founder role cites the founder ID and `value.role` with the wording that attributes the role to the person in the exact public profile fact.
- A headcount cites the startup ID and `value` with the observed day `as_of`, `scope`, `measure` such as `people`, and the quantity `as_stated`, preserving qualifiers and ranges. The exact fact supports each part.
- A round participant cites the round ID, the name as stated and `lead` or `participant` as `value.name` and `value.role`. Quote the exact round's explicit participation clause. Unstructured notes about another transaction remain review evidence.

A `searched_unknown` decision cites a `search_log` with `version: 1`, `name`, `revision`, `dimension`, and one to twenty bounded `attempts`. Each attempt has the checked HTTPS `url`, the company-specific `query` or page inspection scope, UTC `retrieved_at`, `outcome: "no_supported_value"`, and `evidence` describing the accessed content and the gap. Record transport, access and rights failures using the appropriate hold receipt.

These checks bind reviewed receipts to the selected data and preserve the review provenance. They validate saved inputs offline. The reviewer supplies the archive and verifies its source context.

Automatic founder-role candidates require an exact founder and bio URL from the current readback. The same role and issuer affiliation must appear on the saved page's matching structured Person. When present in the capture, the Person identifier, page and canonical references must agree with the bio document. Affiliation identifiers must agree with the reviewed issuer site and explicit affiliation types must be Organization or Corporation. Local node fragments can qualify an already bound document. The collector's newsroom gate also applies during role replay.

Retained declarations of the same explicit Person or issuer identifier must have compatible names, URLs and types. Unreserved escapes in a node's fragment identify the same node as their literal characters. When a ProfilePage URL or identifier names the bio document, all supplied document references must agree and its retained `mainEntity` must identify that same Person. Unresolved or incompatible identifier evidence withholds the role candidate. The collector currently summarizes `mainEntityOfPage`. The corresponding `mainEntity` check applies when the archive already contains that field.

One source title may include former and advisory roles. Repeated copies of that title count once. Distinct titles on the same eligible saved founder page produce a `conflict` with the saved packet as evidence. An explicit review decision keeps its existing precedence. The replay leaves title chronology to the reviewer and depends on the references retained in the archive. Earlier checkpoints whose founder-role decisions change require a fresh ledger.

The queue lists dispositions per company and field, plus counts for the full supplied overlay and the approved-ready subset. Each field in each cohort has the cohort's company count as its denominator. The 19 fields cover company identity, aliases, description, sectors, geography, founding, news, milestones, dated headcount, founders, founder roles, bios, professional socials, portrait candidates, portrait rights, investors, rounds, round participants and early financing.

| Disposition | Meaning for this batch |
| --- | --- |
| `unsearched` | The checkpoint has no committed decision for this cell. |
| `candidate` | A saved observation can be reviewed. Candidate sources remain linked when a separate explicit decision is available for the same field. |
| `reviewed` | An explicit source-backed review has been recorded. |
| `published` | The indicated value was observed in the exact saved hosted revision. |
| `searched_unknown` | A saved bounded search did not yield a supported claim. |
| `conflict` | Exact saved observations disagree, or an explicit review records competing or unresolved claims. |
| `blocked` | A saved receipt explains the access or rights hold. |
| `not_applicable` | The saved review explains why the field does not apply. |

Resume with the same revision, input bytes and batch. Each invocation commits at most four companies, one by default. Approved-ready companies come first, followed by the rest of the overlay and the staged cohort, ordered by exact name within each. Company field decisions are committed together. `next_company` is the next uncommitted company with saved decisions in this batch. A changed bundle or revision takes a new ledger. Keep the prior ledger and input bundle for comparison. The queue requires a complete overlay of at most 100 entries and accepts at most 100 evidence files, 16 MiB of direct evidence bytes, an optional identity snapshot up to 8 MiB, and eight replay or financing manifests. The existing saved-source adapters also enforce their own limits.

### Combine completed and partial checkpoints

Read up to 20 saved bundles and their SQLite journals on one exact revision. The rollup revalidates the original evidence and reads the checkpoints without writing to them. It counts each company and field once within a cohort and leaves the receipt for each contributing observation.

```sh
python3 scripts/rollup_company_metadata.py \
  --overlay data/startup-research.json --approved data/company-profile-seeds.csv \
  --revision "$ATLAS_REVISION" \
  --batch "$ATLAS_BATCH_DIR/company-one/batch.json" "$ATLAS_BATCH_DIR/company-one/coverage.sqlite" \
  --batch "$ATLAS_BATCH_DIR/company-two/batch.json" "$ATLAS_BATCH_DIR/company-two/coverage.sqlite"
```

- Keep the exact overlay, seed file and graph snapshot bytes. Every bundle that uses a graph identity snapshot must use the same copy. Staged company IDs, names and official sites must agree across batches. A case-insensitive name collision or shared official host under different IDs requires identity review.
- An unchanged bundle and checkpoint contributes once. When saved copies of the checkpoint differ, the one with the largest complete set of committed decisions takes precedence. Its sequence and remaining companies tell the operator where to resume the original batch. Two different bundles that committed the same field at the same review time need reconciliation.
- For each field, reviewed, published, conflict and not applicable decisions take precedence over candidates. Candidate evidence takes precedence over a blocked or searched-unknown attempt. Within a group, the latest review wins. The ordered history keeps earlier decisions and later access failures. Pending or absent decisions remain unsearched unless another batch committed that field.
- A published decision is evidence of the indicated value at the revision in the report. Start a separate rollup after the revision changes. Revalidate prior excerpts and identity evidence against the new inputs and use a fresh exact-revision hosted readback for any published decisions. Retain previous observations in their original bundle and rollup.

A field disposition describes the cited observations. Later sources can reveal additional history, finer dates or conflicts. The external source denominator remains unknown after the batch finishes. A Form D can stage an early-financing candidate without creating a named round or investor relationship. Keep source-reported transaction scope and amendment lineage in the financing manifest. A portrait candidate leaves rights for the established image review. Source onboarding and enabled collection continue through the existing scoped collection runbook and review gates.

### Prioritise earlier financing from saved research

Add `--funding-review funding-sources.json` to the rollup command to plan a
targeted funding-history pass for up to four reviewed companies. This uses the
existing checkpoints and keeps their coverage dispositions. An unsearched early
history gets a search hint even when a later round has been reviewed. A financing
conflict gets a reconciliation task.

The input is a JSON object with `version: 1`, the exact rollup `revision` and
`plan_id`, and a `companies` array. Each entry names the exact `name` in the
rollup and has a `captures` array of up to 32 already saved observations, which
can be empty. Each observation has an HTTPS `url`, a bounded `excerpt`,
`retrieved_on` (YYYY-MM-DD), and `acquisition` of `page_excerpt`,
`reviewer_paraphrase` or `search_result`. Use explicitly sourced `dates` from a
saved page or its paraphrase, keyed by `published`, `announced` or `closed`, with year, month or day
precision. Keep an unknown date absent. The report retains distinct assertions
when it groups repeated URLs.

For a saved index entry explicitly presented as coverage, keep the index URL
as `url` and use `coverage_listing` with the exact linked HTTPS `article_url`.
Keep the displayed index date as optional `listed_on` inside that object,
using its given precision. Omit `dates` on this capture. The index entry
appears as review context even on the issuer's own website. Capture the
linked article separately with its own source dates and excerpt. The
review does not fetch the article or assign transaction dates to the listing.

Funding review uses the canonical inventory name. The manifest may include up
to four `former_names` references, each with the exact former `name` and its
`evidence_id`. A reference can expand searches or capture matching only with
independently pinned issuer evidence that binds both company names to the
committed identity review. The existing pin covers the exact archived Arkeus
rebrand batch, issuer URL and evidence digest.

The offline report lists other requests in `held_former_names` and continues the
canonical review. The saved identity and programme observations remain available
in their original bundle. The batch reviewer, role and name fields are
reviewer-supplied. The bundle digest checks file integrity. Independent issuer
evidence is still required before a new name can expand funding review. A lead
needs wording that ties the round to the company. Keep phrasing that leaves the
issuer or purpose unclear available for source review. Grants,
contracts, valuations and portfolio backing can be useful context. A mixed
release stays flagged for review and a snippet can only supply a lead.
An announced planned round stays prospective until completion is stated, and an
investment in another company is not attributed to the announcing issuer.
A distinct round alongside a grant remains a mixed financing lead; a seed-funding
grant remains context. The report retains observations for claim review. Check the original source for
event scope, amounts, stage, dates and investor attribution. Use the existing
source approval process before adding a suggested document to the crawl scope.

The University of Auckland's RossOps profile has an exact saved-excerpt
exception for fundraising context only. A reviewer first verified the
subject on that page. The collector requires the reviewed RossOps name
and issuer host, exact source URL, and matching saved text digest.
This does not infer the currency, stage, transaction count, close date or
participants, and does not authorize crawling or general pronoun resolution.

Loam Bio's October 2021 issuer release, reproduced by CEFC, is an
exact saved-excerpt exception for a historical seed lead. It requires the
reviewed Loam identity/host, the exact archive URL and matching text digest.
Search snippets, paraphrases, similarly named organisations and modified
excerpts do not qualify. The result is review-only: it does not add an alias,
authorize fetching that archive, or infer the seed's close date. Use the
contemporaneous June 2020 CEFC announcement as separate evidence.

Complete saved issuer excerpts that explicitly pair the new capital with the
expanded series total can carry `round_extension_amounts` in review context.
The roles are `new_capital` and `expanded_total` for the stated `series`.
An amount in parentheses beside that total can carry `alternate_total` when
each total has an explicit, distinct currency. US and USD denote the same
currency, as do AU and AUD. A repeated or missing currency leaves the excerpt
in review context with `ambiguous_extension_total` and no structured amount
roles. The values retain the reported units, currency notation and qualifiers.
A numbered fundraise needs the adjacent statement identifying
it as an extension for the same issuer and series. Keep ambiguous and
partial amounts in the original excerpt for review. These observations
create no round and compute no difference, conversion or closing date.

A saved issuer-page announcement of a new investor joining its existing
round can carry `existing_round_investor_update` alongside `backing_context`.
The complete statement names the issuer and describes its round as existing
or already having raised a nonzero amount. Recognized placeholders and labels
with conjunctions remain generic backing context, including a legal name with
a conjunction. The cue checks wording. The reviewer verifies investor identity
using the original excerpt and date observations.

An explicitly attributed receipt of strategic investment can carry
`strategic_investment` in the existing review signals. A separately stated
annual recurring revenue milestone carries `annual_recurring_revenue`.
Both stay as review context, even when one announcement uses a shared subject.
The original excerpt preserves the backer and the scope of the revenue figure.
Use the source's publication date for `published`. A funding round, amount
or investor role needs separate evidence tying it to the investment.

In saved CHIPS and Science Act excerpts, `public_support_letter_of_intent`
marks a named recipient's planned funding within a contiguous Commerce cohort
excerpt or an explicit statement that the recipient signed or secured a letter
of intent from Commerce for the CHIPS programme. Questions interrupt the cohort
sequence, and intervening prose requires manual association. A later issuer
mention can corroborate the same letter. Keep both source observations for
review of their shared event. `public_support_signed_award` marks directly
attributed, asserted Commerce signing language with an explicit upper limit.
These signals accompany `grant_or_public_support` in the existing review output. Keep the
recipient words and amount qualifiers in the source excerpt. Use `published`
when the release date includes a supported year. A later signed observation
can be reviewed alongside the earlier plan. Both remain source observations
and carry no payment date, disbursement total or private-round amount.

### Historical investor-memo fields

The [Antler memo on Unseen](https://www.startupdaily.net/partner-content/antler-australia/antler-investor-memo-series-unseen-is-making-sophisticated-data-intelligence-accessible-in-real-estate/) links the company header to Unseen’s official website and records its pre-seed backing in a separate field. A saved page excerpt can record the heading and field value separated by ` | ` (join adjacent HTML text runs without adding a space inside a word). The exact URL, reviewed company name, issuer host and field wording must match. This is review-only backing context, not a new round lead or an inferred close date, cheque size, instrument or lead-investor role. The memo’s prospective seed and its separate Arealytics fundraising reference do not qualify. This rule neither adds a fetch target nor starts a live crawl.

### An issuer's first-person round and lifetime total

A saved excerpt can retain a first-person round and an explicitly separate
company-wide total as a mixed financing lead when its exact issuer URL
uniquely cites an already-reviewed matching stage. The retained passage
needs the asserted round, the adjacent lead-investor sentence and an
explicit capital-raised total. Search and paraphrase results cannot use this
binding. An edited URL, competing issuer or round citation, incomplete
passage, stage mismatch or appended correction prevents this route.
The review output does not assign terms, currency, date or a new round.

In an offline replay of [CodeRabbit's Series B announcement](https://www.coderabbit.ai/blog/coderabbit-series-b-60-million-quality-gates-for-code-reviews),
the three adjacent sentences previously yielded no match. They now yield
one mixed lead: the named round and the lifetime total stay distinct.
This does not reconcile the SEC filing's scope or give the dollar amounts
an inferred currency.
