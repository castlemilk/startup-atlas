import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, writeFile, rm, symlink } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { REVIEWED_FILES } from '../corpus.mjs';
import { getIndexSync } from '../index-sync.mjs';
import { createServer } from '../server.mjs';

const version = '20261130T191809Z-5d5917ad';
const manifestKey = 'v1/' + version + '/manifest.json';
const source_revision = 'a'.repeat(40);
const generated_at = '2026-11-30T19:18:09.098230Z';
const base = 'https://storage.googleapis.com/single-station-515408-g9-atlas-index/';
const json = body => new Response(JSON.stringify(body), {status: 200});

async function fixture(t) {
  const root = await mkdtemp(path.join(os.tmpdir(), 'atlas-index-sync-'));
  t.after(() => rm(root, {recursive: true, force: true}));
  await mkdir(path.join(root, 'data'));
  const files = {};
  for (const name of REVIEWED_FILES) {
    const content = Buffer.from(JSON.stringify({name}));
    await writeFile(path.join(root, 'data', name), content);
    files[name] = {sha256: createHash('sha256').update(content).digest('hex'), bytes: content.length};
  }
  const pointer = {version, manifest: manifestKey, source_revision, generated_at, tables: {startups: 2, founder_socials: 1}};
  const manifest = {version: 1, index_version: version, source_revision, generated_at,
    tables: {startups: {rows: 2}, founder_socials: {rows: 1}},
    corpus: {files, reviewed_manifest_sha256: 'b'.repeat(64)}};
  const calls = [];
  const fetch = async (url, options) => {
    assert.equal(options.redirect, 'error');
    assert.equal(options.cache, 'no-store');
    assert.ok(options.signal);
    calls.push(url);
    if (url === base + 'latest.json') return json(pointer);
    if (url === base + manifestKey) return json(manifest);
    assert.fail('Unexpected URL');
  };
  return {root, pointer, manifest, calls, fetch};
}

test('MCP advertises the sync probe and distinguishes matches, edits pending sync and replay', async t => {
  const f = await fixture(t);
  const server = createServer({root: f.root, writeEnabled: false}, {indexSyncFetch: f.fetch});
  const client = new Client({name: 'index-sync-fixture', version: '1'});
  const [c, s] = InMemoryTransport.createLinkedPair();
  t.after(async () => { await client.close(); await server.close(); });
  await server.connect(s);
  await client.connect(c);
  const name = 'atlas_get_index_sync';
  const listed = (await client.listTools()).tools.find(tool => tool.name === name);
  assert.equal(listed.annotations.readOnlyHint, true);
  const probe = async () => (await client.callTool({name, arguments: {}})).structuredContent;
  const initial = await probe();
  assert.equal(initial.status, 'matches_checkout');
  assert.equal(initial.indexSourceRevision, source_revision);
  await writeFile(path.join(f.root, 'data/startup-research.json'), '{}');
  const pending = await probe();
  assert.equal(pending.status, 'differs_from_checkout');
  assert.deepEqual(pending.differingFiles, ['startup-research.json']);
  f.manifest.corpus.files['startup-research.json'] = {bytes: 2, sha256: createHash('sha256').update('{}').digest('hex')};
  assert.equal((await probe()).status, 'matches_checkout');
  assert.deepEqual(await probe(), await probe());
  const invalid = await client.callTool({name, arguments: {url: 'https://example.net'}});
  assert.equal(invalid.isError, true);
  assert.equal(f.calls.length, 10);
});

test('does not follow a pointer path outside the exact version or trust divergent metadata', async t => {
  const f = await fixture(t);
  for (const bad of ['https://example.net/manifest.json', 'v1/../manifest.json', manifestKey + '?v=1']) {
    f.pointer.manifest = bad;
    assert.equal((await getIndexSync(f.root, f.fetch)).reason, 'invalid_pointer');
  }
  assert.equal(f.calls.length, 3);
  f.pointer.manifest = manifestKey;
  f.manifest.source_revision = 'c'.repeat(40);
  assert.equal((await getIndexSync(f.root, f.fetch)).reason, 'pointer_manifest_disagreement');
  f.manifest.source_revision = source_revision;
  f.manifest.tables.startups.rows = 3;
  assert.equal((await getIndexSync(f.root, f.fetch)).reason, 'pointer_manifest_disagreement');
  f.manifest.tables.startups.rows = 2;
  delete f.manifest.corpus.files['graph.json'];
  assert.equal((await getIndexSync(f.root, f.fetch)).reason, 'incomplete_corpus_manifest');
});

test('failure, oversize payload and symlinked checkout file are reported unknown', async t => {
  const f = await fixture(t);
  assert.equal((await getIndexSync(f.root, async () => new Response('{}',{status: 429}))).reason, 'pointer_unavailable');
  assert.equal((await getIndexSync(f.root, async () => new Response('x'.repeat(65_537)))).reason, 'pointer_unavailable');
  assert.equal((await getIndexSync(f.root, async url => url.endsWith('/latest.json') ? json(f.pointer) : new Response('{}', {status: 503}))).reason, 'manifest_unavailable');
  const name = 'graph.json', filename = path.join(f.root, 'data', name);
  await rm(filename);
  await symlink(path.join(f.root, 'data/startup-research.json'), filename);
  const missing = await getIndexSync(f.root, f.fetch);
  assert.equal(missing.reason, 'checkout_unavailable');
  assert.deepEqual(missing.unavailableFiles, [name]);
});
