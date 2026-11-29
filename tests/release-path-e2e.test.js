import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { getGraph, getPublicDocument, getStartup, searchGraph } from '../web/graph-sql.js';
import { describeStartupRecord, prepareStartupEdit } from '../backend/hosted/src/startup-edit.mjs';

// #75 (QA-01): one disposable end-to-end contract for the release path —
// candidate corpus → reviewed MCP proposal → merge → graph build → SQLite
// publication → search → profile → graph navigation — plus the two failure
// directions the issue requires: a draft never appears as published, and a
// rollback republication restores the previous build. Every record here is
// synthetic (reserved example.com hosts, never requested); no production
// data is read or written. Transport-level proposal mechanics (fake GitHub
// roundtrip, PR creation) are covered by backend/hosted/tests/
// startup-protocol.test.mjs and startup-edit-transport.test.mjs; this file
// covers the stages after the proposal is prepared.

const HEAD = 'a'.repeat(40);
const REVISION = 'e2e-fixture-revision-1';
const REVIEWED = '2026-11-01';
const EDIT_REVIEWED = '2026-11-02';

const partnerName = 'Fixture Ventures';
const baseResearch = () => ({
  reviewed: REVIEWED,
  startups: [
    {
      name: 'Fixture One',
      description: 'Synthetic release-path fixture startup.',
      website: 'https://fixture-one.example.com/',
      source: 'https://fixture-one.example.com/about',
      reviewed_at: REVIEWED,
      founded_year: 2024,
      logo: 'https://fixture-one.example.com/logo.svg',
      logo_source: 'https://fixture-one.example.com/brand',
      founders: [
        { name: 'Casey Fixture', source: 'https://fixture-one.example.com/team' },
        { name: 'Robin Fixture', source: 'https://fixture-one.example.com/team' },
      ],
      profile_facts: [
        { key: 'product-launch', label: 'Product launch', value: '1 March 2024', source: 'https://fixture-one.example.com/launch', reviewed_at: REVIEWED },
      ],
    },
    {
      name: 'Fixture Two',
      description: 'Second synthetic startup sharing a founder with Fixture One.',
      website: 'https://fixture-two.example.com/',
      source: 'https://fixture-two.example.com/about',
      reviewed_at: REVIEWED,
      founders: [
        { name: 'Casey Fixture', source: 'https://fixture-two.example.com/team' },
      ],
    },
  ],
  technology_providers: [],
});

const leads = [partnerName];
const reviewed = {
  [partnerName]: {
    website: 'https://fixture-ventures.example.com/',
    description: 'Synthetic fixture investment firm.',
    source: 'https://fixture-ventures.example.com/about',
    reviewed_at: REVIEWED,
  },
};
const profiles = {
  [partnerName]: {
    people: [{ name: 'Pat Partner', role: 'Partner', source: 'https://fixture-ventures.example.com/team' }],
    companies: [{ name: 'Fixture One', relationship: 'Portfolio company', source: 'https://fixture-ventures.example.com/portfolio' }],
    sponsors: [],
  },
};
const catalogue = {
  opportunities: [{
    id: 'fixture-accelerator',
    name: 'Fixture Accelerator',
    org: partnerName,
    url: 'https://fixture-ventures.example.com/accelerator',
    summary: 'Synthetic fixture programme.',
    checked: REVIEWED,
  }],
};

const seedRound = {
  id: 'fixture-one-seed',
  stage: 'Seed',
  announced_on: EDIT_REVIEWED,
  amount: 750000,
  currency: 'AUD',
  source: 'https://fixture-one.example.com/news/seed',
  lead_investor: partnerName,
};

// The full public-file set build-graph-db.py requires, with the fixture
// corpus in the four files the graph builder reads and minimal valid
// documents elsewhere.
function corpusFiles(research) {
  return {
    'catalogue.json': catalogue,
    'crawl-runs.json': { runs: [] },
    'fx-rates.json': {},
    'graph.json': { entities: [], edges: [], funding_rounds: [], articles: [] },
    'identity.json': {},
    'land.geojson': { type: 'FeatureCollection', features: [] },
    'map-locations.json': [],
    'opportunities-added.json': { entries: [] },
    'partner-leads.json': leads,
    'partner-logo-seeds.csv': 'name,url\n',
    'partner-profiles.json': profiles,
    'partner-sources.json': {},
    'partners-reviewed.json': reviewed,
    'program-sources.json': {},
    'startup-news-sources.json': {},
    'startup-research.json': research,
    'treemap-evidence.json': {},
  };
}

