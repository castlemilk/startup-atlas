// Programme coverage by state and type for #80 (CRAWL-03).
//
// The issue's acceptance asks for a coverage report showing the reviewed
// source inventory, scan completeness, and accepted counts by state and
// type. This report builds that from the three committed inputs:
//
// - data/program-sources.json — the reviewed programme source inventory,
//   each with a free-text scope ("Australia: Victoria", "Australia",
//   "Australia and New Zealand", a country, ...).
// - data/catalogue.json — the accepted (published) opportunities, each
//   with a kind (the type) and a country-code scope list. Opportunities
//   carry no state field, so state attribution comes from the sources:
//   an opportunity scoped AU applies in every state, and a state is
//   "covered" when a reviewed state-specific source exists for it.
// - data/crawl-source-state.json — per-URL scan state, giving each
//   programme source a last-success (scan completeness) denominator.
//
// Candidate counts are recorded per crawl run and mode, not per state,
// so this report does not invent them: it reports accepted counts (the
// published catalogue) and names the states with no state-specific
// reviewed source as recorded gaps instead of estimating coverage.
//
// Output is committed as docs/PROGRAMME-COVERAGE.md (regenerate with
// `npm run report:programme-coverage`) so the numbers are visible
// without running anything.
import { readFile, writeFile } from 'node:fs/promises';

export const AU_STATES = [
  'New South Wales',
  'Victoria',
  'Queensland',
  'South Australia',
  'Western Australia',
  'Tasmania',
  'Australian Capital Territory',
  'Northern Territory',
];

// The state/territory a programme source is specific to, from its scope
// text ("Australia: Victoria" → "Victoria"). National ("Australia"),
// trans-Tasman ("Australia and New Zealand") and non-AU scopes return
// null — they are not state-specific.
export function auStateOfScope(scope) {
  const match = /^Australia:\s*(.+)$/.exec(String(scope || '').trim());
  if (!match) return null;
  const name = match[1].trim();
  return AU_STATES.includes(name) ? name : null;
}

export function buildProgrammeCoverage({ programSources, catalogue, crawlState }) {
  const sources = Array.isArray(programSources?.sources) ? programSources.sources : [];
  const opportunities = Array.isArray(catalogue?.opportunities) ? catalogue.opportunities : [];
  const scanByUrl = crawlState?.sources || {};

  const sourceRows = sources.map((s) => {
    const scan = scanByUrl[s.url] || null;
    return {
      id: s.id,
      name: s.name,
      url: s.url,
      scope: s.scope || '',
      state: auStateOfScope(s.scope),
      last_success_at: scan?.last_success_at || null,
      consecutive_failures: scan?.consecutive_failures || 0,
      scanned: Boolean(scan),
    };
  }).sort((a, b) => a.scope.localeCompare(b.scope) || a.id.localeCompare(b.id));

  const states = AU_STATES.map((state) => {
    const stateSources = sourceRows.filter((s) => s.state === state);
    return {
      state,
      sources: stateSources.length,
      sourceIds: stateSources.map((s) => s.id),
      succeeded: stateSources.filter((s) => s.last_success_at).length,
      gap: stateSources.length === 0,
    };
  });

  const byKind = new Map();
  for (const o of opportunities) byKind.set(o.kind, (byKind.get(o.kind) || 0) + 1);
  const kindRows = [...byKind.entries()]
    .map(([kind, count]) => ({ kind, count }))
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));

  // An opportunity counts once per country code in its scope list, so
  // multi-country opportunities appear under each of their countries.
  const byCountry = new Map();
  for (const o of opportunities) {
    for (const code of (Array.isArray(o.scope) ? o.scope : [])) {
      byCountry.set(code, (byCountry.get(code) || 0) + 1);
    }
  }
  const countryRows = [...byCountry.entries()]
    .map(([code, count]) => ({ code, count }))
    .sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));

  const summary = {
    sources: sourceRows.length,
    sourcesScanned: sourceRows.filter((s) => s.scanned).length,
    sourcesSucceeded: sourceRows.filter((s) => s.last_success_at).length,
    sourcesFailing: sourceRows.filter((s) => s.consecutive_failures > 0).length,
    opportunities: opportunities.length,
    kinds: kindRows.length,
    auOpportunities: opportunities.filter((o) => Array.isArray(o.scope) && o.scope.includes('AU')).length,
    nzOpportunities: opportunities.filter((o) => Array.isArray(o.scope) && o.scope.includes('NZ')).length,
    unknownScope: opportunities.filter((o) => Array.isArray(o.scope) && o.scope.includes('UNKNOWN')).length,
    nationalSources: sourceRows.filter((s) => s.scope === 'Australia').length,
    statesCovered: states.filter((s) => !s.gap).length,
    statesGap: states.filter((s) => s.gap).map((s) => s.state),
    nzSources: sourceRows.filter((s) => /New Zealand/.test(s.scope)).length,
  };

  return { summary, states, kindRows, countryRows, sources: sourceRows };
}

