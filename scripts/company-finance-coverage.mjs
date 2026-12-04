// Use the same predicates as the treemap; no separate approximation in CI.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { companyLocationFacts, indexCompanies } from '../web/atlas-exploration.js';
import { sourceUrl } from '../web/logic.js';
import { comparableEvent, fundingPlotGaps } from '../web/treemap-model.js';

export function inventory(graph) {
  const dimensions = indexCompanies(graph);
  const rounds = new Map();
  const recorded = new Map();
  const unplottable = new Map();
  for (const round of graph.funding_rounds ?? []) {
    if (!dimensions.has(round.startup_id)) continue;
    const hasId = typeof round.id === 'string' && round.id.trim();
    const plottable = comparableEvent(round, 'funding');
    if (hasId) {
      if (!recorded.has(round.startup_id)) recorded.set(round.startup_id, new Set());
      recorded.get(round.startup_id).add(round.id);
      if (!plottable) {
        if (!unplottable.has(round.startup_id)) unplottable.set(round.startup_id, new Set());
        unplottable.get(round.startup_id).add(round.id);
      }
    }
    if (!plottable) continue;
    if (!rounds.has(round.startup_id)) rounds.set(round.startup_id, new Map());
    const companyRounds = rounds.get(round.startup_id);
    if (!companyRounds.has(round.currency)) companyRounds.set(round.currency, new Set());
    if (hasId) {
      companyRounds.get(round.currency).add(round.id);
    }
  }
  return new Map([...dimensions].map(([id, {country}]) => {
    const roundIds = rounds.get(id) ?? new Map();
    return [id, {country, currencies:[...roundIds.keys()].sort(), roundIds,
      recordedRoundIds: recorded.get(id) ?? new Set(),
      unplottableRoundIds: unplottable.get(id) ?? new Set()}];
  }));
}

export function gapScopes(companies) {
  return [
    ['startup-hq-filter', row => Boolean(row.country)],
    ['startup-plottable-funding', row => Boolean(row.currencies.length)],
  ].map(([scope_id, covered]) => {
    const uncovered_ids = [...companies].filter(([,row]) => !covered(row)).map(([id])=>id).sort();
    const eligible_total = companies.size;
    const verification_ratio = eligible_total ? 1-uncovered_ids.length/eligible_total : 1;
    return {scope_id, entity_kind:'startup', eligible_total, uncovered_ids, verification_ratio,
      completion:uncovered_ids.length ? 'partial' : 'complete',
      counts:{covered:eligible_total-uncovered_ids.length, uncovered:uncovered_ids.length}};
  }).filter(scope=>scope.eligible_total);
}

export function roundGapScope(graph, companies) {
  const rounds = (graph.funding_rounds ?? []).filter(round =>
    companies.has(round.startup_id) && typeof round.id === 'string' && round.id.trim());
  if (!rounds.length) return [];
  const uncovered_rounds = Object.fromEntries(rounds
    .filter(round => !comparableEvent(round, 'funding'))
    .sort((a, b) => a.id.localeCompare(b.id))
    .map(round => [round.id, {startup_id: round.startup_id, fields: fundingPlotGaps(round)}]));
  const uncovered_ids = Object.keys(uncovered_rounds).sort();
  const eligible_total = rounds.length;
  const uncovered = uncovered_ids.length;
  const covered = eligible_total - uncovered;
  return [{
    scope_id:'round-plottable-funding', entity_kind:'funding_round', eligible_total,
    uncovered_ids, uncovered_rounds, verification_ratio:covered/eligible_total,
    completion:uncovered ? 'partial' : 'complete', counts:{covered, uncovered},
  }];
}

