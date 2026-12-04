/**
 * QueueFileStore size-limit behaviour (issues #969/#980): the GitHub
 * Contents API withholds content for files over 1 MiB (encoding "none"),
 * which made data/review-queue.json unreadable once it crossed the
 * limit. Reads must fall back to the Git Blobs API, and writes over the
 * limit must go through the Git Data API with the same sha-conflict
 * discipline as the Contents path.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { QueueFileStore } from '../admin.mjs';

const b64 = text => Buffer.from(text, 'utf8').toString('base64');

function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    json: async () => body,
  };
}

/** Fake GitHub: one file whose blob sha is `fileSha`, content `fileText`. */
function fakeGithub({ fileText, fileSha = 'blob-1', contentsWithholdsContent = false } = {}) {
  const calls = [];
  const state = { refSha: 'commit-head', treeSha: 'tree-head', updatedRef: null, treePayload: null, commitPayload: null };
  const fetchImpl = async (url, opts = {}) => {
    const method = opts.method ?? 'GET';
    const suffix = new URL(url).pathname.replace(/^\/repos\/[^/]+\/[^/]+/, '');
    calls.push(`${method} ${suffix}`);
    if (method === 'GET' && suffix.startsWith('/contents/')) {
      if (contentsWithholdsContent) return response(200, { encoding: 'none', size: Buffer.byteLength(fileText), sha: fileSha });
      return response(200, { content: b64(fileText), encoding: 'base64', sha: fileSha });
    }
    if (method === 'GET' && suffix === `/git/blobs/${fileSha}`) {
      return response(200, { content: b64(fileText), encoding: 'base64', sha: fileSha });
    }
    if (method === 'PUT' && suffix.startsWith('/contents/')) {
      const parsed = JSON.parse(opts.body);
      if (parsed.sha !== fileSha) return response(422, {});
      return response(200, { commit: { sha: 'commit-contents' } });
    }
    if (method === 'POST' && suffix === '/git/blobs') return response(201, { sha: 'blob-new' });
    if (method === 'GET' && suffix === '/git/ref/heads/main') return response(200, { object: { sha: state.refSha } });
    if (method === 'GET' && suffix === `/git/commits/${state.refSha}`) return response(200, { tree: { sha: state.treeSha } });
    if (method === 'POST' && suffix === '/git/trees') {
      state.treePayload = JSON.parse(opts.body);
      return response(201, { sha: 'tree-new' });
    }
    if (method === 'POST' && suffix === '/git/commits') {
      state.commitPayload = JSON.parse(opts.body);
      return response(201, { sha: 'commit-new' });
    }
    if (method === 'PATCH' && suffix === '/git/refs/heads/main') {
      state.updatedRef = JSON.parse(opts.body);
      return response(200, { object: { sha: state.updatedRef.sha } });
    }
    return response(404, {});
  };
  return { fetchImpl, calls, state };
}

const store = fetchImpl => new QueueFileStore({ token: 'test-token', fetchImpl, apiBase: 'https://api.github.test' });

const bigData = () => ({ version: 1, entries: [{ id: 'x', note: 'y'.repeat(1024 * 1024) }] });

test('loadJson reads small files through the Contents API as before', async () => {
  const { fetchImpl, calls } = fakeGithub({ fileText: '{"version":1,"entries":[]}' });
  const { data, sha } = await store(fetchImpl).loadJson('data/review-queue.json');
  assert.deepEqual(data, { version: 1, entries: [] });
  assert.equal(sha, 'blob-1');
  assert.equal(calls.length, 1);
});

test('loadJson falls back to the Git Blobs API when Contents withholds content (>1 MiB)', async () => {
  const payload = JSON.stringify({ version: 1, entries: [{ id: 'a' }] });
  const { fetchImpl, calls } = fakeGithub({ fileText: payload, contentsWithholdsContent: true });
  const { data, sha } = await store(fetchImpl).loadJson('data/review-queue.json');
  assert.deepEqual(data, { version: 1, entries: [{ id: 'a' }] });
  assert.equal(sha, 'blob-1');
  assert.deepEqual(calls, [
    'GET /contents/data/review-queue.json',
    'GET /git/blobs/blob-1',
  ]);
});

test('saveJson keeps the Contents PUT for payloads under the limit', async () => {
  const { fetchImpl, calls } = fakeGithub({ fileText: '{}' });
  const result = await store(fetchImpl).saveJson('data/review-queue.json', { version: 1, entries: [] }, 'blob-1', 'msg');
  assert.equal(result.commit, 'commit-contents');
  assert.deepEqual(calls, ['PUT /contents/data/review-queue.json']);
});

test('saveJson writes payloads over 1 MiB through the Git Data API', async () => {
  const { fetchImpl, calls, state } = fakeGithub({ fileText: '{}', contentsWithholdsContent: true });
  const result = await store(fetchImpl).saveJson('data/review-queue.json', bigData(), 'blob-1', 'review: x approved via admin MCP');
  assert.equal(result.commit, 'commit-new');
  assert.deepEqual(calls, [
    'GET /contents/data/review-queue.json',
    'POST /git/blobs',
    'GET /git/ref/heads/main',
    'GET /git/commits/commit-head',
    'POST /git/trees',
    'POST /git/commits',
    'PATCH /git/refs/heads/main',
  ]);
  assert.equal(state.treePayload.base_tree, 'tree-head');
  assert.deepEqual(state.treePayload.tree, [{ path: 'data/review-queue.json', mode: '100644', type: 'blob', sha: 'blob-new' }]);
  assert.deepEqual(state.commitPayload.parents, ['commit-head']);
  assert.equal(state.commitPayload.message, 'review: x approved via admin MCP');
  assert.deepEqual(state.updatedRef, { sha: 'commit-new', force: false });
});

