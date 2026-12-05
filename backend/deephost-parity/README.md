# Atlas MCP DeepHost parity gate (offline handoff)

Source baseline: Atlas `e83c10b3be98c17498ac94c559913aafe326b507`; DeepHost `27d02280407643be4c5fd5266ecf6a5ac0a5ddf6`. This packet introduces no serving endpoint, credentials, writes, deployment or change to `server.js`. The gate consumes trusted, independently checked release receipts; it is not a signature checker or proof that a supplied receipt is true. The checked-in input is deliberately source-only and ineligible.

```sh
node --test gate.test.ts
node gate.ts observed.json live   # expected 1 (blocked)
node gate.ts observed.json source # expected 1 (blocked)
```

Use Node 22.18+. The host's existing `server.js` launches `createHandler()` as `(req,res)` without listen. It already uses DeepHost's immutable handler artifact. The TypeScript entry uses Web Fetch `Request → Response`, so a new entry needs a real, tested transport or SDK extraction; a blind import rename would not work. Avoid a Go business-logic rewrite, raw Sites identity headers, a relay that forwards OAuth credentials, or shifting any proposal to direct main mutation.

## Contracts to preserve

- Sites v10 d270d55f: 14 tools visible to this connector; `backend/hosted/src/worker.mjs` at current main implements 18. Sites handles client OAuth/authenticated identity; the private GitHub App handles repository auth and proposals. D1 holds encrypted credentials and concurrency/rotation state for that implementation; it is not intrinsically required for DeepHost direct GitHub issue filing.
- DeepHost source: 19 general catalogue tools and separate admin tools. Google OAuth bearer auth and email allowlists are already implemented. Issued OAuth state and tokens are in memory, not cross-worker or restart persistent. Catalogue writes are local checkout changes, except the explicit direct GitHub issue create tool. Separate admin queue writes use a gated GitHub Contents path. Neither is a substitute for owner-private draft PR proposals.
- Missing from the Node catalogue vs exposed Sites today: published graph search and startup read, connection status, startup validate/propose, and partner propose. Missing from Node vs Sites source additionally: canonical edit proposal and read-only proposal recovery. Identical read/validate tool names still do not prove snapshot semantics match. In particular same-named `atlas_add_opportunity` writes locally on Node and opens a draft on Sites.
- DeepHost's current live origin is documented in `docs/MCP-INTEGRATION.md`; checked-in Nov 27 receipt records 18 catalogue tools and Google OAuth/admin/issue capability flags. Fresh independent HTTP read could not resolve the hostname from this executor; the web fetch could not access the exact URL either. Do not infer an outage or exact live DeepHost release.

## Next bounded slice

Keep the existing DeepHost Node origin and auth boundary. Integrate the existing GitHub proposal/domain code behind an explicit adapter and writer policy in a private preview only when auth/storage configuration is authorized. First port documented read-only published graph reads against pinned JSON + simulated GitHub revision, preserving stale-index outcomes. Add a separate transaction-capable credential/refresh store only if reusing the Sites GitHub OAuth backend; otherwise prove the approved existing GitHub App-backed repository provider gives identical branch/draft restrictions and authenticated attribution. The currently documented DeepHost issue token alone does not prove approved draft-PR capability.

Before cutover: exact HTTPS release proof, actual MCP client OAuth discovery/PKCE and restart/replica state, role denial (including forged Sites headers), live discovery and read/validate parity, synthetic draft proposal/no main mutation/stale revision/uncertain recovery, an independently authorized compatible real proposal if needed, and verified rollback to unchanged Sites. Do not enable automatic deployments or configure a new callback, credential or permission under this packet.

## Local Fetch candidate

`handler.ts` implements the DeepHost Fetch signature as a factory with injected
trust and upstream boundaries; its intentionally unconfigured default returns
503. The shared Atlas hosted domain code is imported unchanged. The only exposed
application tools are published graph search, startup read, coverage KPIs, and SQL index publication metadata.
The candidate does not support OAuth endpoints, admin routes, writes, arbitrary
upstreams or auth header forwarding. Do not register or switch an MCP client to it.

`node --test backend/deephost-parity/*.test.ts` exercises protocol requests with
the actual shared read logic and synthetic auth/upstreams. This is a Fetch
integration fixture, not a deployed DeepHost worker or authentication test.

Current public DeepHost liveness and discovery were independently checked by the
coordinator: health ok, 18 catalogue tools and 13 admin tools; writes and issue
capability reported configured. Protected-resource metadata identifies the
existing /mcp and same-origin authorization service with openid/email/profile.
This supplements the historical receipt above; it does not prove signed-in
tool calls, specific release attribution or successful GitHub mutation.

## Crawl-to-index control plane rollout

1. **Read first.** `atlas_get_index_publication` checks the public pointer against its
   immutable manifest and reports the reviewed digest and row counts alongside
   main. Graph reads remain separate; `different_revision` is not a stale
   verdict because code-only releases may not change the reviewed corpus. This
   does not attest to Parquet contents, last crawl success or freshness of sources.
2. **Shadow orchestration.** Keep the current GitHub Actions and GCS path serving.
   On an approved DeepHost runtime, accept an exact reviewed-corpus revision and
   digest; record a replay-safe job receipt with a lease, bounded attempts, and
   timings. One indexing job per digest; keep the last known-good index on failure.
   Compare shadow output table schemas/row counts and a live query with the current
   index before promotion. No public pointer or review queue mutations in shadow.
3. **Move scheduling last.** A DeepHost control handler should enqueue/inspect work,
   not run a crawl or Parquet build in an MCP request. Reuse the Python jobs and
   existing object storage before deciding on new infrastructure. Start with one
   approved host and source group, record per-source outcomes and coverage deltas,
   and keep raw observations separate from reviewed publication. Enable one
   scheduler/publisher only after duplicate-delivery, expiry, failure, and rollback
   drills. Keep the existing review and draft-only write policy.

