import { readJson } from '../hosted/src/common.mjs';

export const atlasIndexBase = 'https://storage.googleapis.com/single-station-515408-g9-atlas-index/';
export const atlasIndexStatusDescription = 'Read the public SQL index publication receipt: version, source revision, reviewed corpus digest, and row counts, compared with main. Does not trigger a build or check Parquet contents. Different Git revisions alone do not imply stale data.';
const sha1 = /^[a-f0-9]{40}$/;
const sha256 = /^[a-f0-9]{64}$/;
const versionPattern = /^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/;
const isRecord = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value);
const matches = (value: unknown, pattern: RegExp): value is string => typeof value === 'string' && pattern.test(value);

export async function getIndexPublication(fetcher: typeof fetch, getMainRevision: () => Promise<unknown>) {
  async function load(path: string) {
    const response = await fetcher(atlasIndexBase + path, {
      headers: { Accept: 'application/json', 'Cache-Control': 'no-cache' },
      redirect: 'manual', signal: AbortSignal.timeout(5000)
    });
    if (!response.ok) throw new Error('Index metadata unavailable');
    return readJson(response, 65536);
  }

  const [latest, main] = await Promise.allSettled([load('latest.json'), getMainRevision()]);
  const mainRevision = main.status === 'fulfilled' && matches(main.value, sha1) ? main.value : null;
  const result = { mainRevision, index: null, revisionComparison: 'unknown' };
  if (latest.status === 'rejected') return { ...result, publicationStatus: 'unavailable' };
  const pointer = latest.value;
  if (!isRecord(pointer) || !matches(pointer.version, versionPattern) ||
      pointer.manifest !== `v1/${pointer.version}/manifest.json` ||
      !matches(pointer.source_revision, sha1) ||
      typeof pointer.generated_at !== 'string' || !Number.isFinite(Date.parse(pointer.generated_at)) ||
      !isRecord(pointer.tables)) return { ...result, publicationStatus: 'inconsistent_metadata' };

  let manifest;
  try { manifest = await load(pointer.manifest); }
  catch { return { ...result, publicationStatus: 'unavailable' }; }
  const corpusDigest = manifest?.corpus?.reviewed_manifest_sha256;
  const rowCounts = Object.entries(pointer.tables);
  if (manifest?.version !== 1 || manifest.index_version !== pointer.version ||
      manifest.generated_at !== pointer.generated_at || manifest.source_revision !== pointer.source_revision ||
      !matches(corpusDigest, sha256) || !pointer.version.endsWith('-' + corpusDigest.slice(0, 8)) ||
      !isRecord(manifest.tables) || rowCounts.length === 0 || Object.keys(manifest.tables).length !== rowCounts.length ||
      rowCounts.some(([name, count]) => !/^[a-z][a-z0-9_]{0,63}$/.test(name) ||
        !Number.isSafeInteger(count) || Number(count) < 0 || !Object.hasOwn(manifest.tables, name) ||
        manifest.tables[name]?.rows !== count))
    return { ...result, publicationStatus: 'inconsistent_metadata' };

  return {
    mainRevision,
    publicationStatus: 'metadata_verified',
    revisionComparison: mainRevision ? (pointer.source_revision === mainRevision ? 'matches_main' : 'different_revision') : 'unknown',
    index: { version: pointer.version, sourceRevision: pointer.source_revision, generatedAt: pointer.generated_at, corpusDigest, rowCounts: pointer.tables }
  };
}