const DRIVER = `
import importlib.util, json, sys
from pathlib import Path
root, corpus, revision, graph_out, db_out = sys.argv[1:6]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
make_graph = load('make_graph', Path(root) / 'scripts' / 'make-graph.py')
read = lambda name: json.loads((Path(corpus) / name).read_text(encoding='utf-8'))
graph = make_graph.build_graph(read('partner-profiles.json'), read('partner-leads.json'),
    read('partners-reviewed.json'), read('catalogue.json'), read('startup-research.json'),
    today='2026-11-29')
graph['source_revision'] = revision
Path(graph_out).write_text(json.dumps(graph, ensure_ascii=False, indent=2) + '\\n', encoding='utf-8')
build_db = load('build_graph_db', Path(root) / 'scripts' / 'build-graph-db.py')
build_db.build(Path(graph_out), Path(db_out), Path(corpus), mappings={})
print(json.dumps({'entities': len(graph['entities']), 'edges': len(graph['edges']),
                  'rounds': len(graph['funding_rounds'])}))
`;

async function stage(name, fn) {
  try {
    return await fn();
  } catch (error) {
    error.message = `release-path stage "${name}" failed: ${error.message}`;
    throw error;
  }
}

test('release path: candidate → proposal → merge → build → SQLite → search → profile → graph, with draft isolation and rollback', async () => {
  const temp = mkdtempSync(join(tmpdir(), 'atlas-release-path-'));
  try {
    const corpusDir = join(temp, 'data');
    mkdirSync(corpusDir, { recursive: true });
    const driverPath = join(temp, 'build_fixture.py');
    writeFileSync(driverPath, DRIVER);
    const writeCorpus = research => {
      for (const [name, value] of Object.entries(corpusFiles(research)))
        writeFileSync(join(corpusDir, name), typeof value === 'string' ? value : JSON.stringify(value, null, 2) + '\n');
    };
    const build = label => {
      const graphOut = join(temp, `graph-${label}.json`);
      const dbOut = join(temp, `atlas-${label}.sqlite`);
      const summary = JSON.parse(execFileSync('python3',
        [driverPath, resolve('.'), corpusDir, REVISION, graphOut, dbOut],
        { encoding: 'utf8' }).trim().split('\n').at(-1));
      return { graphOut, dbOut, summary };
    };
    const openDb = async dbPath => {
      const modulePath = join(temp, 'sql-wasm.cjs');
      copyFileSync('web/vendor/sql.js/sql-wasm.js', modulePath);
      const SQL = await createRequire(import.meta.url)(modulePath)({ locateFile: () => resolve('web/vendor/sql.js/sql-wasm.wasm') });
      return new SQL.Database(readFileSync(dbPath));
    };

    // Stage 1 — candidate: the reviewed corpus before the proposal exists.
    const research = baseResearch();
    assert.equal(research.startups[0].funding_rounds, undefined);

    // Stage 2 — review + proposal through the hosted strict-edit contract.
    const snapshot = { research, head: HEAD, graph: { entities: [], edges: [] }, leads, catalogue };
    const described = await stage('proposal-read', () =>
      describeStartupRecord(research, 'startup:fixture-one', HEAD));
    const edit = {
      id: 'startup:fixture-one',
      expectedRecordRevision: described.recordRevision,
      patch: { reviewed_at: EDIT_REVIEWED, funding_rounds: [seedRound] },
    };
    await stage('proposal-stale-revision', async () => {
      await assert.rejects(
        prepareStartupEdit(snapshot, { ...edit, expectedRecordRevision: '0'.repeat(64) }),
        error => error.code === 'RECORD_CONFLICT');
    });
    const proposal = await stage('proposal', () => prepareStartupEdit(snapshot, edit));
    assert.equal(proposal.published, false);
    assert.equal(proposal.persisted, false);
    assert.ok(proposal.changedPaths.some(path => path.startsWith('/funding_rounds')));
    assert.equal(proposal.merged.funding_rounds[0].id, seedRound.id);

    // Stage 3 — draft isolation: publishing the pre-merge corpus must not
    // surface the proposed round anywhere.
    writeCorpus(research);
    const draftBuild = await stage('draft-build', () => build('draft'));
    const draftDb = await openDb(draftBuild.dbOut);
    await stage('draft-isolation', async () => {
      const profile = getStartup(draftDb, 'startup:fixture-one');
      assert.equal(profile.rounds.length, 0);
      assert.ok(!searchGraph(draftDb, 'seed').some(item => item.id === 'startup:fixture-one'
        && JSON.stringify(item).includes('fixture-one-seed')));
      assert.deepEqual(getPublicDocument(draftDb, 'startup-research.json'), JSON.parse(JSON.stringify(research)));
    });
    draftDb.close();

    // Stage 4 — merge: the proposal's research document becomes the corpus.
    const mergedResearch = proposal.research;
    writeCorpus(mergedResearch);

    // Stage 5 — publication build (graph + SQLite) from the merged corpus.
    const published = await stage('publication-build', () => build('published'));
    const graphJson = JSON.parse(readFileSync(published.graphOut, 'utf8'));
    assert.equal(graphJson.source_revision, REVISION);
    assert.equal(published.summary.rounds, 1);

    // Stage 6 — search, profile and graph agreement with the source record.
    const db = await openDb(published.dbOut);
    await stage('published-agreement', async () => {
      const graph = getGraph(db);
      assert.equal(graph.source_revision, REVISION);
      assert.equal(graph.entities.length, graphJson.entities.length);
      assert.equal(graph.edges.length, graphJson.edges.length);
      // The published source document is byte-identical in content to the
      // merged research file the proposal produced.
      assert.deepEqual(getPublicDocument(db, 'startup-research.json'), JSON.parse(JSON.stringify(mergedResearch)));

      assert.ok(searchGraph(db, 'Fixture One').some(item => item.id === 'startup:fixture-one'));
      assert.ok(searchGraph(db, 'Casey Fixture').some(item => item.id === 'person:casey-fixture'));
      assert.ok(searchGraph(db, 'Casey Fixture').some(item => item.id === 'startup:fixture-one'));
      assert.ok(searchGraph(db, 'Casey Fixture').some(item => item.id === 'startup:fixture-two'));
      assert.ok(searchGraph(db, 'Fixture Ventures').some(item => item.id === 'partner:fixture-ventures'));

      const profile = getStartup(db, 'startup:fixture-one');
      assert.equal(profile.startup.logo, mergedResearch.startups[0].logo);
      assert.equal(profile.startup.profile_facts.find(fact => fact.key === 'product-launch').value, '1 March 2024');
      assert.equal(profile.rounds.length, 1);
      assert.equal(profile.rounds[0].amount, seedRound.amount);
      assert.equal(profile.rounds[0].currency, seedRound.currency);
      assert.equal(profile.rounds[0].source, seedRound.source);
      // Canva-style journey: partner → startup → founder → another startup.
      assert.ok(profile.related.some(item => item.id === 'partner:fixture-ventures'));
      assert.ok(profile.related.some(item => item.id === 'person:casey-fixture'));
      assert.ok(profile.edges.some(edge => edge.kind === 'led_round'
        && edge.from === 'partner:fixture-ventures' && edge.to === 'startup:fixture-one'));
      const second = getStartup(db, 'startup:fixture-two');
      assert.ok(second.related.some(item => item.id === 'person:casey-fixture'));
      assert.ok(second.edges.some(edge => edge.kind === 'founded'
        && edge.from === 'person:casey-fixture' && edge.to === 'startup:fixture-two'));
      const programme = graph.entities.find(item => item.id === 'programme:fixture-accelerator');
      assert.ok(programme);
      assert.ok(graph.edges.some(edge => edge.kind === 'offers' && edge.to === programme.id));
    });
    db.close();

    // Stage 7 — incremental update: a second reviewed edit adds one round;
    // a fresh rebuild agrees on entities and carries both rounds.
    const describedAgain = await describeStartupRecord(mergedResearch, 'startup:fixture-one', HEAD);
    const secondProposal = await stage('incremental-proposal', () => prepareStartupEdit(
      { research: mergedResearch, head: HEAD, graph: { entities: [], edges: [] }, leads, catalogue },
      {
        id: 'startup:fixture-one',
        expectedRecordRevision: describedAgain.recordRevision,
        patch: {
          reviewed_at: EDIT_REVIEWED,
          funding_rounds: [seedRound, { ...seedRound, id: 'fixture-one-series-a', stage: 'Series A', announced_on: EDIT_REVIEWED, source: 'https://fixture-one.example.com/news/series-a' }],
        },
      }));
    writeCorpus(secondProposal.research);
    const incremental = await stage('incremental-build', () => build('incremental'));
    assert.equal(incremental.summary.entities, published.summary.entities);
    assert.equal(incremental.summary.rounds, 2);
    const incrementalDb = await openDb(incremental.dbOut);
    assert.equal(getStartup(incrementalDb, 'startup:fixture-one').rounds.length, 2);
    incrementalDb.close();

    // Stage 8 — rollback: republishing the previous (pre-merge) build
    // restores the earlier state exactly; nothing from the draft leaks.
    writeCorpus(research);
    const rollback = await stage('rollback-build', () => build('rollback'));
    assert.deepEqual(rollback.summary, draftBuild.summary);
    const rollbackDb = await openDb(rollback.dbOut);
    assert.equal(getStartup(rollbackDb, 'startup:fixture-one').rounds.length, 0);
    assert.ok(searchGraph(rollbackDb, 'Fixture Two').some(item => item.id === 'startup:fixture-two'));
    rollbackDb.close();
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
});
