// Create a clean, dependency-free DeepHost artifact; no deploy or auth setup.
import { copyFile, mkdir, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const sources = [
  'backend/deephost-parity/handler.ts',
  'backend/deephost-parity/index-publication.ts',
  'backend/deephost-parity/oauth.ts',
  'backend/mcp/google-auth.mjs',
  ...['common', 'coverage', 'coverage-kpis', 'github', 'startup-edit', 'startup-record']
    .map(name => `backend/hosted/src/${name}.mjs`),
  'scripts/catalogue-entries.mjs',
];

export async function stagePreview(directory) {
  const out = resolve(directory);
  await mkdir(out); // Must be new: never mix the allowlist with existing files.
  for (const source of sources) {
    const target = join(out, source);
    await mkdir(dirname(target), { recursive: true });
    await copyFile(join(root, source), target);
  }
  await writeFile(join(out, 'deephost.json'), JSON.stringify({
    framework: 'typescript', entry: 'handler.ts', timeoutSeconds: 30
  }, null, 2) + '\n');
  await writeFile(join(out, 'handler.ts'),
    "export { default } from './backend/deephost-parity/handler.ts';\n" +
    "export { createOAuthPreview } from './backend/deephost-parity/oauth.ts';\n");
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.length !== 3) {
    console.error('Usage: node stage-preview.mjs <new directory>');
    process.exitCode = 2;
  } else {
    await stagePreview(process.argv[2]);
  }
}
