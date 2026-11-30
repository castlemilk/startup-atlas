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
application tools are published graph search, startup read, and coverage KPIs.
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
