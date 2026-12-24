import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, sign } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { createOAuthPreview, type OAuthStore } from './oauth.ts';

const origin = 'https://preview.example';
const redirectUri = 'https://client.example/callback';
const resource = origin + '/mcp';
const proof = 'z'.repeat(48);
const digest = (value: string) => createHash('sha256').update(value).digest('base64url');
const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const token = (claims: Record<string, unknown>) => {
  const enc = (obj: unknown) => Buffer.from(JSON.stringify(obj)).toString('base64url');
  const data = enc({ alg: 'RS256', kid: 'test-key' }) + '.' + enc(claims);
  return data + '.' + sign('RSA-SHA256', Buffer.from(data), privateKey).toString('base64url');
};
const req = (path: string, init?: RequestInit) => new Request(origin + path, init);
const requestMcp = (bearer?: string, method='tools/list', params={}) => req('/mcp', {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-User-Email': 'owner@example.com',
    ...(bearer ? { Authorization: 'Bearer ' + bearer } : {}) },
  body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params })
});
const authParams = { response_type: 'code', client_id: 'registered', redirect_uri: redirectUri,
  code_challenge: digest(proof), code_challenge_method: 'S256', resource, state: 'opaque-client-state' };
const auth = (overrides = {}) => req('/oauth/authorize?' + new URLSearchParams({ ...authParams, ...overrides }));
const exchange = (code: string, overrides = {}) => req('/oauth/token', { method: 'POST', body: new URLSearchParams({
  client_id: 'registered', redirect_uri: redirectUri, resource, code,
  grant_type: 'authorization_code', code_verifier: proof, ...overrides
}) });

