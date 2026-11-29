import test from 'node:test';
import assert from 'node:assert/strict';
import { AU_STATES, auStateOfScope, buildProgrammeCoverage, renderProgrammeCoverageMarkdown } from '../scripts/programme-coverage-report.mjs';

// #80 (CRAWL-03): the programme coverage report shows the reviewed
// source inventory with scan completeness, accepted opportunities by
// type and country scope, and an explicit per-state table where states
// with no state-specific reviewed source are recorded as gaps — never
// silently counted as covered by national sources.

test('auStateOfScope extracts only state-specific AU scopes', () => {
  assert.equal(auStateOfScope('Australia: Victoria'), 'Victoria');
  assert.equal(auStateOfScope('Australia: Northern Territory'), 'Northern Territory');
  assert.equal(auStateOfScope('Australia'), null);
  assert.equal(auStateOfScope('Australia and New Zealand'), null);
  assert.equal(auStateOfScope('United Kingdom: Newcastle, Northumberland and North Tyneside'), null);
  assert.equal(auStateOfScope('Australia: Nowhere'), null);
  assert.equal(auStateOfScope(''), null);
  assert.equal(auStateOfScope(undefined), null);
});

const fixture = () => ({
  programSources: {
    updated: '2026-11-12',
    sources: [
      { id: 'vic', name: 'VIC programmes', url: 'https://vic.example/', scope: 'Australia: Victoria' },
      { id: 'au-grants', name: 'AU grants', url: 'https://au.example/', scope: 'Australia' },
      { id: 'startmate', name: 'Startmate', url: 'https://sm.example/', scope: 'Australia and New Zealand' },
      { id: 'uk', name: 'UK funding', url: 'https://uk.example/', scope: 'United Kingdom' },
    ],
  },
  catalogue: {
    updated: '2026-11-11',
    opportunities: [
      { id: 'a', kind: 'Founder programmes', scope: ['AU'] },
      { id: 'b', kind: 'Founder programmes', scope: ['AU', 'NZ'] },
      { id: 'c', kind: 'Cloud credits', scope: ['UNKNOWN'] },
      { id: 'd', kind: 'Cloud credits', scope: ['GB'] },
    ],
  },
  crawlState: {
    sources: {
      'https://vic.example/': { last_success_at: '2026-11-26T00:00:00Z', consecutive_failures: 0 },
      'https://au.example/': { last_success_at: null, consecutive_failures: 2 },
    },
  },
});

test('buildProgrammeCoverage counts sources, states, kinds and countries', () => {
  const report = buildProgrammeCoverage(fixture());

  assert.equal(report.summary.sources, 4);
  assert.equal(report.summary.sourcesScanned, 2);
  assert.equal(report.summary.sourcesSucceeded, 1);
  assert.equal(report.summary.sourcesFailing, 1);
  assert.equal(report.summary.opportunities, 4);
  assert.equal(report.summary.auOpportunities, 2);
  assert.equal(report.summary.nzOpportunities, 1);
  assert.equal(report.summary.unknownScope, 1);
  assert.equal(report.summary.nationalSources, 1);
  assert.equal(report.summary.nzSources, 1);

  const states = Object.fromEntries(report.states.map((s) => [s.state, s]));
  assert.equal(states['Victoria'].sources, 1);
  assert.equal(states['Victoria'].succeeded, 1);
  assert.equal(states['Victoria'].gap, false);
  assert.equal(states['New South Wales'].gap, true);
  assert.equal(report.states.length, AU_STATES.length);
  assert.deepEqual(report.summary.statesGap, AU_STATES.filter((s) => s !== 'Victoria'));

  const kinds = Object.fromEntries(report.kindRows.map((k) => [k.kind, k.count]));
  assert.deepEqual(kinds, { 'Founder programmes': 2, 'Cloud credits': 2 });
  const countries = Object.fromEntries(report.countryRows.map((c) => [c.code, c.count]));
  assert.deepEqual(countries, { AU: 2, NZ: 1, UNKNOWN: 1, GB: 1 });
});

test('renderProgrammeCoverageMarkdown names gaps explicitly', () => {
  const report = buildProgrammeCoverage(fixture());
  const md = renderProgrammeCoverageMarkdown(report, { generatedAt: '2026-11-30', revision: 'abc1234' });
  assert.match(md, /# Programme coverage by state and type/);
  assert.match(md, /from revision abc1234/);
  assert.match(md, /\| Victoria \| 1 \| 1 \| Covered \|/);
  assert.match(md, /\| Tasmania \| 0 \| 0 \| GAP — no state-specific reviewed source \|/);
  assert.match(md, /Recorded gaps: New South Wales, Queensland, South Australia, Western Australia, Tasmania, Australian Capital Territory, Northern Territory\./);
  assert.match(md, /\| Founder programmes \| 2 \|/);
  assert.match(md, /\| VIC programmes \(`vic`\) \| Australia: Victoria \| Victoria \| 2026-11-26 \| 0 \|/);
});
