# Startup Atlas agent runbook

## Establish current state

1. Inspect main, open PRs, the latest Pages run and the active hourly iteration before starting; do not overwrite concurrent work.
2. Use the Startup Atlas HTTP MCP connection status tool. If connected, search before adding and use validate → add for a source-backed opportunity. Add creates a **draft PR**, not a deployment; check its exact diff and CI before any merge.
3. The deployed private MCP and the public Pages site are separate deployments. Confirm the Site version and live tool discovery; a merge to GitHub alone does not update the MCP.

## Collector and research

The crawler uses curated sources and approved partner websites. The owner requested no robots.txt requests. The shared URL normalizer rejects robots.txt path segments before DNS or HTTP, including percent-encoded paths and redirect destinations. This is a source-access prohibition, not robots-rule parsing; no robots content is fetched or inspected. Keep HTTPS/approved-host checks, global address validation, response limits, rate limits and 429 stop behavior. Do not defeat browser challenges, authentication or network access controls.

Before starting a crawl, record it as described in [the crawl coordination contract](CRAWL-COORDINATION.md): run ID, mode, sources, base revision and where the artifact will land. The registry is advisory only — a claim does not authorise fetching a source and never overrides a transport guard. Do not base a PR on a stale checkout: rebase to current main and re-check open PRs and the Pages run before raising anything.

### Coordinated crawl workflow (worked example)

Use the read-only registry tools (`atlas_list_crawl_runs`, `atlas_get_crawl_run`, `atlas_get_crawl_claims`) through the local stdio MCP or the deployed MCP before, during and after every crawl, and `atlas_crawl_status` for live progress while a crawl is running (it reads the crawl-progress record the crawl itself publishes, not the registry):

1. **Check for live claims first.** Query `atlas_get_crawl_claims` for the sources you plan to crawl. A live claim means another worker owns that source until its lease expires — do not start on it. A stale claim (expired lease, run still `running`) must be recovered explicitly, with the evidence recorded, before the source is re-claimed.
2. **Record the run before it starts.** Append a record to `data/crawl-runs.json` through the normal branch/review workflow (until claim tools exist, there is no MCP write for this): `run_id` (`crawl-<YYYYMMDD>-<mode>-<nn>`), `mode`, `scope.source_ids`, the seed file's SHA-256, the 40-character main commit the run is based on as `catalogue_revision`, `claimed_by`, `claimed_at`, a 30-minute `lease_expires_at` for a partners run, and `status: claimed`. Also record where the artifact will land.
3. **Run the crawl.** Locally (`npm run crawl -- partners --follow 0`) or via the manual Partner research crawl workflow dispatch, which uploads `research/crawl/` as a `partner-crawl-review` artifact retained 14 days.
4. **Record the outcome.** Update the same record: `status` (`completed` / `failed`), `finished_at`, `outcome` counts, `snapshot_sha256` of the crawl snapshot, and `artifact_url`. The snapshot itself stays gitignored (or in the Actions artifact); only its digest is committed. The run stays `review_status: unreviewed` until a human has read its candidates.
5. **Review, then publish with the run ID.** Validate candidates (`atlas_validate_opportunity` / `atlas_validate_partner`), then add/propose through the normal path, referencing the `run_id` in the proposal so the published entry traces back to the crawl that found it. After the publishing PR merges, update the run record to `review_status: published` with `published_pr` set.

