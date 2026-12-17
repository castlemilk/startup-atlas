import assert from 'node:assert/strict';
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';
import { stagePreview } from './stage-preview.mjs';

test('the staged DeepHost artifact is standalone, allowlisted, and fails closed', async () => {
  const temp = await mkdtemp(join(tmpdir(), 'atlas-deephost-stage-'));
  try {
    const out = join(temp, 'preview');
    await stagePreview(out);
    const entries = await readdir(out, { recursive: true, withFileTypes: true });
    assert.equal(entries.filter(entry => entry.isFile()).length, 13);
    assert.deepEqual(await readdir(out), ['backend', 'deephost.json', 'handler.ts', 'scripts']);
    assert.deepEqual(await readdir(join(out, 'backend/deephost-parity')),
      ['handler.ts', 'index-publication.ts', 'oauth.ts']);
    assert.deepEqual(JSON.parse(await readFile(join(out, 'deephost.json'), 'utf8')),
      { framework: 'typescript', entry: 'handler.ts', timeoutSeconds: 30 });
    const { default: handler, createOAuthPreview } = await import(pathToFileURL(join(out, 'handler.ts')).href);
    assert.equal(typeof createOAuthPreview, 'function');
    const response = await handler(new Request('https://preview.example/mcp', {
      method: 'POST', headers: { 'X-User-Email': 'owner@example.com' }
    }));
    assert.equal(response.status, 503);
    assert.deepEqual(await response.json(), { error: 'pilot_auth_not_configured' });
    await assert.rejects(stagePreview(out), { code: 'EEXIST' });
  } finally {
    await rm(temp, { recursive: true, force: true });
  }
});
