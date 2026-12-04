import { stat } from 'node:fs/promises';

/**
 * Cache key for a set of files, from each file's inode, size and mtime.
 * Any rewrite changes the key — including the stores' own atomic
 * rename-writes, which replace the inode — while an untouched file
 * keeps it, so a snapshot cached under a key is only ever served for
 * the exact file states it was parsed from. Returns null when a file
 * cannot be stat'ed; callers treat null as "no cache" and read as
 * before, so a missing file still fails at read time exactly as it
 * did without the cache.
 */
export async function filesCacheKey(files) {
  try {
    const parts = [];
    for (const file of files) {
      const info = await stat(file);
      parts.push(`${info.ino}:${info.size}:${info.mtimeMs}`);
    }
    return parts.join('|');
  } catch {
    return null;
  }
}
