/**
 * Snapshot caching for the local stores (store.mjs / startups.mjs /
 * partners.mjs): a snapshot is a pure function of its input files, so
 * while the files' inode/size/mtime key is unchanged the store must
 * serve the cached parse instead of re-reading multi-MB JSON on every
 * call. The tests pin the keying contract directly: a rewrite that
 * preserves size and mtime is served from cache (same object), and
 * any key change — here an mtime bump — forces a fresh read.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, utimes, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { CatalogueStore } from '../store.mjs';
import { StartupStore } from '../startups.mjs';
import { PartnerStore } from '../partners.mjs';

const T0 = new Date('2026-01-01T00:00:00.000Z');
const T1 = new Date('2026-01-02T00:00:00.000Z');
const padTo = (text, size) => text + ' '.repeat(size - Buffer.byteLength(text, 'utf8'));
/** Two JSON texts padded to the same byte length (trailing spaces). */
const sizedPair = (a, b) => {
  const size = Math.max(Buffer.byteLength(a, 'utf8'), Buffer.byteLength(b, 'utf8'));
  return [padTo(a, size), padTo(b, size)];
};

async function tempRoot(t) {
  const root = await mkdtemp(path.join(os.tmpdir(), 'atlas-store-cache-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  await mkdir(path.join(root, 'data'), { recursive: true });
  await mkdir(path.join(root, 'scripts'), { recursive: true });
  return root;
}

async function writePinned(root, relative, text, when = T0) {
  const file = path.join(root, relative);
  await writeFile(file, text);
  await utimes(file, when, when);
  return file;
}

test('CatalogueStore serves the cached snapshot until an input file changes', async (t) => {
  const root = await tempRoot(t);
  const [v1, v2] = sizedPair('{"opportunities":[],"partnerLeads":[]}', '{"opportunities":[],"partnerLeads":["Acme"]}');
  const catalogue = await writePinned(root, 'data/catalogue.json', v1);
  await writePinned(root, 'data/opportunities-added.json', '{"schemaVersion":1,"entries":[]}');
  await writePinned(root, 'scripts/make-data.py', '# generator\n');
  const store = new CatalogueStore(root);
  const first = await store.snapshot();
  assert.deepEqual(first.catalogue.partnerLeads, []);
  // Same size, same mtime, different content: the key is unchanged, so
  // the cached parse (the identical object) is served.
  await writeFile(catalogue, v2);
  await utimes(catalogue, T0, T0);
  const second = await store.snapshot();
  assert.equal(second, first);
  // An mtime change busts the key and the new content is read.
  await utimes(catalogue, T1, T1);
  const third = await store.snapshot();
  assert.notEqual(third, first);
  assert.deepEqual(third.catalogue.partnerLeads, ['Acme']);
  assert.notEqual(third.revision, first.revision);
});

test('StartupStore serves the cached snapshot until an input file changes', async (t) => {
  const root = await tempRoot(t);
  const [v1, v2] = sizedPair('{"startups":[]}', '{"startups":[{"name":"Acme"}]}');
  const research = await writePinned(root, 'data/startup-research.json', v1);
  await writePinned(root, 'data/graph.json', '{"entities":[]}');
  await writePinned(root, 'data/partner-leads.json', '[]');
  await writePinned(root, 'data/catalogue.json', '{"opportunities":[]}');
  const store = new StartupStore(root);
  const first = await store.snapshot();
  assert.deepEqual(first.research.startups, []);
  await writeFile(research, v2);
  await utimes(research, T0, T0);
  const second = await store.snapshot();
  assert.equal(second, first);
  await utimes(research, T1, T1);
  const third = await store.snapshot();
  assert.notEqual(third, first);
  assert.equal(third.research.startups[0].name, 'Acme');
});

test('PartnerStore serves the cached snapshot until an input file changes', async (t) => {
  const root = await tempRoot(t);
  const [v1, v2] = sizedPair('[]', '["Acme"]');
  const leads = await writePinned(root, 'data/partner-leads.json', v1);
  await writePinned(root, 'data/partners-reviewed.json', '{}');
  const store = new PartnerStore(root);
  const first = await store.snapshot();
  assert.deepEqual(first.leads, []);
  await writeFile(leads, v2);
  await utimes(leads, T0, T0);
  const second = await store.snapshot();
  assert.equal(second, first);
  await utimes(leads, T1, T1);
  const third = await store.snapshot();
  assert.notEqual(third, first);
  assert.deepEqual(third.leads, ['Acme']);
});
