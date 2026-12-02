import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { GitHubCatalogue } from '../src/github.mjs';

const ref = 'a'.repeat(40);
const paths = ['data/catalogue.json', 'data/opportunities-added.json'];
const currentCorpus = async () => Object.fromEntries(await Promise.all(
  paths.map(async path => [path, JSON.parse(await readFile(new URL(`../../../${path}`, import.meta.url), 'utf8'))]),
));
const repo = (documents) => new GitHubCatalogue('synthetic', {
  fetcher: async (target, options) => {
    assert.equal(options.method, 'GET'); // Hosted reads must not generate proposals or write changes.
    const url = new URL(target);
    if (url.pathname.endsWith('/git/ref/heads/main')) return Response.json({ object: { sha: ref } });
    assert.equal(url.searchParams.get('ref'), ref);
    const path = url.pathname.split('/contents/')[1];
    assert.ok(paths.includes(path), path);
    const bytes = Buffer.from(JSON.stringify(documents[path]), 'utf8');
    return Response.json({ type: 'file', size: bytes.length, encoding: 'base64', content: bytes.toString('base64') });
  },
});

test('hosted discovery reads the actual generated catalogue and reviewed additions together', async () => {
  // A stale deployed parser rejected status_controlled in a reviewed addition
  // before any query was evaluated. Keep the real two-file input, not a base-only fixture.
  const documents = await currentCorpus();
  const rows = documents[paths[0]].opportunities;
  const addition = documents[paths[1]].entries.find(({ entry }) =>
    typeof entry.status_controlled === 'string' && typeof entry.deadline === 'string');
  assert.ok(addition, 'the current corpus must exercise controlled status and a dated deadline');
  const client = repo(documents);
  const all = await client.search('', 1);
  assert.equal(all.revision, ref);
  assert.equal(all.total, new Set([
    ...rows.map(row => row.id),
    ...documents[paths[1]].entries.map(({entry}) => entry.id),
  ]).size);
  assert.equal(all.entries.length, 1);
  const result = await client.search(addition.entry.id);
  assert.deepEqual(result.entries.find(row => row.id === addition.entry.id), addition.entry);
  assert.deepEqual(await client.get(addition.entry.id), { revision: ref, entry: addition.entry, provenance: addition.provenance });
});

test('hosted discovery still rejects invalid reviewed status and conflicting generated claims', async () => {
  const documents = await currentCorpus();
  const { entry } = documents[paths[1]].entries.find(({entry}) =>
    documents[paths[0]].opportunities.some(row => row.id === entry.id));
  const invalid = structuredClone(documents);
  invalid[paths[1]].entries.find(row => row.entry.id === entry.id).entry.status_controlled = 'not a controlled status';
  await assert.rejects(repo(invalid).search(''), { code: 'VALIDATION_ERROR' });
  const generated = documents[paths[0]].opportunities.find(row => row.id === entry.id);
  generated.name += ' (conflicting generated copy)';
  await assert.rejects(repo(documents).get(entry.id), { code: 'CATALOGUE_CONFLICT' });
});