function dateOnly(stamp) {
  return stamp ? String(stamp).slice(0, 10) : '—';
}

export function renderProgrammeCoverageMarkdown(report, { generatedAt, revision }) {
  const { summary } = report;
  const lines = [
    '# Programme coverage by state and type',
    '',
    `Generated ${generatedAt}${revision ? ` from revision ${revision}` : ''} by \`npm run report:programme-coverage\` (scripts/programme-coverage-report.mjs). Do not edit by hand.`,
    '',
    'Coverage for #80 (CRAWL-03): the reviewed programme source inventory in `data/program-sources.json` with scan completeness from `data/crawl-source-state.json`, and accepted (published) opportunities from `data/catalogue.json` counted by type and country scope. Opportunities carry country scope only, so state coverage is read from the sources: an AU-scoped opportunity applies in every state, and a state counts as covered when a reviewed state-specific source exists for it. Candidate counts are recorded per crawl run, not per state, and are not estimated here.',
    '',
    '## Summary',
    '',
    `Reviewed programme sources: ${summary.sources} (${summary.sourcesScanned} in scan state, ${summary.sourcesSucceeded} succeeded at least once, ${summary.sourcesFailing} currently failing). Published opportunities: ${summary.opportunities} across ${summary.kinds} types. AU-scoped opportunities: ${summary.auOpportunities}. Scope unknown: ${summary.unknownScope}.`,
    '',
    `Australian states/territories with a state-specific reviewed source: ${summary.statesCovered} of ${report.states.length}. Recorded gaps: ${summary.statesGap.length ? summary.statesGap.join(', ') : 'none'}.`,
    '',
    '## Australian states and territories',
    '',
    `National sources (scope "Australia", applying in every state): ${summary.nationalSources}. AU-scoped opportunities applying in every state: ${summary.auOpportunities}.`,
    '',
    '| State / territory | State-specific sources | Succeeded | Status |',
    '| --- | ---: | ---: | --- |',
  ];
  for (const s of report.states) {
    lines.push(`| ${s.state} | ${s.sources} | ${s.succeeded} | ${s.gap ? 'GAP — no state-specific reviewed source' : 'Covered'} |`);
  }
  lines.push(
    '',
    '## New Zealand',
    '',
    `Reviewed sources mentioning New Zealand in scope: ${summary.nzSources}. Published opportunities scoped NZ: ${summary.nzOpportunities} (all shared with AU scope; there is no NZ-only programme source yet).`,
    '',
    '## Accepted opportunities by type',
    '',
    '| Type (kind) | Opportunities |',
    '| --- | ---: |',
  );
  for (const k of report.kindRows) lines.push(`| ${k.kind} | ${k.count} |`);
  lines.push(
    '',
    '## Accepted opportunities by country scope',
    '',
    'An opportunity counts once per country code in its scope list, so multi-country opportunities appear under each of their countries and the column sums above the opportunity total.',
    '',
    '| Country code | Opportunities |',
    '| --- | ---: |',
  );
  for (const c of report.countryRows) lines.push(`| ${c.code} | ${c.count} |`);
  lines.push(
    '',
    '## Reviewed source inventory and scan completeness',
    '',
    '| Source | Scope | State | Last success | Consecutive failures |',
    '| --- | --- | --- | --- | ---: |',
  );
  for (const s of report.sources) {
    lines.push(`| ${s.name} (\`${s.id}\`) | ${s.scope} | ${s.state || '—'} | ${dateOnly(s.last_success_at)} | ${s.consecutive_failures} |`);
  }
  lines.push('');
  return lines.join('\n');
}

const isMain = import.meta.url === `file://${process.argv[1]}`;
if (isMain) {
  const root = new URL('../', import.meta.url);
  const read = async (path) => JSON.parse(await readFile(new URL(path, root), 'utf8'));
  const [programSources, catalogue, crawlState] = await Promise.all([
    read('data/program-sources.json'), read('data/catalogue.json'), read('data/crawl-source-state.json'),
  ]);
  const generatedAt = new Date().toISOString().slice(0, 10);
  const report = buildProgrammeCoverage({ programSources, catalogue, crawlState });
  let revision = null;
  try {
    const { execFileSync } = await import('node:child_process');
    revision = execFileSync('git', ['rev-parse', '--short', 'HEAD'], { cwd: root.pathname }).toString().trim();
  } catch { /* keep null */ }
  const markdown = renderProgrammeCoverageMarkdown(report, { generatedAt, revision });
  await writeFile(new URL('docs/PROGRAMME-COVERAGE.md', root), markdown.replace(/\n+$/, '') + '\n');
  console.log(JSON.stringify({
    generatedAt,
    sources: report.summary.sources,
    opportunities: report.summary.opportunities,
    statesCovered: report.summary.statesCovered,
    statesGap: report.summary.statesGap,
  }, null, 2));
}