test('full OAuth discovery and sign-in across workers uses one-time browser state and PKCE', async () => {
  const directory = mkdtempSync(join(tmpdir(), 'atlas-oauth-'));
  const file = join(directory, 'preview-test.db');
  const connections: DatabaseSync[] = [];
  let nonce = '', googlePkce = '', email = 'owner@example.com', audience = 'google-test';
  let exchanges = 0;
  function open() {
    const db = new DatabaseSync(file);
    connections.push(db);
    db.exec('CREATE TABLE IF NOT EXISTS oauth (key TEXT PRIMARY KEY, value TEXT NOT NULL)');
    const parse = (row: Record<string, unknown> | undefined) => row ? JSON.parse(String(row.value)) : null;
    const store: OAuthStore = {
      async put(key, value) { db.prepare('INSERT INTO oauth VALUES(?, ?)').run(key, JSON.stringify(value)); },
      async get(key) { return parse(db.prepare('SELECT value FROM oauth WHERE key=?').get(key)); },
      async take(key) { return parse(db.prepare('DELETE FROM oauth WHERE key=? RETURNING value').get(key)); }
    };
    return createOAuthPreview({ origin, redirectUri, clientId: 'registered',
      googleClientId: 'google-test', googleClientSecret: 'fake-only', allowedEmails: ['owner@example.com'], store,
      fetcher: async (endpoint, init) => {
        if (endpoint === 'https://oauth2.googleapis.com/token') {
          exchanges++;
          assert.equal(init?.redirect, 'manual');
          const form = init?.body as URLSearchParams;
          assert.equal(form.get('redirect_uri'), origin + '/oauth/callback');
          assert.equal(digest(form.get('code_verifier')!), googlePkce);
          return Response.json({ id_token: token({ email, sub: 'account', email_verified: true,
            iss: 'https://accounts.google.com', aud: audience, nonce, exp: Math.floor(Date.now() / 1000) + 60 }) });
        }
        if (endpoint === 'https://www.googleapis.com/oauth2/v3/certs')
          return Response.json({ keys: [{ ...publicKey.export({ format: 'jwk' }), kid: 'test-key' }] });
        throw new Error('Unexpected upstream');
      }
    });
  }
  try {
    const a = open();
    await assert.rejects(async () => createOAuthPreview({ origin } as never));
    const challenge = await a(requestMcp());
    assert.equal(challenge.status, 401);
    assert.match(challenge.headers.get('WWW-Authenticate')!, /oauth-protected-resource\/mcp/);
    const metadata = await (await a(req('/.well-known/oauth-protected-resource/mcp'))).json();
    assert.equal(metadata.resource, resource);
    const issuer = await (await a(req('/.well-known/oauth-authorization-server'))).json();
    assert.deepEqual(issuer.code_challenge_methods_supported, ['S256']);
    assert.equal(issuer.registration_endpoint, undefined);
    assert.equal((await a(auth({ redirect_uri: 'https://wrong.example/callback' }))).status, 400);
    assert.equal((await a(auth({ code_challenge_method: 'plain' }))).status, 400);
    assert.equal((await a(auth({ resource: 'https://other.example/mcp' }))).status, 400);

    async function start() {
      const login = await a(auth());
      assert.equal(login.status, 302);
      const next = new URL(login.headers.get('Location')!);
      assert.equal(next.origin, 'https://accounts.google.com');
      nonce = next.searchParams.get('nonce')!;
      googlePkce = next.searchParams.get('code_challenge')!;
      assert.notEqual(googlePkce, authParams.code_challenge);
      const endpoint = '/oauth/callback?code=mock-google-code&state=' + next.searchParams.get('state');
      const cookie = login.headers.get('Set-Cookie')!;
      assert.match(cookie, /Secure; HttpOnly; SameSite=Lax/);
      return [endpoint, { headers: { Cookie: cookie.split(';')[0] } }] as const;
    }

    const [endpoint, init] = await start();
    connections[0].close(); // Restart the worker after starting sign-in.
    connections.shift();
    const b = open();
    const c = open();
    assert.equal((await b(req(endpoint))).status, 400);
    const results = await Promise.all([b(req(endpoint, init)), c(req(endpoint, init))]);
    assert.deepEqual(results.map(x => x.status).sort(), [302, 400]);
    assert.equal(exchanges, 1);
    const target = new URL(results.find(x => x.status === 302)!.headers.get('Location')!);
    assert.equal(target.origin + target.pathname, redirectUri);
    assert.equal(target.searchParams.get('state'), authParams.state);
    const code = target.searchParams.get('code')!;
    assert.equal((await b(exchange(code, { code_verifier: 'a'.repeat(48) }))).status, 400);
    assert.equal((await b(exchange(code, { resource: 'https://other.example/mcp' }))).status, 400);
    const pair = await Promise.all([b(exchange(code)), c(exchange(code))]);
    assert.deepEqual(pair.map(x => x.status).sort(), [200, 400]);
    const body = await pair.find(x => x.status === 200)!.json();
    const d = open();
    const discovery = await (await d(requestMcp(body.access_token))).json();
    assert.equal(discovery.result.tools.length, 4);
    assert.equal((await (await d(requestMcp(body.access_token, 'tools/call', { name: 'atlas_propose_startup' }))).json()).result.isError, true);
    assert.equal((await d(requestMcp(token({ email })))).status, 401);
    for (const db of connections) db.exec("UPDATE oauth SET value=json_set(value,'$.expiresAt',0)");
    assert.equal((await d(requestMcp(body.access_token))).status, 401);

    // Restarted workers continue to reject signed identities outside the allowlist or wrong audience.
    email = 'someone-else@example.com';
    const startAgain = async () => {
      const login = await d(auth());
      const next = new URL(login.headers.get('Location')!);
      nonce = next.searchParams.get('nonce')!;
      googlePkce = next.searchParams.get('code_challenge')!;
      return d(req('/oauth/callback?code=mock-google-code&state=' + next.searchParams.get('state'),
        { headers: { Cookie: login.headers.get('Set-Cookie')!.split(';')[0] } }));
    };
    assert.equal(new URL((await startAgain()).headers.get('Location')!).searchParams.get('error'), 'access_denied');
    email = 'owner@example.com';
    audience = 'wrong-app';
    assert.equal((await startAgain()).status, 403);
  } finally {
    for (const db of connections) db.close();
    rmSync(directory, { recursive: true, force: true });
  }
});