This is the proposed migration sequence, not evidence that DeepHost's deployed
runtime already supplies durable job leasing or authorized storage access.

The offline shadow gate captures the pointer generation **before** the build
and rechecks the reviewed corpus revision and digest before attempting one
conditional promotion. Tests model an older writer finishing after a newer
writer, a 412 conflict, and an acknowledged-by-readback or unknown result
after a lost response. Reconciliation never swaps in a fresh generation.
[Cloud Storage generation preconditions](https://docs.cloud.google.com/storage/docs/request-preconditions)
are the intended storage contract; the shadow tests do not contact GCS.

A cutover requires one verified writer or every writer using the same
generation precondition, and a real isolated destination drill. The reviewed
manifest and index pointer are separate objects: rereading eligibility alone
is not atomic with pointer replacement. Use one fenced promotion control
path for reviewed-corpus eligibility and pointer advancement; prove that
ordering in the isolated drill before trusting it in production. Rollback is
a separate explicit operation against the current pointer generation and an
independently verified older artifact, not a retry of superseded work.

### Stage the exact preview input

From the repository root:

```sh
stage_root="$(mktemp -d)"
node backend/deephost-parity/stage-preview.mjs "$stage_root/preview"
deephost dev --dir "$stage_root/preview" --port 4317
```

The script copies only the runtime TypeScript and shared JavaScript modules
plus the function entry and manifest. It refuses an existing directory;
it copies no repository metadata, environment files, data, credentials,
or synthetic auth adapter. It never calls DeepHost. Before auth wiring,
a request to the staged artifact must return 503 even if it claims an
identity in a header. This is deliberately not a deployable signed-in
candidate; use the approved preview auth configuration and signed-in client
acceptance before promotion. The existing Node and Sites endpoints are not
part of this artifact.

### Read-only OAuth preview binding

`createOAuthPreview` in the staged entry wires MCP discovery, a pre-registered
public client, S256 code flow, Google OIDC, and a short-lived opaque MCP read
token. Google tokens are verified for the configured client and nonce, not
accepted at MCP or forwarded upstream. The callback is bound to the initiating
browser, OAuth codes are single-use, and the token is restricted to this
preview's exact `/mcp` resource. No refresh, dynamic registration, admin or
write tools are exposed. Repeat sign-in when the 15-minute token expires.

For an approved preview, bind this factory in the function entry with its exact
HTTPS origin, pre-registered MCP client ID and redirect URI, Google client
credentials from the platform's secret bindings, the private email allowlist,
and an approved private shared state adapter implementing `OAuthStore`.
Register the exact preview origin plus `/oauth/callback` with the Google client.
`take` must read and delete atomically, even across worker replicas. Persist
only in an access-restricted shared store with TTL cleanup (5 minutes for
login, 1 minute for code, 15 minutes for access); do not use a process Map or
the public Atlas index bucket. The checked-in package still returns 503 by
default until the binding is supplied. The SQLite adapter in the test is a
local cross-worker fixture, not a hosted storage recommendation.

The test uses a mock Google exchange and a generated RSA key, the same token
verification as the existing Atlas server, and separate connections to one
temporary SQLite store. It does not prove that Google's registered preview
callback, the actual MCP client, or hosted storage is configured.

### Operator auth smoke and release acceptance

1. **Baseline the existing Node service.** From the production Atlas MCP
   URL, verify the unauthenticated `401` challenge, protected-resource
   metadata, and issuer metadata. To explicitly trigger production sign-in,
   have an OAuth-capable MCP client start its normal flow using a fresh PKCE
   verifier and its own exact callback. The current Node service supports
   dynamic registration. Do not repeat a registration when rechecking
   discovery and never log the registration secret, verifier, cookies, or
   the full Google authorization URL.
2. **Prepare a separate preview.** Confirm the exact authorized DeepHost
   app, prior release if one exists, and preview hostname before uploading.
   Use the allowlisted staged package. Bind Google credentials without
   exporting them and register the exact preview Google callback separately
   from the MCP client's callback. Wire and confirm the private shared
   store before accepting traffic. No preview binding means 503 by design.
3. **Use a pre-registered preview client.** Verify the `401` challenge
   advertises that preview's `/mcp`. Fetch both discovery documents and use
   the exact same `resource` and registered redirect URI at authorization
   and token exchange. Follow the browser's Google redirect and have the
   authorized tester complete sign-in. An HTTP 302 only proves the
   authorization step began; it says nothing about successful Google
   consent, callback, or token issuance.
4. **Verify after sign-in.** Match the returned client state, exchange the
   code once, then use the preview bearer token for `initialize`,
   `tools/list`, and one actual read. Confirm four tools, no writes, expiry,
   replay denial, and persisted login and access state after a worker restart.
   Record the provider release and sanitized result. Keep the live Node and
   Sites configurations untouched; do not promote on discovery alone.

**Recorded 30 Nov 2026, 12:09 UTC:** existing DeepHost Node endpoint returned
401 with protected-resource discovery, both metadata requests returned
200, a one-off loopback test registered via the documented mechanism (201),
and S256 authorization redirected to Google's HTTPS consent endpoint (302)
with the exact production `/oauth/callback`. Stopped at the redirect: no
Google sign-in completed and no MCP bearer token was obtained. This receipt
does not cover the TypeScript candidate or verify Google's registered
callback configuration.

The TypeScript preview also ran under the actual local DeepHost worker with
synthetic configuration: protected-resource discovery returned 200 and
authorization produced the expected Google 302 and browser-state cookie.
The redirect was not followed, and no test credentials are in the package.
