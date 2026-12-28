import { readFileSync } from 'node:fs';

// Offline gate: it consumes reviewed evidence, does not make any HTTP calls.
const liveSites = [
  'atlas_add_opportunity', 'atlas_get_connection', 'atlas_get_coverage_kpis',
  'atlas_get_opportunity', 'atlas_get_partner', 'atlas_get_startup',
  'atlas_propose_partner', 'atlas_propose_startup', 'atlas_search_graph',
  'atlas_search_opportunities', 'atlas_search_partners', 'atlas_validate_opportunity',
  'atlas_validate_partner', 'atlas_validate_startup',
] as const;
const sourceOnly = ['atlas_get_startup_record', 'atlas_validate_startup_edit',
  'atlas_propose_startup_edit', 'atlas_get_startup_edit_proposal'] as const;
const writes = new Set<string>(['atlas_add_opportunity', 'atlas_propose_partner',
  'atlas_propose_startup', 'atlas_propose_startup_edit']);
const checks = ['served_release', 'oauth_discovery', 'oauth_login_and_refresh',
  'reject_unauthorized', 'reject_client_supplied_sites_identity', 'deny_writer_without_allowlist',
  'no_local_or_direct_main_mutation_for_proposals',
  'revision_conflict', 'uncertain_write_recovery', 'retained_state',
  'rollback_path'] as const;
type Observation = { status?: string; evidence?: string; effect?: string; revision?: string };
type Packet = { candidateRevision?: string; baseline?: string;
  checks?: Record<string,Observation>; tools?: Record<string,Observation> };
function verified(o: Observation | undefined, revision: string | undefined): boolean {
  return o?.status === 'verified' && o.revision === revision && typeof o.evidence === 'string' && Boolean(o.evidence.trim());
}
export function evaluate(input: unknown, target: 'live' | 'source' = 'live') {
  const p = (input ?? {}) as Packet;
  const blockers: string[] = [];
  if (!/^[a-f0-9]{40}$/.test(p.candidateRevision ?? '')) blockers.push('exact candidate source revision absent');
  if (typeof p.baseline !== 'string' || !p.baseline.trim()) blockers.push('current deployed baseline receipt absent');
  for (const name of checks) {
    if (!verified(p.checks?.[name], p.candidateRevision)) blockers.push('check not verified: ' + name);
  }
  for (const name of target === 'source' ? [...liveSites, ...sourceOnly] : liveSites) {
    const tool = p.tools?.[name];
    if (!verified(tool, p.candidateRevision)) blockers.push('tool not verified: ' + name);
    if (writes.has(name) && tool?.effect !== 'draft-pr') blockers.push('draft-PR effect not verified: ' + name);
  }
  return { eligible: blockers.length === 0, target, blockers };
}
if (import.meta.main) {
  try {
    const [path, target = 'live', ...rest] = process.argv.slice(2);
    if (!path || rest.length || !['live', 'source'].includes(target)) throw new Error();
    const result = evaluate(JSON.parse(readFileSync(path, 'utf8')), target as 'live' | 'source');
    console.log(JSON.stringify(result, null, 2));
    process.exitCode = result.eligible ? 0 : 1;
  } catch {
    console.error('Usage: node gate.ts <reviewed-evidence.json> [live|source]');
    process.exitCode = 2;
  }
}
