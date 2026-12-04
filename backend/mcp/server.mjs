#!/usr/bin/env node
import path from 'node:path';
import { createHash } from 'node:crypto';
import { lstat, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { CatalogueStore } from './store.mjs';
import { PartnerStore } from './partners.mjs';
import { StartupStore } from './startups.mjs';
import { CrawlRegistry, CRAWL_MODES, CRAWL_STATUSES } from './crawls.mjs';
import { getIndexSync } from './index-sync.mjs';
import { CrawlStatus } from './crawl-status.mjs';
import { GitHubIssuesClient, DEFAULT_GITHUB_REPO } from './github-issues.mjs';
import { startupEditSchema, startupIdSchema } from '../hosted/src/startup-edit.mjs';
import { EntryError, opportunitySchema, provenanceSchema } from '../../scripts/catalogue-entries.mjs';

import { coverageKpiDescription, coverageKpiSchema, getCoverageKpis } from '../hosted/src/coverage-kpis.mjs';

const readonly = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const schema = properties => ({ type: 'object', properties, additionalProperties: false });
const candidate = { entry: opportunitySchema, provenance: provenanceSchema };
const partnerName={type:'string',minLength:1,maxLength:200};
const amountNumber={anyOf:[{type:'number',minimum:0},{type:'object',additionalProperties:false,required:['low','high'],properties:{low:{type:'number',minimum:0},high:{type:'number',minimum:0}}}]};
const partnerAmount={type:'object',additionalProperties:false,required:['original','currency','value','qualifier','assumption','usd','usd_display','rate','rate_date','rate_source','status'],properties:{original:{type:'string',minLength:1,maxLength:200},currency:{type:['string','null'],enum:['AUD','USD','EUR','GBP','JPY','SGD','CAD','NZD','HKD','CNY','INR',null]},value:{anyOf:[...amountNumber.anyOf,{type:'null'}]},qualifier:{type:['string','null'],enum:['approximate','minimum','maximum',null]},assumption:{type:['string','null'],maxLength:200},usd:{anyOf:[...amountNumber.anyOf,{type:'null'}]},usd_display:{type:['string','null'],maxLength:40},rate:{type:['number','null'],exclusiveMinimum:0},rate_date:{type:['string','null'],pattern:'^[0-9]{4}-[0-9]{2}-[0-9]{2}$'},rate_source:{type:['string','null'],enum:['frankfurter-live','fallback-table','no-rates',null]},status:{type:'string',enum:['converted','assumed','ambiguous','unconverted','unparsed']}}};
const partnerRecord={type:'object',additionalProperties:false,required:['website','description','source','reviewed_at'],properties:{website:{type:'string',format:'uri'},description:{type:'string',minLength:8,maxLength:500},source:{type:'string',format:'uri'},reviewed_at:{type:'string',pattern:'^[0-9]{4}-[0-9]{2}-[0-9]{2}$'},amounts:{type:'array',maxItems:10,items:partnerAmount}}};
const tools = [
  { name:'atlas_get_index_sync', description:'Compare this MCP server checkout’s reviewed file bytes with the current public SQL index manifest. A match is content parity, not proof that Pages or GitHub main is at the same revision. A difference has no implied direction. Read-only; no publication or crawl.', inputSchema:schema({}), annotations:{...readonly,openWorldHint:true} },
  { name:'atlas_get_coverage_kpis', description:coverageKpiDescription + ' Uses the generated checkout graph, not production.', inputSchema:coverageKpiSchema, annotations:readonly },
  { name:'atlas_search_startup_records', description:'Search authoritative startup records in this local checkout. Returns local snapshot and record digests; does not fetch sources or read the published graph.', inputSchema:schema({query:{type:'string',maxLength:200},limit:{type:'integer',minimum:1,maximum:100}}), annotations:readonly },
  { name:'atlas_get_startup_record', description:'Read the complete editable source record by canonical startup ID from this local checkout. Its digest is an edit precondition, not a published revision.', inputSchema:{...schema({id:startupIdSchema}),required:['id']}, annotations:readonly },
  { name:'atlas_validate_startup_edit', description:'Preview a canonical-ID startup edit against its record digest and this local snapshot. Validates structure, merged limits and source inheritance, not source truth. Nothing is persisted.', inputSchema:{...schema({edit:startupEditSchema}),required:['edit']}, annotations:readonly },
  { name:'atlas_apply_startup_edit', description:'Apply a validated startup edit to this local checkout only. Requires --write, the exact local revision and validation token; uses the shared write lock and returns authoritative readback. Never commits, pushes, merges or publishes. Inspect an uncertain result before another write.', inputSchema:{...schema({edit:startupEditSchema,expectedRevision:{type:'string',pattern:'^[a-f0-9]{64}$'},validationToken:{type:'string',pattern:'^[a-f0-9]{64}$'}}),required:['edit','expectedRevision','validationToken']}, annotations:{...readonly,readOnlyHint:false,idempotentHint:false} },
  { name:'atlas_search_partners', description:'Search existing partner leads and reviewed metadata; a name is not proof of a provider relationship.', inputSchema:schema({query:{type:'string',maxLength:200},limit:{type:'integer',minimum:1,maximum:100}}), annotations:readonly },
  { name:'atlas_get_partner', description:'Get one exact existing partner name and its reviewed metadata.', inputSchema:{...schema({name:partnerName}),required:['name']}, annotations:readonly },
  { name:'atlas_validate_partner', description:'Validate reviewed partner metadata and return its current revision; this does not independently verify claims.', inputSchema:{...schema({name:partnerName,record:partnerRecord}),required:['name','record']}, annotations:readonly },
  { name:'atlas_upsert_partner', description:'Add or update reviewed metadata for an existing partner lead. Requires --write and a fresh validated revision; no automatic publication.', inputSchema:{...schema({name:partnerName,record:partnerRecord,expectedRevision:{type:'string',pattern:'^[a-f0-9]{64}$'}}),required:['name','record','expectedRevision']}, annotations:{...readonly,readOnlyHint:false,idempotentHint:false} },
  { name: 'atlas_get_catalogue_info', description: 'Get the catalogue revision, entry categories, write mode, publication workflow and evidence requirements. Local data only; no source fetching.', inputSchema: schema({}), annotations: readonly },
  { name: 'atlas_search_opportunities', description: 'Search existing Startup Atlas opportunities before proposing an addition. Includes local additions awaiting publication.', inputSchema: schema({ query: { type: 'string', maxLength: 200 }, limit: { type: 'integer', minimum: 1, maximum: 100 } }), annotations: readonly },
  { name: 'atlas_get_opportunity', description: 'Read a full opportunity and, for MCP additions, its recorded provenance.', inputSchema: { ...schema({ id: { type: 'string', pattern: '^[a-z0-9]+(?:-[a-z0-9]+)*$' } }), required: ['id'] }, annotations: readonly },
  { name: 'atlas_validate_opportunity', description: 'Validate a proposed public opportunity, provenance, dates, HTTPS links, geography and duplicates without writing. Returns expectedRevision for adding. This validates structure, not the truth of source claims.', inputSchema: { ...schema(candidate), required: ['entry', 'provenance'] }, annotations: readonly },
  { name: 'atlas_add_opportunity', description: 'Persist one reviewed opportunity in this local repository. Requires --write and the revision returned by validation. Add-only and safe to retry with identical content. Never commits, pushes, publishes, fetches sources or changes existing entries. Do not include private application details.', inputSchema: { ...schema({ ...candidate, expectedRevision: { type: 'string', pattern: '^[a-f0-9]{64}$' } }), required: ['entry', 'provenance', 'expectedRevision'] }, annotations: { ...readonly, readOnlyHint: false } },
  { name: 'atlas_list_crawl_runs', description: 'List recorded crawl runs from data/crawl-runs.json, optionally filtered by mode, source, status or start date. Read-only; the registry is advisory and never triggers a crawl.', inputSchema: schema({ mode: { type: 'string', enum: CRAWL_MODES }, source_id: { type: 'string', maxLength: 200 }, status: { type: 'string', enum: CRAWL_STATUSES }, since: { type: 'string', maxLength: 100 }, limit: { type: 'integer', minimum: 1, maximum: 100 } }), annotations: readonly },
  { name: 'atlas_get_crawl_run', description: 'Read the full record for one crawl run ID, including its outcome, coverage reference and linked publication PR.', inputSchema: { ...schema({ run_id: { type: 'string', pattern: '^crawl-[0-9]{8}-[a-z0-9-]+-[0-9]{2}$' } }), required: ['run_id'] }, annotations: readonly },
  { name: 'atlas_get_crawl_claims', description: 'List current crawl claims per source, derived from claimed and running runs. A claim whose lease has expired is reported as stale, never as live.', inputSchema: schema({ mode: { type: 'string', enum: CRAWL_MODES }, source_id: { type: 'string', maxLength: 200 } }), annotations: readonly },
  { name: 'atlas_crawl_status', description: 'Live crawl progress from the record the crawl itself publishes while it runs (crawl-progress.json in the public index bucket): per-mode sources done/total, candidates so far, current mode/source and heartbeat age. When no crawl is running, returns the last completed run summary. A stale heartbeat is flagged, never reclassified as failed; when the record is unreachable the state is "unknown", never invented.', inputSchema: schema({ include_modes: { type: 'boolean' } }), annotations: readonly },
  { name: 'atlas_create_issue', description: 'File a GitHub issue in the Startup Atlas repository (default castlemilk/startup-atlas) through the GitHub API, so the loop can populate issues itself. Requires --write and a configured ATLAS_GITHUB_TOKEN. Create-only: it never edits, closes or deletes an issue. With dedup_key it first searches for an open issue carrying the [kpi-backlog:KEY] marker and returns that issue instead of filing a duplicate. Never retries a create, so a failed call is never silently doubled.', inputSchema: { ...schema({ repo: { type: 'string', pattern: '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$', maxLength: 200 }, title: { type: 'string', minLength: 1, maxLength: 200 }, body: { type: 'string', minLength: 1, maxLength: 65536 }, labels: { type: 'array', maxItems: 10, items: { type: 'string', minLength: 1, maxLength: 50 } }, dedup_key: { type: 'string', pattern: '^[A-Z]+[0-9]+(-[a-z])?$' } }), required: ['title', 'body'] }, annotations: { ...readonly, readOnlyHint: false, idempotentHint: false } },
];

// Parsed data/graph.json for atlas_get_coverage_kpis, keyed by the
// file's inode/size/mtime (see the call site in createServer).
let coverageGraphCache = null;

export const CATALOGUE_TOOL_COUNT = tools.length;
export const WRITE_TOOLS = ['atlas_apply_startup_edit', 'atlas_upsert_partner', 'atlas_add_opportunity', 'atlas_create_issue'];

export function createServer(store, options = {}) {
  const partners = new PartnerStore(store.root, {writeEnabled:store.writeEnabled});
  const startups = new StartupStore(store.root, {writeEnabled:store.writeEnabled});
  const crawls = new CrawlRegistry(store.root);
  const crawlStatus = options.crawlStatus ?? new CrawlStatus({ fetchImpl: options.crawlStatusFetch ?? fetch });
  // GitHub issue filing: the real client reads its token from
  // ATLAS_GITHUB_TOKEN (passed in as options.githubToken). Tests may
  // inject a fake client as options.githubIssues instead; either way
  // the token never appears in a tool response or a log line.
  const githubIssues = options.githubIssues ?? new GitHubIssuesClient({ token: options.githubToken ?? '', fetchImpl: options.githubFetch ?? fetch });
  const server = new Server({ name: 'startup-atlas', version: '1.0.0' }, { capabilities: { tools: {} } });
  server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools }));
  server.setRequestHandler(CallToolRequestSchema, async ({ params }, extra) => {
    try {
      const tool = tools.find(item => item.name === params.name);
      if (!tool) throw new EntryError('UNKNOWN_TOOL', `Unknown tool ${params.name}`);
      // The HTTP server supplies a write authorizer that checks the caller's
      // authenticated identity; stdio has no caller identity, so --write alone
      // decides there. A denied write never reaches the stores.
      if (WRITE_TOOLS.includes(params.name) && typeof options.writeAuthorizer === 'function') {
        const allowed = await options.writeAuthorizer(extra?.authInfo, params.name);
        if (!allowed) throw new EntryError('WRITE_FORBIDDEN', 'This Google account is not allowed to write through the HTTP MCP server.');
      }
      const args = params.arguments ?? {};
      if (!args || typeof args !== 'object' || Array.isArray(args)) throw new EntryError('VALIDATION_ERROR', 'Tool arguments must be an object.');
      for (const key of Object.keys(args)) if (!Object.hasOwn(tool.inputSchema.properties, key)) throw new EntryError('VALIDATION_ERROR', `Unexpected argument: ${key}`);
      let result;
      switch (params.name) {
        case 'atlas_get_index_sync': result = await getIndexSync(store.root, options.indexSyncFetch); break;
        case 'atlas_get_coverage_kpis': {
          const file=path.join(store.root,'data/graph.json');
          const info=await lstat(file);
          if(!info.isFile()||info.isSymbolicLink()||info.size>5_000_000)throw new EntryError('INVALID_DATA','Expected a bounded regular generated graph file.');
          // Cache the parsed graph keyed by the file's inode/size/mtime:
          // the graph is ~2.4 MB, and re-reading + re-parsing it on every
          // call blocks the event loop. Any rewrite changes the key.
          const key=`${info.ino}:${info.size}:${info.mtimeMs}`;
          if (coverageGraphCache?.key===key) {
            result=await getCoverageKpis({graph:coverageGraphCache.graph,revision:coverageGraphCache.revision,snapshotType:'checkout'},args);
            break;
          }
          const bytes=await readFile(file);
          if(bytes.length>5_000_000)throw new EntryError('INVALID_DATA','Generated graph exceeds the size limit.');
          const revision='sha256:'+createHash('sha256').update(bytes).digest('hex');
          const graph=JSON.parse(bytes);
          // Cache only when the file held still while it was read, so a
          // mid-read rewrite can never pin new content under an old key.
          const after=await lstat(file).catch(()=>null);
          if (after && `${after.ino}:${after.size}:${after.mtimeMs}`===key) coverageGraphCache={key,graph,revision};
          result=await getCoverageKpis({graph,revision,snapshotType:'checkout'},args);
          break;
        }
        case 'atlas_search_startup_records': result = await startups.search(args.query ?? '',args.limit ?? 20); break;
        case 'atlas_get_startup_record': result = await startups.get(args.id); break;
        case 'atlas_validate_startup_edit': result = await startups.validate(args.edit); break;
        case 'atlas_apply_startup_edit': result = await startups.apply(args.edit,args.expectedRevision,args.validationToken); break;
        case 'atlas_search_partners': result = await partners.search(args.query ?? '',args.limit ?? 20); break;
        case 'atlas_get_partner': result = await partners.get(args.name); break;
        case 'atlas_validate_partner': result = await partners.validate(args.name,args.record); break;
        case 'atlas_upsert_partner': result = await partners.upsert(args.name,args.record,args.expectedRevision); break;
        case 'atlas_get_catalogue_info': result = await store.info(); break;
        case 'atlas_search_opportunities': result = await store.search(args.query ?? '', args.limit ?? 20); break;
        case 'atlas_get_opportunity': result = await store.get(args.id); break;
        case 'atlas_validate_opportunity': result = await store.validate(args.entry, args.provenance); break;
        case 'atlas_add_opportunity': result = await store.add(args.entry, args.provenance, args.expectedRevision); break;
        case 'atlas_list_crawl_runs': result = await crawls.list(args); break;
        case 'atlas_get_crawl_run': result = await crawls.get(args.run_id); break;
        case 'atlas_get_crawl_claims': result = await crawls.claims(args); break;
        case 'atlas_crawl_status': result = await crawlStatus.status(args); break;
        case 'atlas_create_issue': {
          // Same gate as the other write tools, but checked here rather
          // than in a store: filing an issue touches GitHub, not the
          // local checkout, so no store can report READ_ONLY for it.
          if (!store.writeEnabled) throw new EntryError('READ_ONLY', 'Writes are disabled. Restart this local server with --write only when repository edits are intended.');
          result = await githubIssues.createIssue({ repo: args.repo ?? DEFAULT_GITHUB_REPO, title: args.title, body: args.body, labels: args.labels ?? [], dedupKey: args.dedup_key ?? null });
          break;
        }
      }
      return { content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result };
    } catch (error) {
      const code = error instanceof EntryError ? error.code : 'STORAGE_ERROR';
      // Filesystem errors can contain local paths; keep them off the tool output.
      const message = error instanceof EntryError ? error.message : 'Could not read or persist this catalogue. Inspect the local repository and server stderr; do not assume the write succeeded.';
      if (!(error instanceof EntryError)) console.error(error.message);
      const result = { code, message, ...(error instanceof EntryError && error.details ? { details: error.details } : {}) };
      return { isError: true, content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result };
    }
  });
  return server;
}

async function main() {
  let root = fileURLToPath(new URL('../../', import.meta.url));
  let writeEnabled = false;
  const args = process.argv.slice(2);
  for (let index = 0; index < args.length; index++) {
    if (args[index] === '--write') writeEnabled = true;
    else if (args[index] === '--repo' && args[index + 1] && !args[index + 1].startsWith('--')) root = path.resolve(args[++index]);
    else throw new Error('Usage: node backend/mcp/server.mjs [--repo /absolute/path/to/startup-atlas] [--write]');
  }
  const store = new CatalogueStore(root, { writeEnabled });
  await store.snapshot(); // Fail before advertising tools if the repository is unusable.
  // ATLAS_GITHUB_TOKEN (if set) enables atlas_create_issue; without it
  // the tool reports GITHUB_TOKEN_MISSING. The token is never logged.
  await createServer(store, { githubToken: process.env.ATLAS_GITHUB_TOKEN ?? '' }).connect(new StdioServerTransport());
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(error => { console.error(error.message); process.exitCode = 1; });
}