Worked example: the 20 Nov 2026 partners run `crawl-20261120-partners-01` (5 sources, 0 fetched, DNS-blocked) is the first registry entry. A follow-on partners run would first check `atlas_get_crawl_claims` (that run's lease has long expired, so its sources are free), record `crawl-20261121-partners-01` with the current main revision and the five partner source IDs, dispatch the Partner research crawl workflow, then record the outcome and artifact URL before any candidate is reviewed.

As of 21 Nov 2026, `crawl-20261121-partners-03` (4,705 candidates) is partly reviewed: all 30 partner-update candidates and all 160 news + programs candidates are resolved; 1,564 partner candidates remain, of which 70 are already in `data/partner-leads.json`, 19 are already reviewed, and 1,494 are new names. Logos (312) and profiles (2,639) from the same run are still unreviewed.

### Local MCP write loop (validate → upsert)

The local stdio MCP can be driven directly over JSON-RPC (`node backend/mcp/server.mjs --repo <checkout> --write`, then `initialize` and `tools/call`): proven 21 Nov 2026 when `a16z` was validated and upserted in the agent's own loop and published as PR #320, rendering live on the site.

- `atlas_upsert_partner` requires the name to already be in `data/partner-leads.json`. Validate returns `NOT_FOUND` ("resolve and add the lead through the research workflow first") for any other name — new crawl candidates must become leads before the MCP will write them.
- The snapshot revision is computed from the checkout's data files. Sync the checkout's data files from remote main before validating, or the revision and merge base go stale (remote main had gained Lyra Capital and Y Combinator after the local base on 21 Nov 2026).
- For reviewed data that changes the public graph, run `npm run data:generate` and commit the changed generated graph snapshots with their inputs. Pages rebuilds them, but the independent corpus publisher consumes the committed graph. Check committed-versus-built coverage before pushing; see the preflight and CI gate below.

Run `npm run crawl -- partners --follow 0` to discover directory leads and `npm run crawl -- logos --approved data/partner-logo-seeds.csv --partners-only --follow 0 --logo-limit 3` to stage candidates. Approved websites can omit a Wikidata ID for crawling; identity import still requires one. Allow additional CDN hosts only when independently identified on the official organisation page. Candidate order prioritises structured/metadata logos and header logos over favicons, so the limit fetches the real logo first. For headshots, run `npm run crawl -- portraits --approved data/company-profile-seeds.csv --follow 2`: it runs the company-profiles crawl and then fetches portrait bytes for professional-bio headshot candidates under the same host rules. Publication of any captured logo or portrait goes through the reviewed asset pipeline in `docs/MCP-ASSETS.md` (`atlas_assets.py` review gate → `scripts/publish_asset.py`); unreviewed captures never enter Git.

### Company homepage social icons

The Eucalyptus homepage has empty social anchors with explicit
`social-item linkedin` and `social-item instagram` class tokens. Company
homepage extraction recognizes these tags in navigation or a footer when the
HTTPS destination has the corresponding company/profile shape. It returns
review-only social leads, not organization claims or founder associations.
Resource hints, hidden markup, personal LinkedIn paths and mismatched hosts
do not earn a lead through this rule. The transport does not visit the
social sites. A product account is not automatically a company account.

Go1's [homepage footer](https://www.go1.com/) has two SVG-only anchors
with no accessible label and no platform-specific class. [Saved company-profile
run 60](https://github.com/castlemilk/startup-atlas/actions/runs/47425254323)
recorded three successful pages but zero Go1 social observations. A separate
homepage read on 4 December 2026 reproduced the two missing footer
observations; it was not the raw HTML of run 60. The exact homepage/footer
rule admits only the two observed URLs and never follows them. The offline
replay preserved already-labelled anchors and excluded near matches,
non-footer placements, other pages and hidden markup. This is pending
source evidence, not an account verification or a change to published data.

### Separating Covariant's announced financing and lifetime totals

Saved excerpts from lead investors and issuer-authored press releases
recover the 2017 seed lead and explicitly distinguish the new Series B and
Series C financing from lifetime totals in the same sentences. The 2023
Series C extension stays review context so it cannot be mistaken for the
initial 2021 Series C or a new series. Separately captured cumulative clauses
and labelled corrections stay review context. The exact company, website,
source URL and passage must match; search snippets, paraphrases and changed
figures do not qualify. No currency, event date, financing record or new
crawl authority is derived.

### Keeping JigSpace founder interview financing in review

The [Qantas founder interview](https://www.qantas.com/travelinsider/en/business/jigspace)
describes early Boost backing and later fundraising after the 2017 keynote
in one HTML paragraph. The saved excerpt was unmatched. Its exact digest,
publisher URL and JigSpace identity now qualify it as historical review context
only. The account does not establish a new, distinct round, an amount, a
currency or an announcement date. The nearby first-customer payment is
commercial revenue and stays out of financing. The separately replayed
Rampersand Series A announcement still queues as a round lead.

### Separating BrightAI's wire announcements and funding total

The saved [seed release](https://www.webwire.com/ViewPressRel.asp?aId=329903)
and [Series A release](https://www.webwire.com/ViewPressRel.asp?aId=341426)
use different wording for newly raised and historical capital. A replay of
the bounded issuer-authored wire passages now identifies the seed and current
Series A for review. The earlier seed reference in the Series A release and
the reported lifetime total are context, never another financing event. A
labelled correction following an exact bound passage is held for review.

This only operates on the reviewed wire URLs and exact normalized excerpts
for BrightAI. A search result, paraphrase, alternate URL, different issuer,
or substituted amount cannot inherit the review. No currency, normalized
amount, closing date or new funding record is generated.

### Keeping Circeus's Series B and its extension total separate

On saved primary pages, the [February release](https://www.circeus.com/blogs/acquire/series-b-2025)
reports new capital; the [September update](https://www.circeus.com/blogs/acquire/series-b-extension)
reports a cumulative total comprising equity and strategic financing. The former
returned unmatched or backing context; the latter returned unmatched. Exact
issuer-page passages now surface as a round lead and non-additive extension
context respectively. This does not infer currency, transaction dates, an
incremental amount, or a second equity event. Search snippets, changed text,
and unbound copies do not inherit this review. Separately saved older mixed
financing and the EBRD disclosure remain unchanged by this fix.

### Accelerator alumni financing evidence

[Startmate’s October 2022 update](https://www.startmate.com/writing/october-2022-monthly-update)
uses Amber Electric’s cohort shorthand and reports a raise from other
investors. The exact saved excerpt is now retained as financing **context**
for the reviewed Amber Electric identity and website. A nearby alumni
announcement, a search snippet, a paraphrase or altered wording cannot
inherit that match. This does not name the accelerator as a participant,
infer a currency or create a second event for the reviewed Series B extension.

[Moonshot's 2018 Hyperdrive report](https://moonshotspace.co/2018/10/mission-accomplished-hyperdrive-cohort-1/)
puts JigSpace's cohort heading and the per-company SAFE in separate text
blocks. A replay can keep the terms as context only when both exact saved
page excerpts come from that source and retrieval day for the reviewed
JigSpace identity. Other cohort members, broader snippets, and a terms
excerpt alone do not match. No source is seeded or fetched by the rule.
The report does not establish a distinct event from Rampersand's 2018
backing, the legal investor, or a closing date.

### Cumulative funding milestones with an included injection

The [Bioptimus issuer announcement](https://www.bioptimus.com/news/bioptimus-hits-76m-funding)
leads with a $76 million milestone, followed immediately by a $41 million
injection included in that total. An offline replay of the issuer's saved
opening previously returned unmatched. The funding evidence review now
retains the two statements as context when the named issuer and saved page
host agree and the wording is affirmative. Search results, paraphrases,
unrelated intervening statements, and conditional wording do not qualify.
This path does not extract dates, currency or amounts and does not propose a
new round; confirm the stage and financial terms independently.

### Issuer homepage funding retrospectives

The [Capi Money homepage](https://capimoney.com/) refers to its 2025
financing using a shorter brand than the catalogue name. An offline replay
of the exact saved sentence and its enclosing visible paragraph now retains
this as review context rather than an unmatched excerpt. The exact source,
issuer host, catalogue identity and wording must all match; the rule grants
no alias elsewhere. Search results, paraphrases and modified assertions do
not qualify. This does not propose another round, assign currency, or turn a
retrospective month into an announcement date. No new destinations are fetched.

### Issuer final-tranche evidence

The [Caristo issuer release](https://www.caristo.com/caristo-diagnostics-completes-series-a-financing/)
describes additional financing that concluded a Series A, not the size of
the whole Series A. Offline parsing of the exact page's visible opening,
its first sentence, and the incremental clause previously returned
unmatched. The saved-evidence reviewer now retains these three excerpts
as context only when the exact issuer URL, host and canonical company
agree. They are three excerpts from one document, not three events.
The rule cannot turn the foreign-currency equivalent into another amount,
assign dates, or create a new round. It grants no crawler source approval
and does not start a crawl.

### Issuer financing targets exceeded

The [Cartherics issuer announcement](https://cartherics.com/cartherics-raises-over-15-million-in-oversubscribed-private-financing-round-to-advance-cell-therapy-programs/)
describes a completed financing that exceeded a target, not a priced round
total. Offline replay recovered four exact saved observations from the same
document: the title, opening paragraph, combined excerpt and lower-bound
clause. They are review context, not separate rounds. The rule admits only
the pinned issuer URL, host, canonical identity and normalized saved wording.
It adds no normalized amounts, currencies or dates, and no crawl permissions.

### Investor reports that an extension completed an existing round

The [SOSV recap of Carv's Series A extension](https://sosv.com/carv-is-the-fitbit-for-your-ski-boot/)
reports the extension, with earlier investments and cumulative funding as
separate context. Offline replay recovered one previously unmatched saved
excerpt from that page. Retain it only as review context for the exact
Carv identity, issuer host, investor URL and excerpt. It creates no round,
date, amount or currency, grants no crawl permission, and does not alter
the already reviewed Carv profile. Twelve controls retain their prior
classification, including a direct issuer Series A announcement.

### Issuer founder social cards

A company-profile crawl can now emit `founder-social-card` review leads when
an approved issuer page is self-canonical and links an exact existing founder
name and explicit founder role to a LinkedIn profile. Duplicate responsive
cards collapse; conflicting profile references for a name or conflicting names
for a profile are withheld. The recorded URL is evidence from the issuer,
not an independently verified profile. No destination request, identity merge,
or publication is performed. Older artifacts can lack these observations.

The offline metadata review accepts such a lead for the founder_socials
candidate cell only when the exact record can be rebuilt from a unique
successful saved page and the name uniquely matches both the pinned startup
roster and a published founder relationship. A separate founder bio URL is
not required. The saved role label, profile URL, source, timestamp and
unfetched status must match; mismatches do not earn candidate credit. This
does not advance founder-role, bio, portrait or published-social coverage.

### Partner landing selection

Within the same follow budget and eligible same-host links, direct root team
and portfolio routes outrank loose label/path matches. Saved profile crawl
45169210509 linked Main Sequence's theme page before its people index and
Rampersand's founders' portal before its portfolio. Replaying the saved
homepages changes those two destinations and leaves the other 28 selections
unchanged. These are link choices only: the replay did not fetch the newly
selected pages or establish new people, companies, or assets. Where no
direct index is observed, the first eligible fallback is preserved.

On the exact Side Stage Ventures homepage, a visible name under a Team
heading can corroborate a same-host profile path whose anchor is only
“Dummy Link.” A numeric slug suffix is accepted only if one unambiguous
path matches that visible name. Run 45169210509 yields eight unreviewed
person leads and no additional image evidence; the nine social observations
are unchanged. The observed “Thought Leadership” report is not a team
index. No person-profile destination was fetched in the replay, and no
name, role, relationship or image was promoted to published data.

### Visible source link evidence

The visible HTML parser keeps script and style text out of headings, link labels and contextual excerpts. Structured JSON-LD remains a separate evidence stream. For a link with no visible label, the existing accessible label fallback still applies. This protects the review context, not the truth of a link, programme or amount. In the 22 November newsroom review, an Airwallex card's customer-savings headline appeared alongside CSS in the saved link label. The saved artifact contains extracted evidence, not original DOM bytes; offline regression fixtures reproduce that pattern without treating the card as funding or rerunning a crawl.

### Aidoc publication-date evidence

Aidoc's exact approved newsroom sometimes publishes the date as
`WebPage.datePublished` instead of `NewsArticle.datePublished`. Two saved
news crawls ([2 December](https://github.com/castlemilk/startup-atlas/actions/runs/46850370801)
and [3 December](https://github.com/castlemilk/startup-atlas/actions/runs/47202935179))
fetched the Series E press release but recorded no publication hint. The
matching newsroom card corroborates 29 April 2026. The same-host, direct
news article must match its request, canonical URL, Open Graph article URL and
the bound structured page. Conflicting assertions withhold the date. No use
is made of modification time, crawl time or a date in link text. Replaying
both digest-matched snapshots changes only that existing review candidate in
each snapshot (144 other candidate date outcomes unchanged). A hint is not a
transaction close or approval, and this rule does not fetch additional URLs.

### Aiven visible press-room dates

When the exact Aiven press article has no standard date markup, the crawler
cross-checks its display date next to the matching H1 with the exact
same-URL card in Aiven's press listing. Redirects, canonical mismatches,
ambiguous headings and invalid dates do not qualify; disagreeing valid
assertions withhold the date for review. This is article metadata, not a
financing date. The 28 September 2021 press-room page is separate from
Aiven's original 23 March Series C announcement.

Offline replay of saved run `crawl-20261205-news-61` (SHA-256
`f29708a2cf1724f4e88010ff65894c8543cd9f458995ab735d3afe07f17c3758`)
recovers two page dates, leaves 109 other candidates unchanged and produces
an identical persisted funding review queue. No requests or publication are
added by the rule.

### Headquarters with a named region

For an exact city, region, country HQ fact, the structured backfill uses
the city when the region-country pair has been reviewed. It does not
promote the region to city or pick one of multiple headquarters. In an
offline replay of 104 published HQ facts with stored scalars ignored,
seven parsed cities now match their reviewed scalars (including Sydney,
San Francisco and Lyon); the other 97 parsed results were unchanged.
This repair affects future backfills. It does not reclassify an existing
company or rewrite an existing structured location.

### Cardless Series announcements dated only on the listing

An exact, self-canonical Cardless blog index and its direct Series article
can supply a publication-date hint when the card links to that exact URL
and its title, Series stage and visible “Announcement · Mon D, YYYY” date
match the article's sole H1 and browser title. No separate requests. A
different article metadata date produces a conflict, not a guessed winner.
Unrelated product news and broken or partial bindings are excluded.

In offline replay of [crawl 60](https://github.com/castlemilk/startup-atlas/actions/runs/47425254323)
and [crawl 61](https://github.com/castlemilk/startup-atlas/actions/runs/47569116067),
one candidate in each snapshot gains the same 2025-09-22 hint (110 and
111 candidates respectively); all other candidate fields and all funding
and valuation drafts are unchanged. This rule does not infer a round date,
body amount or currency. The reviewed Series C is already recorded; its
candidate remains review-required and flagged as already recorded.

### Currency normalisation

Every amount mention the crawler captures carries a `normalised` record (see `docs/CURRENCY.md`): the original figure and currency, its USD conversion, the FX rate, rate date and rate source. USD is the standard reporting currency. Live rates come from Frankfurter when the network is available; otherwise the committed table `data/fx-rates.json` (dated 2026-11-21) is used, so offline runs still convert. A bare `$` with no known HQ country is `ambiguous` and is left unconverted — never guessed. When drafting a reviewed description, keep the original figure with the USD equivalent in parentheses and attach the structured `amounts` array from `python3 scripts/currency.py "<mention>" --country <HQ>`.

A page can contain portfolio companies' logos. Header/home-link placement and structured metadata help rank candidates but never prove identity. Check the actual asset and its attribution/terms before publishing. The collector stages opaque files; it does not automatically publish them. Avoid silently merging a provider's partner list into an unrelated screenshot index. Record source URL, review date, relationship and eligibility separately.

The manually triggered **Partner research crawl** GitHub Actions workflow can run the existing bounded collector and retain review artifacts for 14 days. Check each source's status and candidate disposition; a successful job does not imply a successful download or an approved logo. Never add a workflow that runs a live crawl on every PR.

The workflow also produces `partner-update-candidates.json` from the approved-site snapshot. Each description is unreviewed page metadata, not a factual determination. Confirm the exact organisation and current source, edit the text if needed, and add `reviewed_at` in YYYY-MM-DD form. For an existing lead, use HTTP MCP `atlas_validate_partner`, inspect the previous record and fresh revision, then `atlas_propose_partner` to open a draft PR. Review its diff and CI; only the merged and deployed data appears in the partner index. Never replay an unconfirmed write: inspect the branch/PR first.

The source implementation uses stable partner/startup proposal branches independent of the validation revision and JSON object key order. Retrying a matching proposal only returns a receipt after verifying its one-file diff, complete file content, single-parent history, ancestry and exact PR head. An existing branch without a confirmed PR, a missing branch with an existing PR, or any unverified change stops for manual inspection; it never completes an uncertain partial proposal. New proposals still require a fresh main revision. Confirm these capabilities are deployed before relying on them.

### Site and logo extraction needs HTML

The site collector fetches HTML without conditional headers even when the source-state record has an ETag or Last-Modified. That record stores validators, not a reusable page body. Skipping the body would lose follow links and logo candidates even when the source was unchanged. An unsolicited HTTP 304 is a skipped page, not a successful empty extraction; it is not retried. Existing sampling, limits, approved hosts and rate-limit stops still apply.

In the offline Run 51 replay, a reconstructed Startmate homepage with the captured structured-logo URL and a simulated conditional 304 lost the accelerator follow page and the one logo candidate. With a body, both are recovered and the staged bytes match the saved capture (SHA-256 `d576344e8a4ce98e012652f96dbd10a7957c1729fd1952f02b3eebe644c484ed`). The [Run 51 artifact](https://github.com/castlemilk/startup-atlas/actions/runs/46189821927/artifacts/15280969580) is retained temporarily. This does not establish a live Startmate 304, review or publish a logo, or activate a new crawl.

### Programme discovery provenance

`programs` emits unreviewed **source observations**, not a count of unique programmes. A repeated programme link on one source page is deduplicated, while observations from another registry source or final page keep their own `source_id`, `source_url`, `source_scope` and `checked_at`. The review CSV retains the same attribution and leaves approval blank. `source_scope` describes the directory, not applicant eligibility; a shared operator or domain does not establish that two programme names are the same offering.

The Western Australian Carbon Innovation Grants landing page describes one grant, not a broad registry. Its programme candidate rows require a same-host link explicitly naming the grant in the link label or final path segment. The scope applies only to that landing page. Rotating recommendations and supporting references stay in raw page observations; the separately scoped documents page and other directories are unchanged. See the saved runs 45160671561 and 45169210509 for the review fixture.

The federal listing for the Queensland Female Founders Co-Investment Fund is also one programme. On that exact listing, only the observed application handoff to the named fund on the Queensland Government site enters the review queue. The general federal grants, tax and registration navigation stays in raw evidence. The broad federal grants directory is unaffected. Saved runs 45160671561 and 45169210509 each retain the application lead and exclude seven navigation links. This does not follow the application link or verify current intake.

The observed Google for Startups Asia Pacific listing keeps same-host regional accelerator detail links, not its global index, cloud credits, alumni, social or other navigation. The global programme directory is unaffected. On saved runs 45160671561 and 45169210509 all six regional cards remain and eight generic links leave the review queue; raw observations are unchanged. The rule is limited to the observed regional listing route and does not assert eligibility or follow detail links.

The saved Startup India schemes listing also exposed portal navigation as candidate schemes. The exact page now excludes its observed same-host utility paths and the four observed generic section jumps from the review queue, preserving the raw evidence and leaving other sources unchanged. Runs 45160671561 and 45169210509 each retained 51 of 71 observations, including the Seed Fund, Credit Guarantee and Fund of Funds references. The rest are unreviewed leads, not a complete roster of active schemes.

On the exact Startmate offerings listing, the same-site Founders audience and Refer a Founder links are navigation and referral, not offerings. Both saved runs (45160671561 and 45169210509) keep the Accelerator and Student Founder Bootcamp observations and preserve the excluded links in raw page evidence. Other named cards, including Open House and First Believers, have no destination in these retained link observations; the replay does not infer their links, follow any destination, verify intake or establish a complete offerings list.

Read `coverage` before interpreting an empty candidate list. `pages_attempted` counts unique requested URLs using the collector's cache key, not HTTP exchanges across redirects. `page_observations` includes cached pages reused by another source, with reuse explicit globally and per source. Fetch states distinguish all-success, partial and total failure; successful text with no matches may still need parser review. Observed, returned and omitted candidate counts expose the 1,000-observation output limit globally and per source. A truncated batch is not a complete programme inventory.

The [17 November bounded research packet](../research/programmes/2026-11-17/README.md) records an actual four-source DNS failure, an offline replay of those saved outcomes, and separately acquired primary-source research. A readable web-tool excerpt does not turn a failed direct crawl into a successful download. Keep research claims and pending identity/terms checks outside the published catalogue until reviewed through the normal proposal path.

### Wikidata metadata outcomes

In `discover`, a row's `status` describes the **name search**, not whether entity metadata was retrieved. Each candidate separately records `metadata_fetch.status`, the exact API request `source`, and `checked_at`; failures also retain a `reason`. The candidate's human-readable Wikidata source and any directory provenance are preserved. `checked_at` is a retrieval check, not an identity or factual review date.

| Metadata status | Meaning | `properties` |
| --- | --- | --- |
| `ok` | The requested entity supplied usable claims. Explicit empty claim maps, including the legacy API's empty-array representation, are valid. | Extracted supported values, or `{}` when none were extracted. |
| `failed` | The request, HTTP response, JSON/API response or entity-batch envelope failed. | Absent; metadata remains unknown. |
| `unavailable` | A successful batch omitted the QID, marked it missing, returned a conflicting entity ID or supplied unusable claims. The reason distinguishes these cases. | Absent; metadata remains unknown. |

The review CSV includes `metadata_status`, `metadata_checked_at`, `metadata_source` and `metadata_reason`, alongside the existing source fields and blank approval column. A blank metadata status in an older export does not establish success. Even `ok` with empty properties means only that this bounded extraction found no supported values; it does not prove that the organisation lacks a founder, website or location. Wikidata candidates still require identity and primary-source review before publication. The [Wikibase Action API documentation](https://www.mediawiki.org/wiki/Wikibase/API) describes the legacy empty-map representation and unsuccessful API responses.

Read `metadata_coverage` independently of the search rows. It counts unique requested QIDs and their final successful, failed and unavailable outcomes. Repeated candidate references reuse the same per-QID outcome, including failures and provenance, within one discovery run. `api_operations` counts `wbgetentities` client calls, including failed oversized parent batches before bounded splitting and calls rejected by the transport after a rate limit; it is not a count of HTTP exchanges or name searches. A partially recovered batch retains its successful entities. JSON and CSV are saved before the CLI returns: all requested metadata failing or unavailable returns exit 1, while any successful entity (including valid empty claims) returns exit 0 with explicit coverage. Successful searches with no matches require no metadata request and return exit 0; total search failure still returns exit 1. Partial output is never proof of complete collection.

## Private MCP and GitHub OAuth

The Site uses Sites identity at the MCP boundary and a separate, repository-scoped GitHub App OAuth connection. Use `atlas_get_connection`, then read/search tools to confirm real access. The repository implements hosted partner update proposals; confirm the deployed Site version and live tool discovery before claiming the tools are available. Local stdio also provides reviewed partner metadata updates.

### Hosted MCP on DeepHost

The HTTP MCP is also hosted at `https://gamma-systems-pty-ltd-startup-atlas-mcp.apps.deephost.benebsworth.com`. The DeepHost app `startup-atlas-mcp` deploys from `main`; the old `mcp/http-google-oauth` branch no longer exists on the remote, so there is no side branch to keep available when merging source changes. The app is write-enabled, not read-only: live `/health` reports `writeEnabled: true` and `githubIssuesConfigured: true`, so allow-listed accounts can write through it (issue filing, proposals). Trust `/health` over any document for tool counts: `/mcp` serves 18 tools, and the admin tool count is whatever `adminTools` reports — the live release can lag the code on `main` until a redeploy.

- Google OAuth is configured with `ATLAS_GOOGLE_*` environment variables, not `GOOGLE_*`: the DeepHost runtime strips every `GOOGLE_`-prefixed variable from handler workers, so the server reads `ATLAS_GOOGLE_CLIENT_ID` / `ATLAS_GOOGLE_CLIENT_SECRET` first (with `GOOGLE_*` as a local fallback).
- DeepHost imports the root `server.js` as its Node request handler. See [HTTP MCP setup and verification](MCP-HTTP.md).
- End-to-end OAuth test passed 21 Nov 2026 on a phone: dynamic client registration, Google sign-in + consent as the allowed account, token issue (Bearer, 3600s, refresh token), MCP `initialize` answering `startup-atlas 1.0.0` / protocol `2025-03-26`, and `tools/list` returning the then-current tool set (16 at the time; `/mcp` serves 18 tools as of 26 Nov 2026 — check `/health` for the live count).
- Known findings: the app's 10-minute login session can expire during a slow consent step (the callback then returns "Unknown or expired login session" — retry from `/oauth/authorize`); `tools/list` needs the `Mcp-Session-Id` header from `initialize` (standard streamable-HTTP sessions); `/oauth/register` has no CORS support, so a browser-based client cannot register cross-origin (native MCP clients are unaffected).

Cloudflare Workers rejects `redirect: 'error'` for fetch. Use `redirect: 'manual'` and reject non-success responses; never forward credentials across redirects. Workers' native fetch needs its global receiver; use the existing `globalThis.fetch.bind(globalThis)` defaults. Node-only mocks can miss both issues. Preserve the workerd and receiver-checking tests, single-use OAuth state, encrypted storage, token-specific revocation and uncertain-write handling.

A `CONNECT_GITHUB` error can mean several different things. Check the exact code path and sanitized Site logs; do not expose or repeat callback URLs, authorization codes, credentials or token request bodies. An unconfirmed token exchange may have succeeded remotely: never replay its one-time code or a possibly rotated refresh token. Start a fresh authorization only when needed.

## Deployment and environment

The public site deploys through the repository's Pages workflow. The private MCP Site must be published through its own source/version flow and remains owner-private. Confirm the live version, test MCP connection and search, and keep OAuth/permissions and D1 bindings intact.

Local sandbox DNS can fail even when GitHub and web connectors work. Do not claim a local crawl succeeded from connector access, bypass network controls, expose short-lived credentials, deploy an old Site version as if it included new code, or send source credentials to a third party. If the Site source host is unavailable, finish independent work, report the exact blocker, and resume publication from an authorized network-enabled environment. The connector and hosted MCP may each have independent GitHub authorizations.

### Startmate portfolio company cards

The profiles collector already reads Startmate's approved portfolio index. On that exact host and index, the review name for a company detail link comes from its same-link `h3` with the `company-name` field, not from the URL slug or from flattened card text that includes descriptions and cohort tags. Repeated filter links cannot supply a name on their own, and conflicting marked names for the same URL are withheld. Results are capped at the existing 100 leads per page. They are reviewable company leads, not verified rounds, investment relationships or programme status. This does not follow company detail links or add any request scope.

On the approved USV portfolio index, only a marked same-host company card can supply a name from a logo alt label or fallback heading. This includes the index’s explicitly paired streamed HTML segment, without executing JavaScript; other hidden content is not name evidence. The separate card text is retained as context, never interpreted as the verified name, round date or investment. Missing, stage-only and conflicting labels are withheld. The page's `unresolved_name_within_retained_links` and its measured-page denominator in the batch separate known URLs with insufficient name evidence from names omitted by the existing cap. Older flattened captures cannot recover labels without the original HTML. No logo, image or company detail request is added.

Profile reports record the number of eligible names within the already retained, at-most-500 links per successful team or portfolio page, how many of those are returned and how many the 100-lead cap omitted. See `profile_lead_coverage` per page and `coverage.profile_leads_by_kind` for the batch. A profile-link window at its limit can hide further names, and missing or failed page kinds are not counted as zero. These are counts of unreviewed source observations, not of unique companies across pages or of all companies from a source.

## Tests

Use `npm test`, `npm run test:mcp`, `npm --prefix backend/hosted test` and the relevant builds as appropriate. Hosted OAuth has Workers-compatible verification, not solely mocks: `backend/hosted/tests/workerd-gate.test.mjs` runs inside the hosted suite and executes the real esbuild bundle of the worker under workerd (Miniflare), with a real D1 database and the worker's default bound fetcher talking to a stubbed GitHub API through workerd's outbound-service hook — covering the OAuth start/callback flow, an MCP partner search and token revocation, plus a control probe asserting workerd's fetch semantics (wrong-receiver `Illegal invocation`, `redirect: 'error'` rejected). The gate skips with a stated reason only when the workerd runtime itself is unavailable (Miniflare or its platform binary missing); a worker failure under workerd fails the suite. Check the exact commit and deployment result; run a live read through the MCP after publishing.

**Shared generation in CI (#145 Q2):** `npm test` and `npm run build` each regenerate the catalogue/graph chain, so a sequence that runs both pays for two identical generation passes. `npm run ci` is the shared-generation sequence: one `data:generate`, then `test:prepared`, then `build:prepared`. Generation ends by stamping the whole generation closure (generator code, source data, generated outputs) with the source revision and SHA-256 hashes into `data/.generated-inputs.json` (`scripts/generated_inputs.py stamp`, git-ignored); the prepared entrypoints run `data:verify` first and fail on a missing stamp, a revision change, or any closure file that changed, appeared or vanished — so tests and build provably consume the same freshly generated inputs, and a test that mutates a shared input fails the build's verification. The plain `test`/`build` commands stay self-contained for developer use; never wire a prepared entrypoint to output generated under a previous commit.

### Hooks, preflight and the CI gate

Setup (once per clone/worktree): `bash scripts/setup-hooks.sh` sets `core.hooksPath=.githooks` and restores exec bits on the hooks and scripts (the GitHub API creates pushed files as 0644, which would silently disable hooks). Both hooks delegate to `scripts/preflight.sh`, which is also the standalone command for flows that bypass local git.

- **At commit** (`preflight.sh --staged`): whitespace/conflict markers, staged JSON validity, Python/JS/shell syntax; catalogue/graph integrity tests when `data/` is staged; review-queue/gating tests when the queue, gating config or their builders are staged; the hosted or MCP suite when its backend is staged. Target: seconds.
- **At push** (`preflight.sh`, also what `pre-push` runs): the CI lanes for `origin/main...HEAD`, routed by `scripts/check_ci_paths.py` — the same function CI uses, so local and CI selection cannot drift. Data changes also run `npm run data:generate` and block if it dirties `data/` — generation is reproducible since #443: `data:generate` includes `scripts/backfill_structured_fields.py`, so regeneration preserves the `status_controlled`/`deadline` fields the committed catalogue carries (before that fix the check only warned, because regeneration silently dropped them). Measured on this repo: hosted lane ≈6s, MCP ≈10s, Python data tests ≈2s, worst case about a minute.
- **Committed coverage parity**: the PR checks the committed graph before regenerating it, then checks the generated output, using the exact tested merge base. The independent corpus publisher checks the committed graph against the release commit’s first parent before authentication or upload. This prevents a stale generated snapshot such as #897 from temporarily dropping reviewed coverage in SQL while Pages rebuilds correctly. Refresh stale branches and regenerate from current sources; investigate genuine corrections instead of retaining inaccurate facts to satisfy a check.
- **Funding timeline parity**: for a retained company, the coverage gate protects each previously plottable stable round ID in its reported currency, even if other rounds keep that currency selectable. If an entire currency disappears, the company-level diagnostic covers it without listing every lost round. Update better evidence in place for the same event. A genuine withdrawal, deduplication or currency correction that trips the guard requires explicit source-backed review and narrowly scoped handling of that exact round; do not silently keep known-wrong evidence or disable the guard globally.
- **Identity parity**: selected pre-push data checks run `tests/test_entity_resolution.py` just like Pages PR validation. If a new founder identifier changes the expected registry, run `python3 scripts/entity_resolution.py --preserve-build-metadata` before `npm run data:generate`, then review the resulting registry diff. The flag retains the existing registry build metadata, not the previous identities; without it a full rebuild refreshes all generated timestamps. Company social edits that do not change identity should pass without a registry rebuild.
- **MCP-push flows**: GitHub-MCP `push_files` never touches local git, so hooks do not fire. Running `scripts/preflight.sh` before such a push is mandatory for the main agent, subagents and the burn-down / agent-review cron jobs; a red preflight means fix first, push second.
- **Bypass**: `ATLAS_SKIP_HOOKS=1` prints a loud warning and skips. Reserve it for broken checks, and record the bypass in the PR description.
- **CI gate**: `scripts/check_ci_paths.py` routes `data/*` to the hosted lane as well as the data lane, because the hosted tests read `data/` (profile previews, source reads). Before Nov 2026 the hosted lane fired only on `backend/hosted/*`; three data merges landed untested against it (Quantum Brilliance strict preview, every-startup review-only preview, PsiQuantum source read) and main was red invisibly. `tests/test_ci_paths.py` carries a regression test (`test_data_changes_run_hosted_checks`) — do not narrow the routing without replacing that guarantee.
- **Toolchain and npm cache**: CI jobs probe the provisioned toolchain against `ci/toolchain.json` (`scripts/toolchain.py probe`), skip `setup-go`/`setup-node` when the intended-rig image already provides the contracted versions, and fail on drift via `check`. The npm download cache (`~/.npm` only, never `node_modules`) is keyed by OS/arch, Node/npm versions and all three lockfile hashes, and is saved only from non-PR events. See [docs/CI-TOOLCHAIN.md](CI-TOOLCHAIN.md).

## Search publication

The public browser builds its Fuse search from the currently loaded catalogue and reviewed partner records; there is no independent persistent search index to update. MCP opportunity PRs include the generated catalogue, and partner proposals update the reviewed data. After merge, Pages publishes those files; a fresh page load revalidates both files with the browser cache. Check exact and typo searches after deployment. A draft PR or local MCP write is not searchable on the public site until merged and deployed.

The separate knowledge graph explorer builds a SQLite/FTS4 snapshot during `npm run build`. The Pages workflow builds and verifies a new public snapshot after main updates or a manual Pages run on main. Pull requests keep the same build check and run checks for their changed area, with no Pages build or browser screenshots. Run Deep Atlas checks manually for the full data, MCP, Go, browser and screenshot suites. For startup additions or edits, verify each claim and use `atlas_validate_startup` followed by `atlas_propose_startup` only if those tools are exposed by the deployed private MCP. Review the draft and CI; after merge check Pages and compare the MCP's published `revision` with `mainRevision`. The generated SQLite and published graph JSON come from the same build. If the MCP source host cannot be reached, do not describe repository-only changes as live MCP capabilities. See [knowledge graph storage and updates](KNOWLEDGE-GRAPH.md).

## Company profile evidence

`python3 scripts/crawl.py company-profiles --approved data/company-profile-seeds.csv --partner PsiQuantum --follow 2` collects page-scoped company research using the same HTTPS/public-address, response-size, throttle, redirect and rate-limit controls as partner profiles. The CSV retains the historical `partner` column name but this mode validates against researched startup names and their reviewed official website hosts, not partner leads. It does not modify the partner importer or publish records.

Packets retain page descriptions, structured subjects (including source-claimed person roles/images/sameAs), logo candidates, labelled image candidates and outbound social links. These are observations, not verified profiles, headshots, employment or company-owned accounts. A team page can contain other organisations and people; never attach its images or socials to the company automatically. Image leads may report `label_distinct_image_paths` when the same caption is reused across multiple host/path pairs in the retained page evidence. This is a review warning, not a person match or an image-identity verdict; query variants and repeated copies of the same URL do not trigger it. An absent warning is not proof the caption is accurate. Image and social destinations are not fetched by default. The existing workflow enables `--stage-company-logos` on `company-profiles` to stage up to two homepage candidates per company under the existing transport limits, with site-brand evidence ranked ahead of icons. Read `company_logo_candidates` and `coverage.company_logos` in `latest-company-profiles.json` and the opaque bytes in `logo-files/` of the review artifact. No additional HTML fetches are needed. Social previews, generic in-body marks, unapproved hosts and scoped documents are held; nothing is published automatically. The `portraits` mode fetches portrait bytes for professional-bio headshot candidates under the same host rules (LinkedIn and other social hosts are never fetched; scoped rows never authorize an asset download). Coverage distinguishes failed pages from successful empty results. Inspect each source, subject and asset permission before a separate reviewed publication.

### Issuer-labelled footer social leads

A company-profile packet now separates `labelled_footer_social_leads`
from structured `Organization.sameAs` claims and founder links. A lead needs
the reviewed canonical homepage, issuer identity in `og:site_name` or a
matching structured organization, and an exact company-and-platform
accessibility label on an eligible footer profile link. Hidden/inactive markup,
nested anchors, label/host mismatches, personal LinkedIn URLs and query variants
do not qualify. The parser does not compute CSS visibility or verify accounts.
It fetches no destinations, changes no approved source, and publishes nothing.

The 13 December saved Guardant Health and Gushwork homepage captures replay
at six new review leads (four and two), with Gushwork's existing LinkedIn
sameAs unchanged. Guardant's legacy Twitter link carries `?lang=en` and remains
outside this rule. `coverage.labelled_footer_social_observations` counts
observations, not confirmed or newly published accounts.

### Portrait binding coverage

The company-profile packet counts bound portrait observations from both
visible people rows and issuer structured professional bios, with a separate
count per evidence kind. These are observation counts, not unique people,
downloads or publication approvals. The three-company sample from
2 December 2026 had 41 generic image observations and no bound portrait rows;
the structured-bio undercount did not change that specific outcome.

The portraits report now separates explicit image captions that match one
reviewed founder name on the company's own website from other or unresolved
named people. It also counts matching captions whose founder has no recorded
photo reference. In an offline replay of [crawl 59](https://github.com/castlemilk/startup-atlas/actions/runs/47202935179),
20 PsiQuantum image captions yielded four founder name matches and 16 other
or unresolved captions. All four matches already had photo references; that
does not verify the current image. Shared-label conflicts and ambiguous
roster names do not count as matches. This is caption-based triage only, not
image binding, a request for bytes, reuse approval, or a publication.


### Approved funding vs the reviewed graph

The existing crawl gap report compares approved funding-draft rows in
`data/review-queue.json` with the graph from the same revision. The
supplemental `approved_funding_reconciliation` section distinguishes an exact
evidence match (issuer subject ID, stage, amount, source and any explicit
currency or supported announcement date), indexed companies with no funding
rows, missing companies, and rows that need reconciliation. Match counts
describe draft rows, not unique companies or full funding histories. Investor
roles are not checked here. A different source, uncertain date, or possible
tranche overlap must be reviewed rather than copied or treated as a missing
round. The section is not a crawl scope, does not change existing coverage
metrics or queue shards, and never writes to the ledger, graph or live index.
Use `--review-queue` paired with `--graph` and `--catalogue-revision` for an
explicit replay. Cyble's A and B were approved before publication and match
against the sourced graph added by #1098.

### Funding amounts missing from issuer headlines

The queue keeps the normal headline path first. If it finds no round, an
approved company newsroom can supply one pending lead for a Series round:
the headline must announce its own named Series, and the issuer's dated
opening statement must explicitly announce one amount for that same Series.
The statement and amount mention must both be bound to the article URL.
Missing or conflicting dates and distinct competing amounts stay out.
No currency is guessed from a bare dollar sign, and the date remains
article-publication evidence. This fallback cannot auto-approve, and
does not publish a round or infer investor roles.

Offline replay of archived [crawl 60](https://github.com/castlemilk/startup-atlas/actions/runs/47425254323)
and [crawl 61](https://github.com/castlemilk/startup-atlas/actions/runs/47569116067):
110 and 111 news candidates, 18 and 19 existing funding drafts unchanged,
one new pending Partly Series B lead in each run (same article, not two
rounds); valuation drafts unchanged. The issuer states $50M but the
currency remains unconfirmed. The $48 billion market estimate was not
queued. These two overlapping runs are not a site-wide accuracy estimate.

### Founder professional profile URLs

Structured founder bios and visible founder cards recognise the same strict
LinkedIn personal-profile route, including regional hosts such as
`au.linkedin.com`. A replay using the public Christopher Thompson and Jarrod
Webb URL forms in fictional issuer markup recovered both regional references,
while the standard-host control and negative cases stayed correct. The
fixture does not assert that either actual issuer uses this markup. Roster,
self-URL and employer affiliation checks still gate structured bios; the
social queue retains the observed source and requires human review.

### Reviewed company website moves

A cross-host redirect is a review signal, not permission to follow it. When
the landing identity is confirmed, update the company website in the reviewed
overlay and its seed row together. The collector checks every approved pair
before applying a company filter. Do not generalise `www` or cross-domain
aliases, migrate unrelated asset hosts or rewrite historical citations.

Public source review on 30 November 2026 confirmed apex-to-www moves for
[Ascenda](https://ascenda.one/), [Guin](https://guin.ai/),
[Lockii](https://lockii.app/), [Zabidou](https://zabidou.com/) and
[iBnkVault](https://ibnk.xyz/). [Superstat's old homepage](https://superstat.com.au/)
redirected to [its new site](https://www.superstatsport.com/), independently
listed by [Blackbird](https://www.blackbird.vc/portfolio/superstat). The first
four and Superstat keep their approved homepage role, with no new asset-host
approvals. The iBnkVault profile keeps its reviewed website and homepage-linked
company LinkedIn, but automated collection is held under
[its terms, §6](https://www.ibnk.xyz/terms-of-use): its seed is disabled. The
existing logo is unchanged; the public brand kit is not crawler or republication
approval. Deeligence stayed unchanged because the old approved URL did not
establish a redirect to its separate www homepage.

The regression fixture represents the observed Ascenda redirect with local
response doubles: the old seed never reaches metadata; the corrected seed
starts on the exact new host and extracts metadata. This is not live crawl
evidence. The transport rejects the same unexpected cross-host redirect before
any destination request.

### Reviewed homepage additions

On 1 December 2026, the company-profile frontier added the exact HTTPS
homepages for [Amber Electric](https://www.amber.com.au/) and
[Advanced Navigation](https://www.advancednavigation.com/). Both already had
reviewed company profiles but were absent from the crawler allowlist.
[Square Peg's Amber portfolio entry](https://www.squarepeg.vc/portfolio/amber)
and [Main Sequence's Advanced Navigation entry](https://www.mseq.vc/portfolio/advanced-navigation)
independently link the same respective issuer hosts. The issuer's
[Amber About page](https://www.amber.com.au/about-us) and
[Advanced Navigation press kit](https://www.advancednavigation.com/press-kit/)
are identity evidence and sources for subsequent review, not asset approvals.
No asset hosts were added. This changes eligibility for future company-profile
and portrait collection only; it does not fetch or publish any image.

On 2 December 2026, three verified company websites were recorded as
disabled, not as new allowlist entries. [Askable's website terms, §2](https://www.askable.com/legal/terms-of-use)
prohibit automated access and extraction on both its main and Labs sites.
[Blinq's website terms](https://blinq.me/legal/website-terms-of-use)
expressly prohibit automated extraction. [Brighte's website terms, §7](https://brighte.com.au/support/website-terms)
restrict copying beyond personal viewing; its source remains disabled for
the capture and retention workflow. These are source-specific holds, not
profile deletions. Use independently permitted publications for evidence,
and do not treat the company's logo or portrait as licensed.

On 4 December 2026, Beam's [AU/NZ Site terms, §§5.2–5.3](https://www.ridebeam.com/terms-of-service/terms-of-service-australia-new-zealand)
were reviewed. They restrict storage and reuse of website materials without
permission. Hold `ridebeam.com` (including `www`) out of the news frontier
and record the company-profile and portrait seed as disabled. Do not replace
the blog seed with its newsroom on the same domain. Chronicle, the other
source from #1106, remains eligible. This hold does not change existing
reviewed Beam facts, funding rounds or the public index. Use independently
permitted investor or trade sources for future Beam coverage.

On 4 December 2026, the saved Daybreak Health crawl (47202935179) found
the issuer's Series B in `/in-the-news` but not the Series A, which is
linked from a later page of `/resources`. The footer's
[Terms of Use, §§ introduction and 5](https://www.daybreakhealth.com/daybreak-terms-of-use)
expressly include daybreakhealth.com in their definition of the Platform
and limit Platform use to personal use. Pending clarification that the
public press archives are outside that restriction, hold the domain
(including `www`) out of automated news, company-profile and portrait
collection. Do not add the resources, sitemap or query-page variants
as a fallback. The already-reviewed funding records and source links
remain intact. Use independently permitted issuer distribution or investor
sources for future review; do not infer that district awards are company funding.

### Funding investor name reconciliation

A verified round can be visible on a profile while its investor is absent
from the graph. Check the generated unmatched-funder warnings against existing
canonical partner records before creating a new lead. For example, the
[firm's own website](https://www.usv.com/) identifies USV as Union Square
Ventures, and its [Daybreak Health portfolio record](https://www.usv.com/portfolio/company/daybreakhealth)
confirms the investor relationship independently of the held company domain.
Record the exact reviewed alias rather than creating a second partner or
matching a substring. Rebuild the identity registry before generating the
graph. Compare exact round IDs, roles and source URLs before and after; do
not treat a restored relationship as a new round or permission to crawl an
otherwise held source. Compare the canonical partner IDs of the lead and
participant edges for each affected round. When two labels describe the same
role, keep the one supported role in the reviewed input rather than dropping
every co-investor with a generic rule. For [Q-CTRL's Seed announcement](https://q-ctrl.com/blog/sydneys-q-ctrl-wins-backing-from-global-technology-funds),
Main Sequence initiated the round; the completion investors are listed
separately. Keep the existing lead edge and do not add a duplicate participant.

### Branded artwork in company navigation

With explicitly enabled company logo capture, placement in a header or nav is
not enough when an image label describes an object or scene containing a logo.
Leave these page-image leads `not_fetched` with the label and reason intact; a
reviewer can still inspect the evidence. In the saved Run 54 Wise homepage,
this skips an illustration of payment cards without losing the separately
declared logo. The existing capture cap and asset host rules still apply.
Default company-profile observation and partner logo capture are unchanged.

### FlowGo automated collection hold

[FlowGo's Terms of Service §8](https://flowgoai.com/pages/terms-of-service)
requires authorisation for bots and scrapers. Keep the FlowGo official website
seed disabled and its host out of the automated news frontier unless scope or
permission is independently verified. The cross-queue source hold and adjacent
Axelia news fixture are covered by `tests/test_crawl_news_sources.py`. This does
not change its published profile, or prevent separately reviewing a permitted
alternative publisher. Saved FlowGo social observations remain unpublished
leads and do not justify a fresh automated fetch.

### Coram AI automated collection hold

[Coram AI’s public Website Terms of Use §3(ix)](https://www.coram.ai/terms-of-use)
prohibits scraping, harvesting or extracting website data. Keep the website
seed disabled and the domain out of automated news, company-profile and asset
collection. Do not activate it through an alias or subdomain. The existing
funding history is not a crawl permission. Prefer separately reviewed
regulatory filings and permitted issuer-distributed releases for any follow-up.
The source-hold test and nearby Cedar traversal replay make no network requests.

### Issuer roster logo leads

For a saved [Google ANZ accelerator roster](https://startup.google.com/programs/accelerator/australia-new-zealand/)
HTML capture, replay the issuer-logo mapper from the repo root (no network):

```sh
python3 - /path/to/saved-roster.html <<'PYREPLAY'
import hashlib, json, sys
from scripts import crawl

with open(sys.argv[1], "rb") as capture:
    body = capture.read(crawl.MAX_BYTES + 1)
if len(body) > crawl.MAX_BYTES:
    raise SystemExit("Capture exceeds the crawler's byte budget")
page = crawl.extract_page(body, crawl.GOOGLE_ANZ_ROSTER)
print(json.dumps({"capture_sha256": hashlib.sha256(body).hexdigest(),
                  "issuer_logo_candidates": page.get("issuer_logo_candidates", [])}, indent=2))
PYREPLAY
```

The adapter puts candidates in a separate page field, never in the auto-capture
queue. It requires the exact publisher document and canonical URL, the current
cohort card rather than the older alumni section, an exact reviewed company
name/website pair, plus a matching visible image label on that card and the
observed Google image host/path. The reviewed Unseen redirect is the only website
alias. The exact Mentana card at `https://www.mentana.ai/` maps to the existing
PI.EXCHANGE record on the same reviewed website, retaining the issuer card name
on that lead. The [issuer terms](https://www.mentana.ai/website-terms-of-use) and
[ABR registration](https://abr.business.gov.au/ABN/View/87613811671) establish the
trading name. In the retained roster capture this closed the exact-name-only
gap (14 to 15 candidates). That does not change the published logo, company
identity or coverage. Conflicting or shared logo URLs stay out of the output. Do not
infer participation in a current or future intake, copy assets, or widen source
or CDN permissions from this field. Existing crawl targets are unchanged.

Offline replay of the 30 November capture (SHA-256
`3e4375ccfa9bdd5de70dd72da88179566cbff4935cbdb633c6e0e093971bab86`)
recovered 14 mapped review leads out of 15 current cards (Mentana was not in
the pinned Atlas inventory). No alumni card was promoted. The prior extractor
had zero company-mapped issuer-logo rows on the same bytes. Nearby positive
controls were Bower and Co Connect App; a portrait with the actual Startmate
label `TOTEX` was not accepted as a logo. No new crawl or asset publication
was part of this replay.


For the separate funding news crawl, explicit Series-stage text (including an article URL slug) breaks ties ahead of generic funding items within the existing follow budget. Replay the ULUU press-archive example in `tests/test_crawl_news_sources.py`: the collector should retain both the financing link and the next eligible general funding link, without following off-host links or minting an announcement date. A source already attached to a round is not proof that the round is complete: review missing fields and amend its stable round ID, not a duplicate. Use dated issuer/investor evidence to distinguish the announcement from an update, a retrospective or a closing date.

A successful listing fetch does not establish that its article frontier works. In the 3 December AgriDigital replay, the old `/news` route returned HTTP 200 with zero eligible article links. The same host’s News category recovered the already-recorded mixed debt/equity disclosure and a separate integration announcement within the two-follow limit. Neither becomes a funding round automatically. Check first-party category listings when section navigation yields no article links. The reduced fixture covers a repeated link and an off-host lookalike without changing the source host or transport rules.

Baraja’s approved archive is a different case: older releases are listed in the HTML’s inert Next.js data but not the visible first page. The news snapshot’s `archive_review_leads` field surfaces same-site, finance-labelled article links from that exact listing; they are not fetched, assigned an event date or included in normal candidate counts. The saved-run control still follows Veoneer only. Replay of the 3 December listing recovered three distinct URLs for two historical rounds (two links concern the same Series B), with no additional requests. Review or deduplicate by financing event before any data update.

Abridge’s approved filtered news listing returned 200 but provided no historical financing targets. Its same-host XML sitemap lists the five already-reviewed round sources and two alternate announcements. When the exact listing has no eligible article and at least one follow slot remains, the crawler uses one slot for the exact sitemap URL; it does not fetch any sitemap entry. The separate `archive_sitemap` observation records success or failure, and `archive_review_leads` records bounded same-host funding slug leads and known URLs. Sitemap `lastmod`, slugs, and alternate URLs are not prices, dates, company claims, or distinct rounds. This fallback does not change other newsrooms or the meaning of normal article counts.

The run artifact's crawl gap report also lists these saved archive links in a
separate **Archive funding links for review** section. It shows links not
marked recorded in that snapshot and counts known, repeated and invalid URLs.
A missing archive section is unavailable, not an observed zero. These leads
do not change coverage KPIs, enter the actionable review queue, trigger
fetches, or become funding events. Check alternate URLs against existing
rounds before reviewing for any publication.



A saved Diraq newsroom run (46850370801) contained the signed CHIPS research award link but did not select it: its headline had a monetary amount and “R&D Award”, but no conventional financing term. On a tracked company's own approved newsroom, an exact same-host link whose headline names that company as the recipient and explicitly describes a priced R&D award may fill a spare follow slot behind every existing financing lead. Nearby fellowship, medal and letter-of-intent links did not qualify. Offline replay kept the existing CTCP lead and recovered one award target; it did not fetch the new article or classify the amount as received, equity or a separate award. The page/host budgets and evidence review are unchanged.

Company packets also stage newsroom and professional-bio candidates. A digest-verified company scope can name exact approved documents in priority order. The collector reads at most the lower of the scope's `max_follow` and the caller's `--follow` after the homepage and skips denied URLs. Review and approve those documents separately before collection. For unscoped company seeds, use `--follow 4` to include the same-host About and Contact or Locations links when present alongside the existing team and portfolio pages.

### Company location evidence

Each successful company page can retain up to 12 `location_mentions`, with the claim wording, the location as written and the final source URL. The corresponding `company-profile` candidate supplies the page check time. The collector recognizes explicit headquarters, co-headquarters and principal executive office wording. “Based in,” “main location” and “principal place of business” are business-base evidence. A labelled field can draw from an adjacent value in the same container. First-person wording and unqualified labels are limited to the homepage and standard About, Contact or Locations paths. Elsewhere the claim must name the reviewed company explicitly.

The packet retains explicit former locations as historical, and distinct claims from different pages stay available for comparison. Ordinary office listings, structured addresses and geography snippets can still inform research. They supply no headquarters claim on their own. Location mentions add a geography candidate to the offline [company metadata review](COMPANY-METADATA-REVIEW.md) when they match the saved page. Check entity, wording, date, geographic scope and any conflicting evidence before publishing a sourced `profile_facts` entry with the appropriate `Headquarters`, `Co-headquarters` or `Business base` label. Unqualified wording still needs a reviewer to verify whether it describes the current location. The collector does not infer a country, change a public profile or fetch additional sources outside the approved scope.

Article candidates retain each fetched source and explicit publication-date evidence. Document-level publication metadata belongs in the page head. Dates inside body markup require an explicit article item that names the current or declared canonical URL. Structured dates require active JSON-LD and an explicit matching document reference from `url`, `mainEntityOfPage` or `@id`. Fragment-only identifiers leave the date unbound, and disagreement among document references withholds that structured date. A same-host canonical groups copies only when the canonical article was also collected in the batch. Distinct publication assertions are retained within a bound. Missing, conflicting or incomplete evidence leaves the day unset. Reviewers classify the underlying event, its date and its financial scope.

A professional-bio candidate requires a structured person on their stated bio page, a name on the reviewed founder roster, and an explicit affiliation with the company's official website. Direct LinkedIn references on that person record and the person's declared image remain candidates until reviewed.

Use the [existing image intake and rights review](../contracts/mcp_assets/README.md) for selected portrait candidates. A candidate can cite an unavailable asset host. Its URL does not grant asset retrieval or publication approval, and scoped document approval covers documents only. A collector code change requires a separately reviewed implementation digest for the scoped launcher.

Retain the dated company-profile packet for review. The exact candidate and source fields stay in that packet. The offline replay records page outcomes and the SHA-256 of the original packet. Use the digest to find the packet when reviewing the accompanying evidence.

PsiQuantum's homepage links LinkedIn, X and YouTube. Its official `/press-materials` page offers credited logo downloads, but `/terms-conditions` restricts copying/display and trademark use without permission. The directory links the press source without copying or embedding those logos. The source link is not a licence or an assertion that rights have cleared.

### Partner team portrait leads

Partner team pages may label an image with only a person's name. Where the
full label agrees with a single same-page people lead and its same-host
profile slug, and the image URL and label are unambiguous, retain it with
`binding_evidence: team-alt-and-profile-slug`. Explicit `Photo of …` matches
retain priority. Multiple URLs or conflicting names withhold the plain-label
binding. Bind on the observed team page before cross-page deduplication;
standalone image rows still retain their earliest source. This is review-only metadata: no portrait bytes, identity or rights
are verified by it, and company portrait capture is unchanged.

## The review loop (as of 24 Nov 2026)

The loop is one pipeline; every stage below is live on main and verified
2026-11-24. The review queue (`data/review-queue.json`) is the single
hand-off point between automated collection and published data — there is
no second queue.

1. **Crawl.** The Partner research crawl workflow runs the bounded
   collector (partners → programs → news → logos → profiles → portraits →
   partner-candidates). Corpus snapshots publish to the corpus bucket and
   the live index rebuilds from reviewed data.
2. **Queue build.** The same workflow then runs
   `scripts/build-review-queue.py`: it copies the current
   `data/review-queue.json` in, folds in the crawl's new candidates
   (merges, draft facts/rounds, startup leads, headshot candidates, edges)
   as `pending` entries with confidence scores and evidence, and writes
   the queue back.
3. **Confidence gate.** At every queue build, the builder applies
   `scripts/review_gating.py` with the thresholds in
   `data/review-gating.json`. Entries at or above their kind's threshold
   are auto-approved and recorded `decided_by: auto-gate` — an audit
   trail, reversible from the admin panel. Current v1 thresholds: merges
   ≥ 0.88 **and** a shared identity key; facts ≥ 0.55 with a complete
   draft; startup leads ≥ 0.65. Edges and headshots have no auto-approve
   threshold in v1 (`auto_approve_at: null`) — they always wait for a
   human-band decision. `enabled: false` in the config is the kill
   switch: no gating at all.
4. **Agent review pass.** An hourly cron works the human band through the
   hosted admin MCP at `/mcp/admin` (tools `atlas_admin_*`, reusing the
   panel's queue write-back). Decisions are attributed
   `decided_by: agent-review` and **require a note citing the evidence
   relied on** — the tool refuses a decision without one. The pass
   decides only where the evidence is clear-cut; kinds the gate reserves
   (edges, headshots) and anything genuinely ambiguous stay pending for
   Ben.
   **Auth:** the pass authenticates with the admin service credential,
   not a Google sign-in. It sends
   `Authorization: Bearer <token>` to `/mcp/admin` through the
   custom.atlas-admin connector client
   (`~/workspace/custom-connectors/custom.atlas-admin/bin/client.py`);
   the credential is held by the connector's registered connection —
   never in a file, command argument or log. (The old OAuth helper and
   its `~/workspace/atlas-oauth-live/state.json` are dead; do not use
   them.) The server side
   is `ATLAS_ADMIN_SERVICE_TOKEN` on the DeepHost app; the credential
   is scoped to `/mcp/admin` only and survives redeploys, unlike the
   in-memory OAuth registrations and refresh tokens. A 401 from
   `/mcp/admin` with this credential means the token has rotated or
   the env var is unset — stop the run and report it; do not fall
   back to an interactive Google sign-in flow.
5. **Admin panel (Ben).** The panel at `/admin` on the hosted MCP app
   (Google login, allow-listed admin account only) shows what is left:
   pending cards lowest-confidence first, the auto-applied list with
   Undo, and past decisions. Panel and `/mcp/admin` read and write the
   same `data/review-queue.json` through the same GitHub Contents
   write-back, with commits of the form
   `review: <id> <decision> via admin panel`.
6. **Decisions applied.** The existing consumers replay approved queue
   decisions at registry/graph build (identity replay for merges,
   reviewed-data writes for facts and leads) — a decision changes
   published data only through those consumers, never by a queue write
   alone.
7. **Defects become issues.** Anything the loop surfaces but cannot fix
   in place — a broken source, a data defect, a missing check — is filed
   as a GitHub issue on this repo (the hosted MCP's `atlas_create_issue`
   or the backlog file → `kpi-backlog.yml` path).
8. **Burn-down.** A 30-minute cron (`atlas-backlog-burndown`) advances
   one open issue per run: close-with-evidence if already fixed, else
   branch → tests → PR → squash-merge on green CI.
9. **Health check.** `scripts/loop_health_check.py` runs daily
   (`loop-health.yml`) and fails on RED: crawl conclusion, live-index
   freshness, corpus lag by content hash, console smoke test, and
   per-file checked-date staleness (F4). Network-dependent signals
   degrade to WARN where evidence is unavailable. The review-queue line
   reports the committed pending count and newest entry age. A crawl
   rebuilds an artifact, and a repeat can add nothing, so entry timestamps
   do not verify rebuild or publication freshness. Check the crawl run's
   Build review queue step and review artifact separately.

### CRC Projects grant selections

On the canonical Commonwealth CRC Projects results page, a saved sites
packet can include `grant_selection_candidates` for reviewed project and
lead identities. The round caption, relevant column headers and lead
partner must match the grantor’s table. This keeps the consortium grant
separate from the total project value for Eyes of AI (Round 17) and Q-CTRL
(Round 19), even when their table labels differ. Round 19 also retains the exact Facere
Australia hospital workflow row independently of the Q-CTRL row. It
keeps A$2,995,205 in consortium grant funding separate from the project
value of A$6,931,771. The exact OriginsNext AgriGuard row separately records
A$2,576,882 in grant funding against A$7,211,707 total project value. Ambiguity
in one project’s row does not discard
another independently matched project. The source’s project
period is not an announcement, close or payment date. These are
review-only public support observations, not startup funding rounds or
evidence of individual partner allocations. No new source is seeded or
fetched by this extractor.

The same source records two reviewed projects for the company now named
Halocell Energy Limited: Round 14 under Greatcell Energy Limited
(A$2,028,773 grant, A$5,264,049 total project value) and Round 19 under
Halocell Energy Limited (A$2,928,698 grant, A$7,636,589 total). For the
exact legacy row only, the missing line break before Queensland
University of Technology is repaired using the independently confirmed
partner list. Greatcell Solar Materials is a separate Round 19 partner,
not a lead alias. Never interpret the resulting candidates as individual
receipts, equity, or a financing-stage declaration.

### Press-index links are review leads

When a successful company-profile fetch lands on the canonical
[Merchmix press index](https://merchmix.co/press), the collector can retain
publisher-labelled Retail Technology Innovation Hub pilot coverage and EIN
original wire links from the coverage list as `newsroom-link` candidates.
The candidate keeps the requested URL and final index URL separately. It
does not request the linked article, inherit the index listing date, count
as an observed article, or imply investment. This rule adds no seed, follow
slot, destination permission or change to published company data. The
adapter applies only to Merchmix's current press structure; other third-party
coverage still needs normal source review.

### Reviewed founder profile links

A company profile or portrait packet can include a review-only
`founder-bio-link` when a successful official page links to the exact
same-host profile already named on its reviewed founder roster. The link
is not followed by this rule. Run 45407190524 retained four such links
on PsiQuantum's About page under a “+” control; its existing 20 named
image observations are unchanged. This does not establish new people,
roles, image identity, portrait usage permission or a download. Profile
pages already fetched successfully, conflicting names for the same
target, and query/fragment references don't create an unvisited lead.

Record a reviewed official founder bio in the founder's `profile_url`
and keep third-party socials separately. A link saved only in
`socials` is not a reviewed roster target for this collector. The
[Bower media-room replay](../tests/fixtures/bower-founder-bios-media.json)
retains four exact official links as review-only leads when the media
room is already in the packet. It is a reconstruction of public link
observations, not evidence that the crawler discovers or fetches that
page on its own.

### WA feasibility award rows

The exact WA FHRI Stage 1 notice can emit one review-only Gheorg grant
observation from its visible published table. The programme paragraph,
ordered column labels, responsible entity, innovation lead and activity
must agree. The A$50,000 is the listed award, not the programme-wide cap,
another recipient's award, the separate Future Minds grant, a Stage 2
award, a payment or a priced round. The URL path, visible publication date
and footer update date differ; the extractor does not emit any event or
publication date. This adds no approved source or network request.

### Blunge media source hold

Blunge's [published platform terms](https://www.blunge.ai/legal/terms) expressly
rule out automated collection and do not grant a logo licence. Keep the
homepage seed disabled for automated company-profile and image jobs. The
company's existing published facts and attributed public profile links are
unchanged. Do not run or retry the proposed homepage crawl. Evaluate authorised
alternative media sources independently and do not substitute old portfolio
images, demo graphics, or brand placeholders for a current verified mark.

The [Google for Startups ANZ cohort](https://startup.google.com/programs/accelerator/australia-new-zealand/)
offers a distinct permitted publisher source for individual Blunge, Totex
Energy and Eyes of AI logo candidates. The same card must link the exact
company homepage and label the image with the company name. In the reviewed
capture the Google cards contained the three wordmarks, separately verified
from the exact ingested bytes. The Startmate Totex portfolio image had alt text
“TOTEX” but was a person, not a company logo. Totex's official contact page
also exceeded the unchanged response cap. This manual review added no
company-domain bypass, broader crawler allowlist or founder image.

Seven more reviewed missing marks from the same saved source: CounterCurrent,
Gheorg, Kimia, Merchmix, Rainstick, RossOps and Unseen. All ten original bytes
were fetched from only the exact labelled, company-matched card image URLs on
the publisher's declared asset host. Do not generalise the URL binding by
stripping subdomains; Unseen's `www` link was separately confirmed to redirect
to the currently recorded public origin. Existing covered marks stay unchanged.

### Company social metadata is evidence, not account verification

In company-profile collection, successful pages on the exact reviewed
official host can surface a matched Organization or Corporation's JSON-LD
`sameAs` links as `organization_social_claims`. Match the reviewed
organization name and website before mapping supported LinkedIn company,
Facebook page and YouTube channel/handle shapes, including legacy YouTube
custom-channel paths (`/c/<name>`). Retain the source page
and attribution field, deduplicate aliases within its observation, and
keep ordinary labelled anchors and founder candidates separate. Do not
follow, verify, promote or publish these URLs automatically. The
`organization_social_observations` coverage count is a count of page-level
claims, not unique or verified accounts.

Replaying the two saved Co Connect App pages from
`crawl-20261130-company-profiles-01` (snapshot SHA-256
`18d4861b388ff72d55f39eecd2743944cc9425982d0a8818ddbdf26925a6fd6f`)
recovers three company-declared URLs previously found only in raw metadata.
Both prior page observations otherwise stay identical. Controls reject
lookalike company names, off-site documents, person/publisher data and
non-profile destinations. No additional requests or catalogue writes occur
in this replay.


### Company country and funding coverage review

The crawl gap artifact now records exact startup IDs under
`startup-hq-filter` and `startup-plottable-funding`, alongside the existing
`startup-funding` (any recorded round) scope. Feed the JSON into the existing
crawl work-queue planner; an uncovered company is a research task, not a
claim of no funding. New profiles may land without those facts, but reviewers
must prioritize their named gaps and attach issuer, investor or filing
evidence to the existing canonical record. Raw crawl-derived funding/value
drafts stay pending until reviewed. A reported article publication day is
not a close date, a fetch time is never event evidence, and a bare dollar
sign is not proof of currency. Do not duplicate an event reported in two
currencies or turn cumulative funding, valuation or a cap into a round.

For manual location triage, use the graph and its matching research overlay:

```sh
node scripts/company-finance-coverage.mjs location-review data/graph.json data/startup-research.json
```

This advisory report retains the exact published country predicate and splits
its uncovered startup IDs into sourced facts needing reconciliation, legacy
location leads, ambiguous overlay matches and records with no such lead.
Overlay joins use unique exact names, not aliases or fuzzy matches. A
`legacy_location.record_source` belongs to the overlay record and is not
automatically evidence for that location. A city in an accelerator roster
or office listing remains a research lead, not a headquarters claim.
Neither the coverage gates, crawl queue, search index nor public records
are changed. For a live review pair the exact released graph with the overlay
at the revision in its manifest; do not combine live and newer main inputs.

The separate `round-plottable-funding` scope files known round IDs even
when another round already makes the company plottable. Its
`uncovered_rounds` records include the canonical startup ID and the exact
fields that fail the treemap predicate. The existing queue shards those same
round IDs. For instance, Amber Electric's 2019 Seed is missing an exact
announcement day, even though its dated 2021 round passes. A reported
month, undisclosed amount, conflicted currency or inaccessible source should
stay unresolved with evidence rather than being filled just to clear the queue.

Run `node scripts/company-finance-coverage.mjs check data/graph.json BASE_SHA`
on the regenerated graph. PR and Pages checks fail if a retained company
leaves its previous country facet, including a move to another country
or to the distinct Multiple headquarters bucket, or stops being plottable
in a previously supported currency. Denominator increases and a city
correction within the same country alone never fail that check. The check
also protects individual funding IDs: a retained startup cannot lose an
already plotted round, or lose an incomplete round that was still present
on its profile and in the review backlog. For example, replaying removal of
Airwallex's undated 2017 Series A leaves its other USD rounds plottable but
must still fail. Filling the missing date on the same ID remains valid.
Review a justified reclassification or removal explicitly with its evidence
rather than retaining a false figure to satisfy the guard. Coverage checks
reuse the UI predicates and need only Node and the local graph; no network,
extra crawl, dependency install or separate CI job is required.

### Issuer JSON-LD founder roster

A successful, self-canonical issuer page can add source-scoped
`organization_founder_claims` to its company-profile observation when a typed
Organization or Corporation exactly matches the reviewed company and website.
The crawler retains only bounded inline Person names and explicitly supplied
job titles from its `founder` field; it does not resolve references, fetch
profiles or match people by name. Conflicting titles for the same name in
matched subjects suppress that person's observation. These are review leads,
not verified roster changes. The reduced Common Fabric replay recovered three
explicit names previously dropped; the company LinkedIn observation still
passes and unrelated, redirected, malformed and over-limit inputs remain out.

### Company logo review handoff

The existing crawl's `review-queue-summary.md` artifact has a Company logos
section. Its denominator is the input graph's startups, not only seeded sites.
For missing sourced logos it distinguishes not included, unsuccessful homepage,
no candidate, discovered without staging, not fetched, failed fetch and captured
awaiting review. Use a listed capture's digest to locate the staged bytes in
the same artifact. A successful capture does not authorize publication; use
the existing identity, image and reuse review before applying the asset.
No runnable crawl command or publication permission is added by this report.

### Reviewed founder press kits

A company-profile crawl can prefer an exact, same-host `/press-kit/` link
labelled “Press Kit” over the generic contact page when the source is already
cited for a reviewed founder and the follow budget is at least two. Earlier
team, portfolio and About choices keep priority; explicit document scopes are
unchanged. The crawl never expands the follow budget or enables image or social
downloads. The Advanced Navigation fixture replays the retained homepage links
from the 2 December three-company crawl: the same two slots now select About
and Press Kit instead of About and Contact. Contact remains available in a
third slot. This discovers the evidence page, not a verified headshot or
permission to reproduce it.

The company-profile artifact records a separate `press-kit-portrait-lead`
for that exact, self-canonical issuer page when the visible CEO headshot
section contains one inline same-host image, the named founder heading,
and the precise affiliation. The reviewed founder roster must already cite
that URL. No filename match, external download button, hidden image,
or competing image is accepted. The reduced HTML test reconstructs the
published heading and image order with synthetic media URLs; it is not a
saved raw page or a live crawl. This changes the replay from zero to one
review lead, with the same three document requests and zero asset requests.
The lead is tracked separately in both profile and portrait coverage, never
automatically staged, embedded in the review queue, or published.

### Arlula newsroom host correction (3 December 2026)

The old curated `https://arlula.com/news` recorded three attempts without a
successful fetch. A bounded issuer capture returned HTTP 301 to
`https://www.arlula.com/news`, which returned HTTP 200. Replay through the
existing transport with those response bytes rejected the old cross-host
redirect and accepted the replacement exact-host seed. At the same two-follow
limit, the replacement recovered one review candidate, the March 2026 capital
raise, using one listing and one article request. The older Seed and October
2023 articles were not present in the listing and were independently reviewed
from their direct issuer pages. The replay did not run a production crawl,
change transport policy, verify the March currency, or establish archive
completeness. Issuer-visible dates were reviewed independently of the migrated
site's later schema.org timestamps.

### Organiser announcement versus company equity

[Twilio.org’s Climate Tech Prize announcement](https://www.twilio.com/en-us/blog/company/news/twilio-org-2024-climate-tech-prize-winners)
names ClimaSens as a winner. Two separate saved passages (the winner list
and the company’s planned use) changed from unmatched to review-only
prize context in offline replay. The document, company domain, identity and
exact passage digests are checked together. The rule extracts no prize
allocation, currency, dates or equity terms. The existing
[Red Cross grant](https://www.redcross.org.au/media/releases/2022/climate-intelligence-start-up-scales-up/)
still signals grant context; the
[ClimateIQ project collaborator page](https://urbansystemslab.com/archive/climateiq)
still does not supply company financing. Unreviewed text and other winners
are not promoted by this rule. No crawl or publication is implied by this
review step.

### Lead-investor memo without a named round

[Smith Point Capital’s BrightAI memo](https://www.smithpointcapital.com/news/the-intelligence-layer-for-critical-infrastructure)
describes the firm's role leading the November 2026 financing without
a lettered stage. The paragraph and confirming sentence were both
unmatched before offline replay. The exact document URL, company name,
company domain and saved passage digest now retain them as review-only
financing context. Search snippets, paraphrases, changed wording and
unrelated companies remain unpromoted. This adds no stage, normalized
amount, currency, verified closing date, or published round. The separate
seed and Series A wording is outside this change and is not reclassified.

### Unnamed issuer financing next to an acquisition

[Employment Hero’s February 2022 issuer announcement](https://employmenthero.com/blog/employment-hero-unicorn-status-acquires-keypay/)
reports a new financing close without naming a series. Offline replay
recovered the exact issuer paragraph as a review-only lead; prior financing,
the KeyPay purchase and the later Series F reference replayed unchanged.
The rule requires the issuer, exact URL and paragraph digest. It assigns no
amount, currency, stage or date, and changes no requests or published records.

### Deepgram original Series C versus valuation

The saved opening paragraph from the issuer's January Series C announcement
was previously classified as valuation context only. For that exact issuer,
URL and paragraph digest, the offline review planner now keeps one round
lead with a separate valuation signal. It does not parse or apply an amount,
date or currency. The saved August EDBI extension still treats the January
amount as prior-round context; the extension amount remains undisclosed.
The January sentence on its own, investor-only sentence and a synthetic
valuation-only control are unchanged. No network requests or data writes
are added.

### UiPath Series C and its unpriced extension

The offline review planner now distinguishes the exact opening paragraphs
of UiPath's September 2018 corrected first close and November extension.
They were previously filed as valuation/backing context. The first becomes
a round lead; the second becomes an extension review lead that flags both
valuation and cumulative proceeds, never the extension cheque. Splitting the
extension paragraph gives two unchanged context-only observations. The exact
issuer URL, identity, excerpt provenance and paragraph digest are required.
The raw saved HTML SHA-256 values were `d5ce55b674b1216060509b99e29cee774667ccfea7d2b8302467077fa1f640fc`
(first close) and `98fd265f33253c3fb93b2edcacfecb219e261dd628e55037404de58d96cccfce`
(extension). This adds no network requests, populated amount or public
catalogue change.

### Historical financing in JigSpace investor updates

[The Rampersand Series A memo](https://rampersand.substack.com/p/rampersand-investment-notes-jigspace-1d5)
discusses its 2018 investment and separate 2020 seed in the same paragraph.
[The Investible bridge update](https://www.investible.com/blog/jigspace-raises-5m-investible-rampersand-vulpes)
recalls its 2019 seed and 2021 follow-on. Offline replay previously dropped
the first paragraph and kept the second only as generic backing. The exact
document, company name/host and paragraph digest now retain both as
prior-financing review context. Nearby Series A, bridge and company-profile
passages replay unchanged; accelerator-only wording stays unpromoted.
Publication dates stay attached to the documents, not the historical events.
No amount, currency, announcement day, crawl request or public record is added.

### Grantor top-up versus total project support

Two reduced saved [ARENA original award](https://arena.gov.au/news/batteries-on-wheels-unlocking-value-for-customers-through-smarter-charging/)
and [ARENA expansion](https://arena.gov.au/news/arena-expands-amber-project-to-accelerate-vehicle-to-grid-rollout-in-australia/)
excerpts for Amber Electric move from unmatched to public-support review
context in offline replay. The expansion marks the additional amount
as included in the total, not a second total or a payment. The exact URL,
reviewed company name and host, page-excerpt provenance, and excerpt
digest must match. Project cost, annual-report commitments/disbursements,
generic grants and an independent seed control keep their existing
classification. No amounts, dates, equity records or requests are added.

### Company logo asset-host holds

The company-logo section of the review artifact distinguishes a detected
brand logo on an unapproved external asset host from a generic nonfetch.
This classification requires the existing host-review disposition for
that homepage's logo candidate. Site icons and unrelated page images do
not enter the new group. Amber Electric's saved navigation markup replays
one such hold while preserving the existing capture, fetch-failure and
missing-homepage dispositions. The summary does not print candidate URLs,
approve a source, fetch bytes, or alter the publication gate.

### Investor-announced round total versus cheque

[AES's July 2020 release](https://www.prnewswire.com/news-releases/aes-and-5b-accelerating-worlds-transition-to-solar-energy-301102760.html)
reports 5B's round total and AES's participation. The saved passage and its
reduced opening were previously kept only as generic backing. Offline replay
now returns one round review lead for the exact investor document, reviewed
company name and host, and excerpt digests. It does not extract an amount,
date, stage or investor cheque, and it cannot write the catalogue. 5B's
Series B stays a single review lead and the separately sourced Solar Sunshot
programme excerpt is not promoted to equity. No new source access or live
crawl is enabled.

### Valuation clauses on already-cited round announcements

Saved first-person clauses from [Employment Hero's Series F announcement](https://employmenthero.com/blog/series-f-raises-263-million/)
and [Dovetail's Series A announcement](https://dovetail.com/blog/series-a/)
previously replayed as unmatched. They now yield valuation review context:
an approximate figure for Employment Hero and a strict lower bound for
Dovetail. The page excerpt, exact issuer URL, unique same-company round
citation, expected stage, reported publication day and excerpt digest must
agree. Reviewers must still distinguish raise size, valuation type and
currency; the planner adds no numeric terms, funding events, source access
or public records. Run the focused offline replay with
`python3 -m unittest discover -s tests -p 'test_company_cited_valuation.py'`.

### Valuation headline review

A Series label records the stage, not whether a quoted valuation is
post-money. The news facts producer keeps a plain round valuation as
`announced_valuation`, reserves `last_round_post_money` for an explicit
qualifier beside that amount, and leaves explicit pre-money figures in
source context rather than proposing a comparable valuation. The funding
amount remains a separate observation. An identical legacy proposal is
not duplicated or silently reclassified. Existing reviewed records and
the graph's funding-round valuation derivation are unchanged.

### Published valuation label audit (11 December 2026)

Reviewed the eight headline values previously labelled post-money. The
graph now treats a raw round's stated valuation as announced unless
separate reviewed evidence explicitly establishes its basis; secondary
transactions stay separate. Headline valuation and comparable coverage:

| Atlas profile | Verified treatment |
| --- | --- |
| Airwallex, Andela, Synthesia | Keep the issuer's announced valuation and date; the disclosures do not explicitly state post-money. Synthesia's planned employee secondary is separate. |
| Andromeda Robotics, Arkeus | Keep the approximate, historically reported A$100m values without the post-money qualification. |
| PsiQuantum, Wayve | Preserve explicit post-money evidence. The Queensland Audit Office is the direct evidence for PsiQuantum; Wayve supplies its own. |
| Culture Amp | Keep the issuer's strict historical lower bound (above US$1.5bn) on the profile rather than ranking it as an exact value. |

This does not rewrite funding amounts, dates, currencies or participants.

### Databricks August 2026 strategic equity

Databricks' 13 August issuer announcement supplies the US$5bn reported
round, lead, participants and US$190bn valuation; participant counsel
explicitly confirms both currencies. The dated Form D covers the same
US$5bn equity offering and lists US$4,999,997,255 sold. Its 12 August
first sale is not the press date or legal close date. The filing's
sold amount is evidence for the same round, not incremental capital.
The July US$188bn fundraising announcement is not a separately verified
close; later reported fundraising talks do not replace the August value.
Neither the issuer nor counsel explicitly specifies post-money.

The offline planner retains the exact issuer closing sentence or opening
paragraph as a review lead with a separate valuation signal. The July
term-sheet excerpt and the nearby revenue figure do not become funding
leads. This matching rule adds no requests, stage assignment, extracted
amount or public data writes.

### Stripe Series I agreement versus employee tender

The 2023 Stripe issuer release announced a signed Series I agreement, not
a confirmed closing or exact gross proceeds. Its partial excerpt and full
opening paragraph previously replayed as unmatched or valuation/backing
context. The exact issuer, URL and saved text now yield a review lead
marked as a signed agreement. The Form D/A is separate evidence of sales.
Stripe’s 2026 employee tender remains valuation/secondary context, not a
round lead. No new fetch, extracted amount or published data changes.

### Figma's amount-free Series E close

In an offline replay, the [issuer's Series E post](https://www.figma.com/blog/figmas-series-e/)
confirmed a closed round without repeating an amount or stage in the captured
sentence. The exact issuer URL, identity and reviewed capture spans now yield one
review document for that close, with no inferred amount, currency, date or valuation.
The earlier priced Series D disclosure remains a lead; the SEC Form D offering
ceiling, changed wording and unverified snippets do not inherit the close signal.
This does not create or modify a funding row.

Figma’s [original Series B announcement](https://www.figma.com/blog/figma-raises-usd25mm-series-b/)
also uses first-person wording without naming the issuer in the same sentence.
Exact source-bound excerpts now enter the funding review queue. The matching amount in the
year-end recap stays out of the new-round queue, and the explicit Series C lead
continues to qualify. The replay does not assign a currency or valuation.

### 6sense Series C dateline disagreement

The [issuer page](https://6sense.com/news/account-based-sales-and-marketing-software-leader-6sense-closes-40-million-funding-round)
shows January 13 in the migrated page header and January 15 in the opening
wire dateline; the investor's copy is dated January 15. A reduced offline
fixture of those observations previously returned January 13 as reported.
The exact issuer, requested/final/canonical document and opening financing
evidence now flag the disagreement for review. Matching metadata still
passes; the wire dateline alone supplies no publication or close date.
The fixture is not archived HTML, and this changes no fetch or live data.

### Bugcrowd and Emesent footer social links

In offline replay of the two issuer homepages, the text-only anchor path
missed all six reviewed social icons. The company-profile parser now
retains those exact hrefs from the visible, self-canonical homepage
footer, bound to the reviewed company and the corresponding footer
markup. The Bugcrowd X language query is preserved as observed; the
reviewed public profile may use its clean form. Nearby YouTube video
links are not promoted to company account evidence. Alternate pages,
hidden markup, modified destinations and lookalike companies do not
qualify. The rule does not fetch the destinations, approve links, or
write a public record.

### Reviewed Facebook and Instagram company profiles

The offline company-social review accepts bare named Facebook and Instagram
profile routes only against exact dated issuer evidence already in the pinned
overlay. Sharing, login, post and viewer routes are not profiles; keep query
and fragment variants out of the reviewed result. Preserve the literal
published link and keep founder, other organisation, and unknown roles
separate. This does not visit social destinations or authorize new links.
The saved Bugcrowd, Emesent and Amber Electric fixture includes existing
X, YouTube and LinkedIn controls alongside the recovered profile routes.

### Triage missing startup logos and founders

The crawl gap report includes a separate `company_profile_intake` worklist when using the
committed startup research and seed files. It pairs graph startup IDs with logo-reference
and sourced founder-link gaps, prioritizes companies missing both, and separates matching
approved seeds from companies still needing website or seed review. A website in the graph
is a research lead, not approval: the seed host must match the reviewed startup website.
An approved host mismatch blocks the existing company-profile batch; an invalid seed
file is reported as unverified, not as zero eligible companies.

For a pinned published graph, use `--graph` and `--catalogue-revision` with research and
seed inputs from that same revision. Specify `--company-profile-seeds` when supplying
a custom `--research` file. Read `company_profile_intake.queue` in the JSON artifact
and use asset/research review before acting. The report neither starts crawls nor clears
a logo or portrait for reuse, tests image rendering, changes existing coverage totals,
or claims a company has no founders.