test('saveJson over the limit refuses a stale sha with QUEUE_CONFLICT', async () => {
  const { fetchImpl, calls } = fakeGithub({ fileText: '{}', fileSha: 'blob-current', contentsWithholdsContent: true });
  await assert.rejects(
    store(fetchImpl).saveJson('data/review-queue.json', bigData(), 'blob-stale', 'msg'),
    err => err.code === 'QUEUE_CONFLICT' && err.status === 409,
  );
  // Nothing was written: the conflict is detected on the metadata read.
  assert.deepEqual(calls, ['GET /contents/data/review-queue.json']);
});

/**
 * Parsed-queue cache: loadJson still performs the Contents metadata
 * read on every call (that read reports the blob sha, a content hash),
 * but while the sha is unchanged the parsed document is served from
 * memory — no blob fetch, no multi-MB parse. Writes refresh the cache
 * under the new blob sha, failed writes drop it, and callers always
 * receive a copy they may mutate without corrupting the cache.
 */
test('loadJson serves a repeat read of an oversized file from cache (no second blob fetch)', async () => {
  const payload = JSON.stringify({ version: 1, entries: [{ id: 'a' }] });
  const { fetchImpl, calls } = fakeGithub({ fileText: payload, contentsWithholdsContent: true });
  const s = store(fetchImpl);
  const first = await s.loadJson('data/review-queue.json');
  const second = await s.loadJson('data/review-queue.json');
  assert.deepEqual(second.data, first.data);
  assert.equal(second.sha, 'blob-1');
  assert.deepEqual(calls, [
    'GET /contents/data/review-queue.json',
    'GET /git/blobs/blob-1',
    'GET /contents/data/review-queue.json',
  ]);
});

test('loadJson hands callers a copy: mutation does not leak into the next read', async () => {
  const payload = JSON.stringify({ version: 1, entries: [{ id: 'a', status: 'pending' }] });
  const { fetchImpl } = fakeGithub({ fileText: payload, contentsWithholdsContent: true });
  const s = store(fetchImpl);
  const first = await s.loadJson('data/review-queue.json');
  first.data.entries[0].status = 'approved';
  const second = await s.loadJson('data/review-queue.json');
  assert.equal(second.data.entries[0].status, 'pending');
});

/** Fake GitHub whose file actually changes when a blob is created. */
function statefulGithub({ fileText, fileSha = 'blob-1' } = {}) {
  const calls = [];
  const state = { text: fileText, sha: fileSha };
  const fetchImpl = async (url, opts = {}) => {
    const method = opts.method ?? 'GET';
    const suffix = new URL(url).pathname.replace(/^\/repos\/[^/]+\/[^/]+/, '');
    calls.push(`${method} ${suffix}`);
    if (method === 'GET' && suffix.startsWith('/contents/')) {
      return response(200, { encoding: 'none', size: Buffer.byteLength(state.text), sha: state.sha });
    }
    if (method === 'GET' && suffix.startsWith('/git/blobs/')) {
      return response(200, { content: b64(state.text), encoding: 'base64', sha: state.sha });
    }
    if (method === 'POST' && suffix === '/git/blobs') {
      state.text = Buffer.from(JSON.parse(opts.body).content, 'base64').toString('utf8');
      state.sha = 'blob-new';
      return response(201, { sha: 'blob-new' });
    }
    if (method === 'GET' && suffix === '/git/ref/heads/main') return response(200, { object: { sha: 'commit-head' } });
    if (method === 'GET' && suffix === '/git/commits/commit-head') return response(200, { tree: { sha: 'tree-head' } });
    if (method === 'POST' && suffix === '/git/trees') return response(201, { sha: 'tree-new' });
    if (method === 'POST' && suffix === '/git/commits') return response(201, { sha: 'commit-new' });
    if (method === 'PATCH' && suffix === '/git/refs/heads/main') return response(200, { object: { sha: 'commit-new' } });
    return response(404, {});
  };
  return { fetchImpl, calls, state };
}

test('saveJson refreshes the read cache: a re-read returns the written data without a blob fetch', async () => {
  const { fetchImpl, calls } = statefulGithub({ fileText: JSON.stringify({ version: 1, entries: [] }) });
  const s = store(fetchImpl);
  const before = await s.loadJson('data/review-queue.json');
  assert.deepEqual(before.data, { version: 1, entries: [] });
  const written = bigData();
  await s.saveJson('data/review-queue.json', written, before.sha, 'review: x approved via admin MCP');
  const after = await s.loadJson('data/review-queue.json');
  assert.deepEqual(after.data, written);
  assert.equal(after.sha, 'blob-new');
  assert.ok(!calls.includes('GET /git/blobs/blob-new'), `expected no blob fetch after the write, saw: ${calls.join(', ')}`);
});

test('a failed saveJson drops the read cache, so the next read re-fetches', async () => {
  const payload = JSON.stringify({ version: 1, entries: [{ id: 'a' }] });
  const { fetchImpl, calls } = fakeGithub({ fileText: payload, fileSha: 'blob-current', contentsWithholdsContent: true });
  const s = store(fetchImpl);
  await s.loadJson('data/review-queue.json');
  await assert.rejects(
    s.saveJson('data/review-queue.json', bigData(), 'blob-stale', 'msg'),
    err => err.code === 'QUEUE_CONFLICT' && err.status === 409,
  );
  await s.loadJson('data/review-queue.json');
  assert.equal(calls.filter(call => call === 'GET /git/blobs/blob-current').length, 2);
});
