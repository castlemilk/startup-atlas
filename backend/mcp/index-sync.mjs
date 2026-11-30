import { createHash } from 'node:crypto';
import { constants } from 'node:fs';
import { open } from 'node:fs/promises';
import path from 'node:path';
import { REVIEWED_FILES } from './corpus.mjs';
import { DEFAULT_INDEX_BUCKET } from './crawl-status.mjs';

const INDEX_BASE = 'https://storage.googleapis.com/' + DEFAULT_INDEX_BUCKET + '/';
const MAX_JSON = 64 * 1024;
const MAX_FILE = 5_000_000;
const digest = /^[a-f0-9]{64}$/;
const version = /^\d{8}T\d{6}Z-[a-f0-9]{8}$/;
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);

async function getJson(fetchImpl, key) {
  const response = await fetchImpl(INDEX_BASE + key, {
    redirect: 'error', signal: AbortSignal.timeout(4000), cache: 'no-store',
    headers: { Accept: 'application/json' },
  });
  if (!response.ok || !response.body) {
    await response.body?.cancel();
    throw new Error('Unavailable response');
  }
  const reader = response.body.getReader();
  const chunks = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > MAX_JSON) throw new Error('Oversize response');
      chunks.push(value);
    }
  } finally {
    // Do not leave a large or interrupted response downloading.
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
}

async function checkoutFile(root, name) {
  const handle = await open(path.join(root, 'data', name), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = await handle.stat();
    if (!info.isFile() || info.size > MAX_FILE) throw new Error('Invalid reviewed file');
    const data = Buffer.alloc(info.size + 1);
    let offset = 0;
    while (offset < data.length) {
      const { bytesRead } = await handle.read(data, offset, data.length - offset, offset);
      if (!bytesRead) break;
      offset += bytesRead;
    }
    if (offset !== info.size) throw new Error('Changed reviewed file');
    return { sha256: createHash('sha256').update(data.subarray(0, offset)).digest('hex'), bytes: offset };
  } finally {
    await handle.close();
  }
}

export async function getIndexSync(root, fetchImpl = fetch) {
  const unknown = reason => ({ status: 'unknown', reason, scope: 'server_checkout_vs_public_sql_index' });
  let pointer, manifest;
  try { pointer = await getJson(fetchImpl, 'latest.json'); }
  catch { return unknown('pointer_unavailable'); }
  if (!object(pointer) || typeof pointer.version !== 'string' || !version.test(pointer.version)
      || pointer.manifest !== 'v1/' + pointer.version + '/manifest.json'
      || typeof pointer.source_revision !== 'string'
      || !/^(?:[a-f0-9]{40})?$/.test(pointer.source_revision)) return unknown('invalid_pointer');
  try { manifest = await getJson(fetchImpl, pointer.manifest); }
  catch { return unknown('manifest_unavailable'); }
  if (!object(manifest) || manifest.version !== 1 || manifest.index_version !== pointer.version
      || manifest.source_revision !== pointer.source_revision || manifest.generated_at !== pointer.generated_at
      || typeof manifest.generated_at !== 'string' || !Number.isFinite(Date.parse(manifest.generated_at))) {
    return unknown('pointer_manifest_disagreement');
  }
  if (!object(pointer.tables) || !object(manifest.tables) || !Object.keys(pointer.tables).length
      || Object.keys(pointer.tables).length !== Object.keys(manifest.tables).length
      || Object.entries(pointer.tables).some(([name, rows]) =>
        !Number.isSafeInteger(rows) || rows < 0 || !Object.hasOwn(manifest.tables, name)
        || manifest.tables[name]?.rows !== rows)) return unknown('pointer_manifest_disagreement');
  const published = manifest.corpus?.files;
  const corpusHash = manifest.corpus?.reviewed_manifest_sha256;
  if (!object(published) || Object.keys(published).length !== REVIEWED_FILES.length
      || typeof corpusHash !== 'string' || !digest.test(corpusHash)
      || REVIEWED_FILES.some(name => {
        const item = published[name];
        return !object(item) || typeof item.sha256 !== 'string' || !digest.test(item.sha256)
          || !Number.isSafeInteger(item.bytes) || item.bytes < 0;
      })) return unknown('incomplete_corpus_manifest');
  const local = await Promise.all(REVIEWED_FILES.map(name => checkoutFile(root, name).catch(() => null)));
  const unavailableFiles = REVIEWED_FILES.filter((_, i) => local[i] === null);
  if (unavailableFiles.length) return { ...unknown('checkout_unavailable'), unavailableFiles };
  const differingFiles = REVIEWED_FILES.filter((name, i) => local[i].sha256 !== published[name].sha256
    || local[i].bytes !== published[name].bytes);
  return {
    status: differingFiles.length ? 'differs_from_checkout' : 'matches_checkout',
    scope: 'server_checkout_vs_public_sql_index',
    indexVersion: pointer.version, indexSourceRevision: pointer.source_revision || null,
    reviewedManifestSha256: corpusHash, differingFiles,
  };
}
