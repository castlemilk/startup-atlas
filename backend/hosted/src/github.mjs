import { validateOpportunity, validateProvenance, parseAdditions } from '../../../scripts/catalogue-entries.mjs';
import { ServiceError, REPOSITORY, digest, readJson } from './common.mjs';
import { validateStartupRecord, mergeStartup, startupSlug } from './startup-record.mjs';
import { describeStartupRecord, startupEditIdentity, applyStartupEdit, prepareStartupEdit } from './startup-edit.mjs';

const MAX_CATALOGUE_FILE_BYTES = 2_000_000;
const CONTENTS_INLINE_LIMIT_BYTES = 1024 * 1024;
const normalize = value => value.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim();
const stable = value => Array.isArray(value) ? value.map(stable) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])])) : value;
const same = (a, b) => JSON.stringify(stable(a)) === JSON.stringify(stable(b));
const decode = value => new TextDecoder().decode(Uint8Array.from(atob(value.replace(/\s/g, '')), c => c.charCodeAt(0)));
function startupUpdate(research, record) {
  const previous = research.startups.find(item => normalize(item.name) === normalize(record.name));
  // Legacy proposals are partial upserts too. A changed evidence URL must
  // not silently inherit claims that the caller did not review/resubmit.
  for (const incoming of record.funding_rounds || []) {
    const existing = previous?.funding_rounds?.find(item => item.id === incoming.id);
    if (!existing || incoming.source === existing.source) continue;
    const inherited = Object.keys(existing).filter(key => !['id', 'source'].includes(key) && !Object.hasOwn(incoming, key));
    if (inherited.length) throw new ServiceError('SOURCE_INHERITANCE', `Funding event ${incoming.id}: keep the previous source or verify and explicitly resubmit inherited claims (${inherited.join(', ')}) with the replacement source.`);
  }
  const merged = mergeStartup(previous || {}, record);
  if (previous) merged.name = previous.name;
  // Patch limits are not record limits: keyed upserts can grow an existing array.
  validateStartupRecord(merged);
  const startups = previous ? research.startups.map(item => item === previous ? merged : item) : [...research.startups, merged];
  // The corpus review date is also a fallback for unrelated undated graph evidence.
  return { previous, merged, research: { ...research, startups } };
}
function partnerUpdate(reviewed, name, record) {
  const updated = { ...(Object.hasOwn(reviewed, name) ? reviewed[name] : {}), ...record };
  // Older site snippets must not mask a newly reviewed description in the UI.
  delete updated.site_description; delete updated.site_source; delete updated.site_checked_at;
  return { ...reviewed, [name]: updated };
}
// Optional partner-record fields beyond the four reviewed metadata fields
// (docs/KG-CONNECTIVE-TISSUE.md §3): `aliases` (other names the partner is
// known by) and `relationships` (typed links to other entities:
// {type, target, note, source} plus optional reviewed_at and the #71
// validity declaration — valid_from / valid_to / status / superseded_by —
// under the same rules the graph builder and the hosted startup record
// enforce; `member_of_network` is the first type). The coverage programme adds
// `logo` / `linkedin` (the firm's own logo asset and LinkedIn company
// page), each with a mandatory `*_source` companion naming the page the
// value was verified on — the founder photo_url/photo_source convention
// applied to firms. All six stay optional: absence is a coverage gap,
// not an invalid record.
const PARTNER_OPTIONAL_KEYS = ['aliases', 'relationships', 'logo', 'logo_source', 'linkedin', 'linkedin_source'];
const PARTNER_RELATIONSHIP_TYPES = ['member_of_network'];
const PARTNER_RELATIONSHIP_KEYS = ['type', 'target', 'note', 'source', 'reviewed_at', 'valid_from', 'valid_to', 'status', 'superseded_by'];
const PARTNER_VALIDITY_STATUSES = ['current', 'historical', 'disputed', 'unknown'];
const PARTNER_CANONICAL_ID = /^[a-z]+:[a-z0-9][a-z0-9-]*$/;
function validatePartnerOptionalFields(record) {
  if (record.aliases !== undefined && (!Array.isArray(record.aliases) || record.aliases.length > 10 || record.aliases.some(a => typeof a !== 'string' || !a.trim() || a.length > 200)))
    throw new ServiceError('VALIDATION_ERROR', 'aliases must be an array of at most 10 names of up to 200 characters.');
  const httpsUrl = value => { try { const url = new URL(value); return url.protocol === 'https:' && !!url.hostname && !url.username && !url.password && (!url.port || url.port === '443') ? url : null; } catch { return null; } };
  for (const field of ['logo', 'linkedin']) {
    if (record[field] === undefined) {
      if (record[`${field}_source`] !== undefined)
        throw new ServiceError('VALIDATION_ERROR', `${field}_source requires ${field} to be present.`);
      continue;
    }
    if (!httpsUrl(record[field]))
      throw new ServiceError('VALIDATION_ERROR', `${field} must be an HTTPS URL without credentials.`);
    if (!httpsUrl(record[`${field}_source`]))
      throw new ServiceError('VALIDATION_ERROR', `${field}_source must be an HTTPS URL without credentials naming the page ${field} was verified on.`);
  }
  if (record.linkedin !== undefined) {
    const url = httpsUrl(record.linkedin);
    const host = url.hostname.replace(/^www\./, '');
    if ((host !== 'linkedin.com' && !host.endsWith('.linkedin.com')) || !url.pathname.startsWith('/company/'))
      throw new ServiceError('VALIDATION_ERROR', 'linkedin must be the firm\'s LinkedIn company page (linkedin.com/company/…), not a personal profile.');
  }
  if (record.relationships === undefined) return;
  if (!Array.isArray(record.relationships) || record.relationships.length > 10)
    throw new ServiceError('VALIDATION_ERROR', 'relationships must be an array of at most 10 entries.');
  for (const item of record.relationships) {
    if (!item || Array.isArray(item) || typeof item !== 'object' || Object.keys(item).some(k => !PARTNER_RELATIONSHIP_KEYS.includes(k)))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship must contain only type, target, note, source and optional reviewed_at, valid_from, valid_to, status and superseded_by.');
    if (!PARTNER_RELATIONSHIP_TYPES.includes(item.type))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship type must be one of: ' + PARTNER_RELATIONSHIP_TYPES.join(', ') + '.');
    if (typeof item.target !== 'string' || !PARTNER_CANONICAL_ID.test(item.target))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship target must be a canonical entity id such as partner:draper-venture-network.');
    if (typeof item.note !== 'string' || item.note.trim().length < 8 || item.note.length > 500)
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship note must be 8–500 characters.');
    try { const url = new URL(item.source); if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || (url.port && url.port !== '443')) throw new Error(); }
    catch { throw new ServiceError('VALIDATION_ERROR', 'Each relationship source must be an HTTPS URL without credentials.'); }
    if (item.reviewed_at !== undefined && (typeof item.reviewed_at !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(item.reviewed_at) || Number.isNaN(Date.parse(item.reviewed_at + 'T00:00:00Z')) || new Date(item.reviewed_at + 'T00:00:00Z').toISOString().slice(0, 10) !== item.reviewed_at))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship reviewed_at must be a valid YYYY-MM-DD date.');
    // Validity declaration (#71): the same rules scripts/make-graph.py
    // enforces when it turns the entry into an edge — parseable bounds,
    // valid_to not before valid_from, a known status, and a non-empty
    // supersession reference. An undeclared entry stays valid and reads
    // as explicit `unknown` in the graph, never as current.
    for (const bound of ['valid_from', 'valid_to']) {
      if (item[bound] !== undefined && (typeof item[bound] !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(item[bound]) || Number.isNaN(Date.parse(item[bound] + 'T00:00:00Z')) || new Date(item[bound] + 'T00:00:00Z').toISOString().slice(0, 10) !== item[bound]))
        throw new ServiceError('VALIDATION_ERROR', `Each relationship ${bound} must be a valid YYYY-MM-DD date.`);
    }
    if (item.valid_from !== undefined && item.valid_to !== undefined && item.valid_to < item.valid_from)
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship valid_to must not precede valid_from.');
    if (item.status !== undefined && !PARTNER_VALIDITY_STATUSES.includes(item.status))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship status must be one of: ' + PARTNER_VALIDITY_STATUSES.join(', ') + '.');
    if (item.superseded_by !== undefined && (typeof item.superseded_by !== 'string' || !item.superseded_by.trim() || item.superseded_by.length > 300))
      throw new ServiceError('VALIDATION_ERROR', 'Each relationship superseded_by must be a non-empty description of up to 300 characters.');
  }
}
function validatePartnerRecord(name, record) {
  const requiredKeys = ['description', 'reviewed_at', 'source', 'website'];
  if (typeof name !== 'string' || !name.trim() || name.length > 200 || !record || Array.isArray(record) || typeof record !== 'object' || !requiredKeys.every(k => Object.hasOwn(record, k)) || Object.keys(record).some(k => !requiredKeys.includes(k) && !PARTNER_OPTIONAL_KEYS.includes(k))) throw new ServiceError('VALIDATION_ERROR', 'Provide an exact partner name and the four reviewed metadata fields.');
  validatePartnerOptionalFields(record);
  for (const field of ['website', 'source']) {
    try { const url = new URL(record[field]); if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || (url.port && url.port !== '443')) throw new Error(); }
    catch { throw new ServiceError('VALIDATION_ERROR', `${field} must be an HTTPS URL without credentials.`); }
  }
  if (typeof record.description !== 'string' || record.description.trim().length < 8 || record.description.length > 500) throw new ServiceError('VALIDATION_ERROR', 'Description must be 8–500 characters.');
  const date = record.reviewed_at;
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date) || Number.isNaN(Date.parse(date+'T00:00:00Z')) || new Date(date+'T00:00:00Z').toISOString().slice(0,10)!==date || date > new Date().toISOString().slice(0,10)) throw new ServiceError('VALIDATION_ERROR', 'Use a valid non-future review date.');
}
export class GitHubCatalogue {
  constructor(token, { fetcher = globalThis.fetch.bind(globalThis) } = {}) { this.token = token; this.fetcher = fetcher; }
  async api(suffix, { method = 'GET', body, optional = false, rawFileBytes } = {}) {
    // Repository and endpoint selection are server-owned, never an arbitrary proxy.
    const target = `https://api.github.com/repos/${REPOSITORY}${suffix}`;
    let response;
    try {
      response = await this.fetcher(target, {
        method, headers: { Accept: rawFileBytes === undefined ? 'application/vnd.github+json' : 'application/vnd.github.raw+json', Authorization: `Bearer ${this.token}`, 'Content-Type': 'application/json', 'User-Agent': 'Startup-Atlas-MCP', 'X-GitHub-Api-Version': '2026-03-10' },
        body: body ? JSON.stringify(body) : undefined, redirect: 'manual', signal: AbortSignal.timeout(15000),
      });
    } catch {
      throw new ServiceError(method === 'GET' ? 'GITHUB_UNAVAILABLE' : 'WRITE_UNCERTAIN', method === 'GET' ? 'GitHub is temporarily unavailable.' : 'GitHub did not confirm the write. Inspect the existing entry branch/PR before retrying; no automatic retry was made.', 502);
    }
    if (optional && response.status === 404) return null;
    if (response.status === 401) throw new ServiceError('CONNECT_GITHUB', 'GitHub authorization was revoked or expired. Reconnect GitHub.', 401);
    if (!response.ok) throw new ServiceError(response.status === 422 ? 'GITHUB_CONFLICT' : 'GITHUB_ERROR', `GitHub returned HTTP ${response.status}; no write was automatically retried.`, response.status === 422 ? 409 : 502);
    try {
      const value = await readJson(response, rawFileBytes ?? 3_000_000);
      if (method !== 'GET') {
        const valid = suffix === '/git/trees' || suffix === '/git/commits' ? typeof value?.sha === 'string' && value.sha.length > 0 :
          suffix === '/git/refs' ? value?.ref === body?.ref :
          suffix === '/pulls' ? new RegExp(`^https://github\\.com/${REPOSITORY}/pull/[1-9][0-9]*$`).test(value?.html_url || '') : false;
        if (!valid) throw new Error('Unconfirmed write receipt');
      }
      return value;
    }
    catch (error) {
      if (method === 'GET') throw error;
      throw new ServiceError('WRITE_UNCERTAIN', 'GitHub accepted the request but its write response could not be read. Inspect the existing branch/PR before retrying; no automatic retry was made.', 502);
    }
  }
  async file(file, ref) {
    if (!['data/catalogue.json', 'data/opportunities-added.json', 'data/partner-leads.json', 'data/partners-reviewed.json', 'data/graph.json', 'data/startup-research.json'].includes(file)) throw new ServiceError('INVALID_PATH', 'Only catalogue data files are available.');
    const endpoint = `/contents/${file}?ref=${encodeURIComponent(ref)}`;
    const value = await this.api(endpoint);
    if (value?.type === 'file' && Number.isSafeInteger(value.size) && value.size > 0 && value.size <= MAX_CATALOGUE_FILE_BYTES) {
      if (value.encoding === 'base64' && typeof value.content === 'string') return JSON.parse(decode(value.content));
      // The Contents API omits inline bytes above 1 MiB. Fetch raw JSON
      // from the same pinned endpoint, never a returned download URL.
      if (value.encoding === 'none' && value.content === '' && value.size > CONTENTS_INLINE_LIMIT_BYTES)
        return this.api(endpoint, { rawFileBytes: value.size });
    }
    throw new ServiceError('INVALID_DATA', 'Catalogue data is not a supported bounded JSON file.');
  }
  async snapshot(ref) {
    const head = ref ?? (await this.api('/git/ref/heads/main')).object.sha;
    const [catalogue, additions] = await Promise.all([this.file('data/catalogue.json', head), this.file('data/opportunities-added.json', head)]);
    parseAdditions(additions);
    if (!Array.isArray(catalogue.opportunities)) throw new ServiceError('INVALID_DATA', 'The repository catalogue is invalid.');
    const ids = new Set(catalogue.opportunities.map(x => x.id));
    for (const { entry } of additions.entries) {
      const generated = catalogue.opportunities.find(x => x.id === entry.id);
      if (generated && !same(generated, entry)) throw new ServiceError('CATALOGUE_CONFLICT', 'Resolve the generated/source catalogue conflict before adding entries.');
    }
    return { head, catalogue, additions, opportunities: [...catalogue.opportunities, ...additions.entries.filter(x => !ids.has(x.entry.id)).map(x => x.entry)] };
  }
  validate(entry, provenance) {
    validateOpportunity(entry); validateProvenance(provenance, entry);
    if (entry.checked > new Date().toISOString().slice(0, 10)) throw new ServiceError('VALIDATION_ERROR', 'checked cannot be in the future.');
  }
  inspect(current, entry, provenance) {
    const existing = current.opportunities.find(x => x.id === entry.id);
    if (existing) {
      const source = current.additions.entries.find(x => x.entry.id === entry.id);
      if (source && same(source.entry, entry) && same(source.provenance, provenance)) return 'already_present';
      throw new ServiceError('DUPLICATE_ID', `Opportunity ${entry.id} already exists. This tool never replaces entries.`);
    }
    const duplicate = current.opportunities.find(x => normalize(x.name) === normalize(entry.name) && normalize(x.org) === normalize(entry.org));
    if (duplicate) throw new ServiceError('DUPLICATE_ENTRY', `This programme already exists as ${duplicate.id}.`);
    return 'valid';
  }
  async search(query = '', limit = 20) {
    if (typeof query !== 'string' || query.length > 200 || !Number.isInteger(limit) || limit < 1 || limit > 100) throw new ServiceError('VALIDATION_ERROR', 'Use a query up to 200 characters and a limit from 1 to 100.');
    const current = await this.snapshot();
    const matches = current.opportunities.filter(x => normalize([x.id, x.name, x.org, x.summary].join(' ')).includes(normalize(query)));
    return { revision: current.head, total: matches.length, entries: matches.slice(0, limit) };
  }
  async get(id) {
    if (typeof id !== 'string' || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)) throw new ServiceError('VALIDATION_ERROR', 'Use an opportunity slug.');
    const current = await this.snapshot();
    const entry = current.opportunities.find(x => x.id === id);
    if (!entry) throw new ServiceError('NOT_FOUND', 'Opportunity not found.', 404);
    return { revision: current.head, entry, provenance: current.additions.entries.find(x => x.entry.id === id)?.provenance ?? null };
  }
  async graphSnapshot() {
    const head=(await this.api('/git/ref/heads/main')).object.sha;
    let response;
    try { response=await this.fetcher('https://castlemilk.github.io/startup-atlas/data/graph.json',{headers:{Accept:'application/json','Cache-Control':'no-cache'},redirect:'manual',signal:AbortSignal.timeout(15000)}); }
    catch { throw new ServiceError('INDEX_UNAVAILABLE','The published graph index is temporarily unavailable.',503); }
    if(!response.ok)throw new ServiceError('INDEX_UNAVAILABLE','The published graph index is temporarily unavailable.',503);
    const graph=await readJson(response,5000000);
    if (!graph || !Array.isArray(graph.entities) || !Array.isArray(graph.edges) || !Array.isArray(graph.funding_rounds) || !Array.isArray(graph.articles)) throw new ServiceError('INVALID_DATA','Graph snapshot is invalid.');
    const revision=/^[a-f0-9]{40}$/.test(graph.source_revision||'')?graph.source_revision:null;
    return {head,graph,revision};
  }
  async searchGraph(query='',limit=20,cursor) {
    if(typeof query!=='string' || query.length>200 || !Number.isInteger(limit) || limit<1 || limit>100) throw new ServiceError('VALIDATION_ERROR','Use a query up to 200 characters and a limit from 1 to 100.');
    const {head,graph,revision}=await this.graphSnapshot(); const q=normalize(query);
    const byId=new Map(graph.entities.map(entity=>[entity.id,entity]));
    const context=new Map(graph.entities.map(entity=>[entity.id,[]]));
    for(const edge of graph.edges){if(byId.has(edge.from)&&byId.has(edge.to)){context.get(edge.from).push(byId.get(edge.to).name);context.get(edge.to).push(byId.get(edge.from).name);}}
    for(const round of graph.funding_rounds)context.get(round.startup_id)?.push(round.stage||'',round.note||'');
    for(const article of graph.articles)context.get(article.startup_id)?.push(article.title||'');
    const matches=graph.entities.filter(e=>['startup','partner','provider'].includes(e.kind) && normalize([e.name,e.summary||'',...(context.get(e.id)||[])].join(' ')).includes(q));
    matches.sort((a,b)=>(normalize(a.name)===q?0:normalize(a.name).startsWith(q)?1:2)-(normalize(b.name)===q?0:normalize(b.name).startsWith(q)?1:2)||a.name.localeCompare(b.name)||a.id.localeCompare(b.id));
    // Include result order so different runtime collation cannot silently skip records.
    const fingerprint=await digest(JSON.stringify([graph,q,matches.map(e=>e.id)]));
    let offset=0;
    if(cursor!==undefined) {
      if(typeof cursor!=='string' || cursor.length>128) throw new ServiceError('VALIDATION_ERROR','Invalid graph search cursor.');
      const parts=cursor.split('.');
      if(parts.length!==2 || !/^(0|[1-9][0-9]*)$/.test(parts[0]) || !/^[A-Za-z0-9_-]{43}$/.test(parts[1])) throw new ServiceError('VALIDATION_ERROR','Invalid graph search cursor.');
      offset=Number(parts[0]);
      if(!Number.isSafeInteger(offset)) throw new ServiceError('VALIDATION_ERROR','Invalid graph search cursor.');
      if(parts[1]!==fingerprint) throw new ServiceError('STALE_CURSOR','The graph snapshot or query changed. Restart the search.');
      if(offset>matches.length) throw new ServiceError('VALIDATION_ERROR','Invalid graph search cursor.');
    }
    const next=offset+limit;
    return {revision,mainRevision:head,indexStatus:revision?(revision===head?'current':'pending_publication'):'unknown',total:matches.length,entities:matches.slice(offset,next),nextCursor:next<matches.length?`${next}.${fingerprint}`:null,note:'Published graph snapshot; links and funding are source-attributed and may be incomplete.'};
  }
  async getStartup(id) {
    if(typeof id!=='string' || !/^startup:[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id) || id.length>200) throw new ServiceError('VALIDATION_ERROR','Use a startup graph ID.');
    const {head,graph,revision}=await this.graphSnapshot(); const startup=graph.entities.find(e=>e.id===id && e.kind==='startup');
    if(!startup) throw new ServiceError('NOT_FOUND','Startup not found.',404);
    const edges=graph.edges.filter(e=>e.from===id||e.to===id); const relatedIDs=new Set(edges.map(e=>e.from===id?e.to:e.from));
    return {revision,mainRevision:head,indexStatus:revision?(revision===head?'current':'pending_publication'):'unknown',startup,relationships:edges,related_entities:graph.entities.filter(e=>relatedIDs.has(e.id)),funding_rounds:graph.funding_rounds.filter(r=>r.startup_id===id),articles:graph.articles.filter(a=>a.startup_id===id)};
  }
  async startupSnapshot() {
    const head=(await this.api('/git/ref/heads/main')).object.sha;
    const [research,graph,leads,catalogue]=await Promise.all([this.file('data/startup-research.json',head),this.file('data/graph.json',head),this.file('data/partner-leads.json',head),this.file('data/catalogue.json',head)]);
    if(!research || !Array.isArray(research.startups) || !graph || !Array.isArray(graph.entities) || !Array.isArray(leads) || !Array.isArray(catalogue?.opportunities))throw new ServiceError('INVALID_DATA','Startup research data is invalid.');
    return {head,research,graph,leads,catalogue};
  }
  inspectStartup(current,record) {
    const slug=startupSlug(record.name), id='startup:'+slug;
    const {previous,merged}=startupUpdate(current.research,record);
    const collision=current.graph.entities.find(item=>item.id===id&&normalize(item.name)!==normalize(record.name));
    if(collision)throw new ServiceError('DUPLICATE_ID','Another startup has this identifier. Resolve its identity before proposing a change.');
    for(const item of current.research.startups)if(startupSlug(item.name)===slug&&normalize(item.name)!==normalize(record.name))throw new ServiceError('DUPLICATE_ID','Another startup has this identifier. Resolve its identity before proposing a change.');
    if(!previous&&(!record.description||!record.website))throw new ServiceError('VALIDATION_ERROR','A new startup needs a description and official website.');
    const otherRounds=new Set(current.research.startups.filter(item=>item!==previous).flatMap(item=>(item.funding_rounds||[]).map(round=>round.id)));
    if((merged.funding_rounds||[]).some(round=>otherRounds.has(round.id)))throw new ServiceError('DUPLICATE_ID','A funding event ID already belongs to another startup.');
    const known=new Set(current.graph.entities.map(item=>item.id));
    for(const startup of current.research.startups)known.add('startup:'+startupSlug(startup.name));
    for(const name of current.leads)known.add('partner:'+startupSlug(name));
    for(const offer of current.catalogue.opportunities)if(typeof offer.org==='string')known.add('provider:'+startupSlug(offer.org));
    for(const provider of current.research.technology_providers||[])known.add('provider:'+startupSlug(provider.name));
    for(const relationship of merged.relationships||[])if(relationship.target_id===id||!known.has(relationship.target_id))throw new ServiceError('VALIDATION_ERROR','Relationship targets must be a different existing graph entity.');
    return {id,previous:previous||null,merged};
  }
  async validateStartup(record) {
    validateStartupRecord(record);
    const current=await this.startupSnapshot(), result=this.inspectStartup(current,record);
    return {...result,revision:current.head,persisted:false,note:'Validation checks shape and collisions; independently verify all sources before publication.'};
  }
  async getStartupRecord(id) {
    const current = await this.startupSnapshot();
    return { ...(await describeStartupRecord(current.research, id, current.head)), origin: 'repository',
      note: 'Authoritative reviewed source record at this repository commit. Publication and graph projection are separate.' };
  }
  async validateStartupEdit(edit) {
    const prepared = await prepareStartupEdit(await this.startupSnapshot(), edit);
    const { research, ...preview } = prepared;
    return { ...preview, origin: 'repository_preview',
      note: 'Review the complete merged record and source attribution. Validation checks structure and consistency, not source truth. No data was written.' };
  }
  async getStartupEditProposal(edit) {
    const intent = await startupEditIdentity(edit);
    try {
      const receipt = await this.updateProposal(intent.branch, 'data/startup-research.json',
        async original => (await applyStartupEdit(original, edit)).research, intent);
      if (!receipt) return { ...intent, status: 'not_found', published: false,
        note: 'No matching branch or pull request was observed. This read does not complete or retry a write.' };
      const research = await this.file('data/startup-research.json', receipt.headRevision);
      const record = await describeStartupRecord(research, edit.id, receipt.headRevision);
      return { ...receipt, ...record, origin: 'proposal',
        note: 'Exact proposal-head record read back after verifying the complete one-file diff, parent and PR. A draft, closed or merged PR is not proof of publication.' };
    } catch (error) {
      if (error instanceof ServiceError) error.details = { ...(error.details || {}),
        ...intent, action: 'inspect_proposal', recoveryTool: 'atlas_get_startup_edit_proposal', retryable: false };
      throw error;
    }
  }
  async proposeStartupEdit(edit, expectedRevision, validationToken) {
    const intent = await startupEditIdentity(edit);
    const invalid = (path, message) => {
      const error = new ServiceError('VALIDATION_ERROR', message);
      error.details = { path, action: 'validate_again', retryable: false };
      throw error;
    };
    if (typeof expectedRevision !== 'string' || !/^[a-f0-9]{40}$/.test(expectedRevision))
      invalid('expectedRevision', 'Use the exact repository revision returned by startup edit validation.');
    if (typeof validationToken !== 'string' || !/^[a-f0-9]{64}$/.test(validationToken))
      invalid('validationToken', 'Use the validation token returned for this exact edit and revision.');
    // Reconcile the immutable intent first. A verified receipt never creates or repairs a partial proposal.
    const existing = await this.getStartupEditProposal(edit);
    if (existing.status !== 'not_found') return existing;
    const current = await this.startupSnapshot();
    if (current.head !== expectedRevision) {
      const error = new ServiceError('STALE_REVISION', 'Repository main changed. Read the record, reconcile the intended changes, and validate again before proposing.', 409);
      error.details = { path: 'expectedRevision', expectedRevision, actualRevision: current.head,
        ...intent, action: 'read_reconcile_validate', retryable: false };
      throw error;
    }
    const prepared = await prepareStartupEdit(current, edit);
    if (prepared.validationToken !== validationToken) {
      const error = new ServiceError('VALIDATION_CONFLICT', 'The edit or validated merged record differs from the supplied validation token.', 409);
      error.details = { path: 'validationToken', ...intent, action: 'review_and_validate_again', retryable: false };
      throw error;
    }
    if (same(prepared.previous, prepared.merged)) {
      return { ...intent, status: 'already_present', ...(await describeStartupRecord(current.research, edit.id, current.head)),
        origin: 'repository', published: false, note: 'The requested values already match the repository record. No proposal was created; publication is separate.' };
    }
    let writeStarted = false;
    try {
      const parent = await this.api(`/git/commits/${current.head}`);
      writeStarted = true;
      const tree = await this.api('/git/trees', { method: 'POST', body: { base_tree: parent.tree.sha, tree: [{
        path: 'data/startup-research.json', mode: '100644', type: 'blob', content: JSON.stringify(prepared.research, null, 2) + '\n',
      }] } });
      const commit = await this.api('/git/commits', { method: 'POST', body: {
        message: `Edit sourced startup: ${prepared.merged.name}`, tree: tree.sha, parents: [current.head],
      } });
      await this.api('/git/refs', { method: 'POST', body: { ref: `refs/heads/${intent.branch}`, sha: commit.sha } });
      await this.api('/pulls', { method: 'POST', body: {
        title: `Edit sourced startup: ${prepared.merged.name}`, head: intent.branch, base: 'main', draft: true,
        body: `Updates one reviewed startup through the canonical-ID MCP edit contract.\n\n- Target: ${edit.id}\n- Base revision: ${current.head}\n- Prior record revision: ${prepared.recordRevision}\n- Intended record revision: ${prepared.nextRecordRevision}\n- Intent: ${intent.intentDigest}\n\nReview the full diff, unchanged claims and item-specific sources. Validation establishes structure, not truth. No merge or publication is performed.`,
      } });
      // Success means readback at the exact proposal head, not merely a successful POST.
      const verified = await this.getStartupEditProposal(edit);
      if (verified.status !== 'proposed' || verified.headRevision !== commit.sha || verified.recordRevision !== prepared.nextRecordRevision)
        throw new ServiceError('WRITE_UNCERTAIN', 'The proposal write did not yield the exact expected draft and record readback.', 409);
      return verified;
    } catch (error) {
      if (!writeStarted) throw error;
      // A timeout, conflict or failed readback after the first POST has a potentially partial outcome.
      const uncertain = new ServiceError('WRITE_UNCERTAIN', 'The edit proposal was not fully confirmed. Inspect its deterministic branch and PR with the read-only recovery tool before any retry.', 409);
      uncertain.details = { ...intent, baseRevision: current.head, expectedRecordRevision: prepared.nextRecordRevision,
        causeCode: error instanceof ServiceError ? error.code : 'UNCONFIRMED_RESULT',
        action: 'inspect_proposal', recoveryTool: 'atlas_get_startup_edit_proposal', retryable: false };
      throw uncertain;
    }
  }
  async proposeStartup(record,expectedRevision) {
    validateStartupRecord(record);
    if(typeof expectedRevision!=='string'||!/^[a-f0-9]{40}$/.test(expectedRevision))throw new ServiceError('VALIDATION_ERROR','Use the revision returned by validation.');
    // The intent, not main's revision, identifies a retry of the same proposal.
    const branch=`atlas-startup/${startupSlug(normalize(record.name)).slice(0,55)}-${(await digest(JSON.stringify(stable({...record,name:normalize(record.name)})))).slice(0,16).toLowerCase()}`;
    const existing=await this.updateProposal(branch,'data/startup-research.json',original=>startupUpdate(original,record).research,{id:'startup:'+startupSlug(record.name)});
    if(existing)return existing;
    const current=await this.startupSnapshot();
    if(current.head!==expectedRevision)throw new ServiceError('STALE_REVISION','Main changed. Validate the startup again before proposing.');
    const {id,previous,merged}=this.inspectStartup(current,record);
    if(previous&&same(previous,merged))return {status:'already_present',id,revision:current.head,published:false};
    const research=startupUpdate(current.research,record).research;
    const parent=await this.api(`/git/commits/${current.head}`);
    const tree=await this.api('/git/trees',{method:'POST',body:{base_tree:parent.tree.sha,tree:[{path:'data/startup-research.json',mode:'100644',type:'blob',content:JSON.stringify(research,null,2)+'\n'}]}});
    const commit=await this.api('/git/commits',{method:'POST',body:{message:`Update sourced startup: ${merged.name}`,tree:tree.sha,parents:[current.head]}});
    await this.api('/git/refs',{method:'POST',body:{ref:`refs/heads/${branch}`,sha:commit.sha}});
    const pr=await this.api('/pulls',{method:'POST',body:{title:`Update sourced startup: ${merged.name}`,head:branch,base:'main',draft:true,body:`Adds or updates one source-backed startup profile through Startup Atlas MCP.\n\n- Startup: ${merged.name}\n- Evidence: ${record.source}\n- Reviewed: ${record.reviewed_at}\n\nReview the identity, each source, funding amount, logo and diff. The graph index is rebuilt after merge and deployment.`}});
    return {status:'proposed',id,branch,pullRequest:pr.html_url,published:false,note:'The index is rebuilt after the reviewed pull request is merged and deployed.'};
  }
  async partnerSnapshot() {
    const head=(await this.api('/git/ref/heads/main')).object.sha;
    const [leads,reviewed]=await Promise.all([this.file('data/partner-leads.json',head),this.file('data/partners-reviewed.json',head)]);
    if (!Array.isArray(leads) || leads.some(name=>typeof name!=='string') || !reviewed || Array.isArray(reviewed) || typeof reviewed!=='object')
      throw new ServiceError('INVALID_DATA','Partner index data is invalid.');
    return {head,leads,reviewed};
  }
  async searchPartners(query='',limit=20) {
    if (typeof query!=='string' || query.length>200 || !Number.isInteger(limit) || limit<1 || limit>100)
      throw new ServiceError('VALIDATION_ERROR','Use a query up to 200 characters and a limit from 1 to 100.');
    const current=await this.partnerSnapshot();
    const matches=current.leads.filter(name=>{
      const record=Object.hasOwn(current.reviewed,name)?current.reviewed[name]:null;
      return normalize([name,record?.description||'',record?.website||''].join(' ')).includes(normalize(query));
    });
    return {revision:current.head,total:matches.length,partners:matches.slice(0,limit).map(name=>({name,record:Object.hasOwn(current.reviewed,name)?current.reviewed[name]:null})),note:'A directory lead does not establish a provider partnership or eligibility.'};
  }
  async getPartner(name) {
    if (typeof name!=='string' || !name.trim() || name.length>200) throw new ServiceError('VALIDATION_ERROR','Use an exact partner name.');
    const current=await this.partnerSnapshot();
    if (!current.leads.includes(name)) throw new ServiceError('NOT_FOUND','Partner not found.',404);
    return {revision:current.head,name,record:Object.hasOwn(current.reviewed,name)?current.reviewed[name]:null,note:'A directory lead does not establish a provider partnership or eligibility.'};
  }
  async validatePartner(name, record) {
    validatePartnerRecord(name, record);
    const current = await this.partnerSnapshot();
    if (!current.leads.includes(name)) throw new ServiceError('NOT_FOUND', 'Partner not found.', 404);
    return { name, record, previous: Object.hasOwn(current.reviewed, name) ? current.reviewed[name] : null, revision: current.head, persisted: false };
  }
  async proposePartner(name, record, expectedRevision) {
    validatePartnerRecord(name, record);
    if (typeof expectedRevision !== 'string' || !/^[a-f0-9]{40}$/.test(expectedRevision)) throw new ServiceError('VALIDATION_ERROR', 'Use the revision returned by validation.');
    const branch = `atlas-partner/${(await digest(name)).slice(0,12).toLowerCase()}-${(await digest(JSON.stringify(stable({ name, record })))).slice(0,16).toLowerCase()}`;
    const existing = await this.updateProposal(branch, 'data/partners-reviewed.json', original => partnerUpdate(original, name, record), { name });
    if (existing) return existing;
    const current = await this.partnerSnapshot();
    if (current.head !== expectedRevision) throw new ServiceError('STALE_REVISION', 'Main changed. Validate again before proposing an update.');
    if (!current.leads.includes(name)) throw new ServiceError('NOT_FOUND', 'Partner not found.', 404);
    const reviewed = partnerUpdate(current.reviewed, name, record);
    if (same(current.reviewed, reviewed)) return { status: 'already_present', name, revision: current.head, published: false };
    const parent = await this.api(`/git/commits/${current.head}`);
    const tree = await this.api('/git/trees', { method: 'POST', body: { base_tree: parent.tree.sha, tree: [{ path: 'data/partners-reviewed.json', mode: '100644', type: 'blob', content: JSON.stringify(reviewed, null, 2) + '\n' }] } });
    const commit = await this.api('/git/commits', { method: 'POST', body: { message: `Update reviewed partner: ${name}`, tree: tree.sha, parents: [current.head] } });
    await this.api('/git/refs', { method: 'POST', body: { ref: `refs/heads/${branch}`, sha: commit.sha } });
    const pr = await this.api('/pulls', { method: 'POST', body: { title: `Update reviewed partner: ${name}`, head: branch, base: 'main', draft: true, body: `Updates one reviewed partner record.\n\n- Partner: ${name}\n- Evidence: ${record.source}\n- Reviewed: ${record.reviewed_at}\n\nReview the source, identity and diff before merging. This proposal does not publish the site.` } });
    return { status: 'proposed', name, branch, pullRequest: pr.html_url, published: false };
  }
  async updateProposal(branch, file, apply, receipt) {
    const ref = await this.api(`/git/ref/heads/${branch}`, { optional: true });
    const conflict = () => { throw new ServiceError('BRANCH_CONFLICT', `The existing proposal ${branch} could not be verified as exactly this one-file update. Inspect it manually; no write was made.`, 409); };
    const prs = await this.api(`/pulls?state=all&head=${encodeURIComponent(`${REPOSITORY.split('/')[0]}:${branch}`)}&per_page=100`);
    if (!Array.isArray(prs) || prs.length > 1) conflict();
    if (!ref) {
      if (prs.length) throw new ServiceError('WRITE_UNCERTAIN', `A pull request for ${branch} exists but its branch is unavailable. Inspect it manually; no write was replayed or completed.`, 409);
      return null;
    }
    const tip = ref.object?.sha;
    if (!/^[a-f0-9]{40}$/.test(tip || '')) conflict();
    const commit = await this.api(`/git/commits/${tip}`);
    if (commit.parents?.length !== 1 || !/^[a-f0-9]{40}$/.test(commit.parents[0].sha || '')) conflict();
    const parent = commit.parents[0].sha;
    const main = (await this.api('/git/ref/heads/main')).object.sha;
    const ancestry = await this.api(`/compare/${parent}...${main}`);
    if (!['ahead', 'identical'].includes(ancestry.status)) conflict();
    const comparison = await this.api(`/compare/${parent}...${tip}`);
    if (comparison.total_commits !== 1 || comparison.files?.length !== 1 || comparison.files[0].filename !== file || comparison.files[0].status !== 'modified') conflict();
    const [original, proposed] = await Promise.all([this.file(file, parent), this.file(file, tip)]);
    let expected;
    try { expected = await apply(original); } catch { conflict(); }
    if (same(original, proposed) || !same(proposed, expected)) conflict();
    if (!prs.length) throw new ServiceError('WRITE_UNCERTAIN', `The matching proposal branch ${branch} exists without a confirmed pull request. Inspect it manually; no write was replayed or completed.`, 409);
    const pr = prs[0];
    if (pr.head?.ref !== branch || pr.head.sha !== tip || pr.head.repo?.full_name !== REPOSITORY || pr.base?.ref !== 'main' || pr.base.repo?.full_name !== REPOSITORY ||
        !['open', 'closed'].includes(pr.state) || (pr.merged_at && pr.state !== 'closed') || !new RegExp(`^https://github\\.com/${REPOSITORY}/pull/[1-9][0-9]*$`).test(pr.html_url || '')) conflict();
    return { status: pr.merged_at ? 'merged' : pr.state === 'closed' ? 'closed' : 'proposed', ...receipt,
      branch, baseRevision: parent, headRevision: tip, mainRevision: main, sourceFile: file,
      pullRequest: pr.html_url, published: false, note: 'Verified existing proposal; no write was replayed. Deployment status is separate.' };
  }
  async validateCandidate(entry, provenance) {
    this.validate(entry, provenance);
    const current = await this.snapshot();
    return { status: this.inspect(current, entry, provenance), revision: current.head, persisted: false };
  }
  async proposal(branch, entry, provenance) {
    const ref = await this.api(`/git/ref/heads/${branch}`, { optional: true });
    if (!ref) return null;
    const current = await this.snapshot(ref.object.sha);
    if (this.inspect(current, entry, provenance) !== 'already_present') throw new ServiceError('BRANCH_CONFLICT', 'The existing proposal branch does not match this entry.');
    const commit = await this.api(`/git/commits/${ref.object.sha}`);
    if (commit.parents?.length !== 1) throw new ServiceError('BRANCH_CONFLICT', 'The proposal branch has unexpected commit history.');
    const parent = commit.parents[0].sha;
    const main = (await this.api('/git/ref/heads/main')).object.sha;
    const ancestry = await this.api(`/compare/${parent}...${main}`);
    if (!['ahead', 'identical'].includes(ancestry.status)) throw new ServiceError('BRANCH_CONFLICT', 'The proposal is based on unrelated history. Review it manually.');
    const comparison = await this.api(`/compare/${parent}...${ref.object.sha}`);
    const files = comparison.files?.map(file => file.filename).sort();
    if (comparison.total_commits !== 1 || !same(files, ['data/catalogue.json', 'data/opportunities-added.json']) || comparison.files.some(file => file.status !== 'modified')) {
      throw new ServiceError('BRANCH_CONFLICT', 'The proposal contains unexpected changes. Review it manually; no pull request was created.');
    }
    const original = await this.snapshot(parent);
    const last = current.additions.entries.at(-1);
    if (current.additions.entries.length !== original.additions.entries.length + 1 ||
        !same(current.additions, { ...original.additions, entries: [...original.additions.entries, last] }) ||
        !same(last.entry, entry) || !same(last.provenance, provenance) ||
        !same(current.catalogue, { ...original.catalogue, opportunities: [...original.opportunities, entry] })) {
      throw new ServiceError('BRANCH_CONFLICT', 'The proposal is not exactly one additive catalogue change. Review it manually.');
    }
    const prs = await this.api(`/pulls?state=all&head=${encodeURIComponent(`castlemilk:${branch}`)}&base=main&per_page=100`);
    if (prs.length > 1) throw new ServiceError('BRANCH_CONFLICT', 'Multiple pull requests exist for this proposal; review them in GitHub.');
    if (prs.length === 1) {
      const pr = prs[0];
      return { status: pr.merged_at ? 'merged' : pr.state === 'closed' ? 'closed' : 'proposed', id: entry.id, branch, pullRequest: pr.html_url, published: false, note: 'GitHub Pages deployment status is separate; this MCP does not merge or publish.' };
    }
    return { branchOnly: true };
  }
  async add(entry, provenance, expectedRevision) {
    this.validate(entry, provenance);
    if (typeof expectedRevision !== 'string' || !/^[a-f0-9]{40}$/.test(expectedRevision)) throw new ServiceError('VALIDATION_ERROR', 'Use the exact revision returned by validation.');
    const hash = (await digest(JSON.stringify(stable({ entry, provenance })))).slice(0, 16).toLowerCase();
    const branch = `atlas-entry/${entry.id}-${hash}`;
    const existing = await this.proposal(branch, entry, provenance);
    if (existing && !existing.branchOnly) return existing;
    if (!existing) {
      const current = await this.snapshot();
      if (this.inspect(current, entry, provenance) === 'already_present') return { status: 'already_present', id: entry.id, revision: current.head, published: false };
      if (current.head !== expectedRevision) throw new ServiceError('STALE_REVISION', 'Main changed. Search and validate again before creating the entry.');
      const additions = { ...current.additions, entries: [...current.additions.entries, { entry, provenance, addedAt: new Date().toISOString() }] };
      const catalogue = { ...current.catalogue, opportunities: [...current.opportunities, entry] };
      const parent = await this.api(`/git/commits/${current.head}`);
      const tree = await this.api('/git/trees', { method: 'POST', body: { base_tree: parent.tree.sha, tree: [
        { path: 'data/opportunities-added.json', mode: '100644', type: 'blob', content: JSON.stringify(additions, null, 2) + '\n' },
        { path: 'data/catalogue.json', mode: '100644', type: 'blob', content: JSON.stringify(catalogue, null, 2) + '\n' },
      ] } });
      const commit = await this.api('/git/commits', { method: 'POST', body: { message: `Add sourced opportunity: ${entry.name}`, tree: tree.sha, parents: [current.head] } });
      try { await this.api('/git/refs', { method: 'POST', body: { ref: `refs/heads/${branch}`, sha: commit.sha } }); }
      catch (error) {
        // A competing request may have created this deterministic branch. Inspect, never force-update.
        if (error.code !== 'GITHUB_CONFLICT') throw error;
        const recovered = await this.proposal(branch, entry, provenance);
        if (!recovered) throw error;
        if (!recovered.branchOnly) return recovered;
      }
    }
    let pr;
    try {
      pr = await this.api('/pulls', { method: 'POST', body: {
        title: `Add sourced opportunity: ${entry.name}`, head: branch, base: 'main', draft: true,
        body: `Adds one source-backed opportunity through Startup Atlas MCP.\n\n- Entry: ${entry.id}\n- Primary source: ${entry.url}\n- Research date: ${entry.checked}\n\nReview the two catalogue data files and CI. This action does not merge the PR or publish the site.`,
      } });
    } catch (error) {
      if (error.code !== 'GITHUB_CONFLICT') throw error;
      const recovered = await this.proposal(branch, entry, provenance);
      if (!recovered || recovered.branchOnly) throw error;
      return recovered;
    }
    return { status: 'proposed', id: entry.id, branch, pullRequest: pr.html_url, published: false, note: 'Review the draft PR and CI before merging through the existing release workflow.' };
  }
}
