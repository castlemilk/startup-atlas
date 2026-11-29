import test from 'node:test';
import assert from 'node:assert/strict';
import { GitHubCatalogue } from '../src/github.mjs';

const revision = 'bf2a43e141863721a1fdb16d62ab51502d55ebbe';
const largeGraph = { entities: [{ id: 'startup:psiquantum' }] };
const graphBody = JSON.stringify(largeGraph).padEnd(1124343, ' ');
assert.equal(Buffer.byteLength(graphBody), 1124343);

function provider(metadata, raw = () => new Response(graphBody)) {
  const requests = [];
  const client = new GitHubCatalogue('fixture', { fetcher: async (input, init) => {
    const url = new URL(input);
    assert.equal(url.origin, 'https://api.github.com');
    assert.equal(url.pathname, '/repos/castlemilk/startup-atlas/contents/data/graph.json');
    assert.equal(url.searchParams.get('ref'), revision);
    assert.equal(init.method, 'GET');
    assert.equal(init.redirect, 'manual');
    requests.push(init.headers.Accept);
    if (init.headers.Accept === 'application/vnd.github+json') return Response.json(metadata);
    assert.equal(init.headers.Accept, 'application/vnd.github.raw+json');
    return raw();
  } });
  return { read: () => client.file('data/graph.json', revision), requests };
}

// Matches GitHub's Contents API envelope at the exact reviewed revision.
const largeMetadata = { type: 'file', encoding: 'none', size: 1124343, content: '' };

test('read an in-bound large graph via raw media at the same repository path and revision', async () => {
  const { read, requests } = provider(largeMetadata);
  assert.deepEqual(await read(), largeGraph);
  assert.deepEqual(requests, ['application/vnd.github+json', 'application/vnd.github.raw+json']);
});

test('ordinary base64 graph requires no second GET', async () => {
  const graph = { entities: [{ id: 'startup:psiquantum' }] };
  const body = JSON.stringify(graph);
  const { read, requests } = provider({ type: 'file', encoding: 'base64', size: Buffer.byteLength(body), content: btoa(body) });
  assert.deepEqual(await read(), graph);
  assert.equal(requests.length, 1);
});

test('reject oversized or non-file metadata without a raw GET', async () => {
  for (const metadata of [{ size: 2000001 }, { size: -1 }, { type: 'dir' }, { encoding: 'other' }, { size: 10 }]) {
    const { read, requests } = provider({ ...largeMetadata, ...metadata });
    await assert.rejects(read(), { code: 'INVALID_DATA' });
    assert.equal(requests.length, 1);
  }
});

test('bound the actual raw stream and reject redirects', async () => {
  const stream = provider(largeMetadata, () => new Response(graphBody + ' '));
  await assert.rejects(stream.read(), { code: 'UPSTREAM_RESPONSE' });
  const redirect = provider(largeMetadata, () => Response.redirect('https://example.com/'));
  await assert.rejects(redirect.read(), { code: 'GITHUB_ERROR' });
  assert.equal(redirect.requests.length, 2);
});