// Advisory only: a scalar from intake is a lead, not evidence of a headquarters.
export function locationReview(graph, research) {
  if (!Array.isArray(graph?.entities) || !Array.isArray(research?.startups)) {
    throw new TypeError('Expected a graph with entities and a research overlay with startups');
  }
  const dimensions = indexCompanies(graph);
  const byName = new Map();
  for (const row of research.startups) {
    if (typeof row?.name !== 'string' || !row.name) continue;
    const matches = byName.get(row.name) ?? [];
    matches.push(row);
    byName.set(row.name, matches);
  }
  const counts = {
    sourced_fact_needs_reconciliation:0, legacy_location_lead:0, ambiguous_overlay:0, no_location_lead:0,
  };
  const rows = [];
  const graphNames = new Map();
  for (const entity of graph.entities) {
    if (entity.kind === 'startup') graphNames.set(entity.name, (graphNames.get(entity.name) ?? 0) + 1);
  }
  const seen = new Set();
  const field = value => typeof value === 'string' ? value.trim() : '';
  for (const entity of graph.entities) {
    if (entity.kind !== 'startup') continue;
    if (seen.has(entity.id)) throw new TypeError('Duplicate startup ID in graph: ' + entity.id);
    seen.add(entity.id);
    if (dimensions.get(entity.id).country) continue;
    const matches = byName.get(entity.name) ?? [];
    const facts = companyLocationFacts(Array.isArray(entity.profile_facts) ? entity.profile_facts : []);
    const row = {startup_id:entity.id, name:entity.name};
    if (facts.length > 0) {
      row.status = 'sourced_fact_needs_reconciliation';
      row.candidate_facts = facts.map(({label,value,source}) => ({label,value,source}));
    } else if (matches.length > 1 || (matches.length === 1 && graphNames.get(entity.name) > 1)) {
      row.status = 'ambiguous_overlay';
    } else {
      const [record] = matches;
      const city = field(record?.hq_city);
      const country = field(record?.hq_country);
      row.status = city || country ? 'legacy_location_lead' : 'no_location_lead';
      if (city || country) {
        row.legacy_location = {city,country,record_source:sourceUrl(record.source) || null};
      }
    }
    counts[row.status]++;
    rows.push(row);
  }
  rows.sort((a,b) => a.startup_id.localeCompare(b.startup_id));
  return {
    status:'advisory', graph_source_revision:graph.source_revision || null,
    eligible_total:dimensions.size, selectable:dimensions.size - rows.length,
    counts, rows,
  };
}

export function regressions(before, after) {
  const lost = [];
  for (const [id, prior] of before) {
    const next = after.get(id);
    if (!next) continue; // Entity removals/merges have their own identity review.
    if (prior.country && !next.country) lost.push(`${id}: no longer selectable by headquarters`);
    else if (prior.country && prior.country !== next.country) {
      lost.push(`${id}: headquarters filter changed from ${prior.country} to ${next.country}`);
    }
    // Incomplete events remain profile evidence and backlog entries even when invisible to the treemap.
    for (const roundId of prior.unplottableRoundIds) {
      if (!next.recordedRoundIds.has(roundId)) {
        lost.push(`${id}: no longer has recorded funding round ${roundId}`);
      }
    }
    for (const currency of prior.currencies) {
      if (!next.currencies.includes(currency)) {
        lost.push(`${id}: no longer has a plottable ${currency} funding event`);
        continue;
      }
      // An unrelated round in the same currency must not mask lost history.
      for (const roundId of prior.roundIds.get(currency)) {
        if (!next.roundIds.get(currency).has(roundId)) {
          lost.push(`${id}: no longer has plottable ${currency} funding round ${roundId}`);
        }
      }
    }
  }
  return lost.sort();
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [mode, input, baseline, ...extra] = process.argv.slice(2);
  if (extra.length || !input || !['gaps','check','location-review'].includes(mode)
      || (mode==='gaps' && baseline) || (mode==='location-review' && !baseline)
      || (mode==='check' && !/^[a-f0-9]{40}$/.test(baseline || ''))) {
    throw new Error('Usage: company-finance-coverage.mjs gaps GRAPH | check GRAPH BASE_COMMIT_SHA | location-review GRAPH STARTUP_RESEARCH');
  }
  const graph = JSON.parse(readFileSync(input,'utf8'));
  if (mode==='location-review') {
    console.log(JSON.stringify(locationReview(graph, JSON.parse(readFileSync(baseline,'utf8')))));
  } else if (mode==='gaps') {
    const current = inventory(graph);
    console.log(JSON.stringify([...gapScopes(current), ...roundGapScope(graph, current)]));
  } else {
    const current = inventory(graph);
    const priorGraph = execFileSync('git',['show',`${baseline}:data/graph.json`],{encoding:'utf8',maxBuffer:64*1024*1024});
    const lost = regressions(inventory(JSON.parse(priorGraph)),current);
    for (const issue of lost) console.error(issue);
    for (const scope of gapScopes(current)) console.log(`${scope.scope_id}: ${scope.counts.covered}/${scope.eligible_total}`);
    if (lost.length) process.exitCode = 1;
  }
}
