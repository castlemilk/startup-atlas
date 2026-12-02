// Use the same predicates as the treemap; no separate approximation in CI.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { indexCompanies } from '../web/atlas-exploration.js';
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
  const [mode, input, baseline] = process.argv.slice(2);
  if (!input || !['gaps','check'].includes(mode) || (mode==='check' && !/^[a-f0-9]{40}$/.test(baseline || ''))) {
    throw new Error('Usage: company-finance-coverage.mjs gaps GRAPH | check GRAPH BASE_COMMIT_SHA');
  }
  const graph = JSON.parse(readFileSync(input,'utf8'));
  const current = inventory(graph);
  if (mode==='gaps') console.log(JSON.stringify([...gapScopes(current), ...roundGapScope(graph, current)]));
  else {
    const priorGraph = execFileSync('git',['show',`${baseline}:data/graph.json`],{encoding:'utf8',maxBuffer:64*1024*1024});
    const lost = regressions(inventory(JSON.parse(priorGraph)),current);
    for (const issue of lost) console.error(issue);
    for (const scope of gapScopes(current)) console.log(`${scope.scope_id}: ${scope.counts.covered}/${scope.eligible_total}`);
    if (lost.length) process.exitCode = 1;
  }
}
