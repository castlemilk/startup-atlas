// Preview OAuth: exact pre-registered public clients, S256 and read-only tokens.
// State must be shared across workers; take() must atomically read and delete.
import { createHash, randomBytes } from 'node:crypto';
import { verifyGoogleIdToken } from '../mcp/google-auth.mjs';
import { readJson } from '../hosted/src/common.mjs';
import { createReadHandler } from './handler.ts';

const googleAuth = 'https://accounts.google.com/o/oauth2/v2/auth';
const googleToken = 'https://oauth2.googleapis.com/token';
const scope = 'atlas:read';
const token = () => randomBytes(32).toString('base64url');
const hash = (value: string) => createHash('sha256').update(value).digest('base64url');
const opaque = /^[A-Za-z0-9_-]{43}$/;
const verifier = /^[A-Za-z0-9._~-]{43,128}$/;
type RecordValue = { expiresAt: number; [key: string]: string | number };
export type OAuthStore = {
  put(key: string, value: RecordValue): Promise<void>;
  get(key: string): Promise<RecordValue | null>;
  take(key: string): Promise<RecordValue | null>;
};
type Options = {
  origin: string;
  clientId: string;
  redirectUri: string;
  googleClientId: string;
  googleClientSecret: string;
  allowedEmails: string[];
  store: OAuthStore;
  fetcher?: typeof fetch;
};
const headers = { 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff' };
const json = (body: unknown, status = 200) => Response.json(body, { status, headers });
const error = (kind: string, status = 400) => json({ error: kind }, status);
const redirect = (location: string, cookie?: string) => new Response(null, {
  status: 302, headers: { ...headers, Location: location, ...(cookie ? { 'Set-Cookie': cookie } : {}) }
});
const cookiePrefix = '__Host-atlas-preview=';
const cookie = (value: string, maxAge: number) =>
  `${cookiePrefix}${value}; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=${maxAge}`;
const unique = (params: URLSearchParams) => new Set(params.keys()).size === [...params.keys()].length;

export function createOAuthPreview(options: Options) {
  const { origin, clientId, redirectUri, googleClientId, googleClientSecret, store, fetcher = fetch } = options;
  const callback = new URL(redirectUri);
  const allowed = new Set(options.allowedEmails.map(email => email.trim().toLowerCase()).filter(Boolean));
  if (new URL(origin).origin !== origin || !origin.startsWith('https://') ||
      callback.href !== redirectUri || callback.protocol !== 'https:' || callback.hash ||
      callback.username || callback.password ||
      ['code', 'error', 'state'].some(name => callback.searchParams.has(name)) || !clientId || !googleClientId || !googleClientSecret ||
      !allowed.size || !store?.get || !store?.take || !store?.put) {
    throw new Error('Preview OAuth requires HTTPS, an exact registered client, Google config and a shared state store.');
  }
  const resource = origin + '/mcp';
  const callbackUrl = origin + '/oauth/callback';
  const resourceMeta = origin + '/.well-known/oauth-protected-resource/mcp';
  const key = (kind: string, secret: string) => hash(origin + ':' + kind + ':' + secret);
  const save = async (kind: string, lifetime: number, fields: Omit<RecordValue, 'expiresAt'>) => {
    const id = token();
    await store.put(key(kind, id), { ...fields, expiresAt: Date.now() + lifetime * 1000 });
    return id;
  };
  const load = async (kind: string, id: string, consume = false) => {
    if (!opaque.test(id)) return null;
    const k = key(kind, id);
    const record = await (consume ? store.take(k) : store.get(k));
    return record && record.expiresAt > Date.now() ? record : null;
  };
  const read = createReadHandler({ origin, fetcher, authenticate: async request => {
    const match = /^Bearer ([A-Za-z0-9_-]{43})$/i.exec(request.headers.get('Authorization') ?? '');
    const grant = match && await load('access', match[1]);
    return Boolean(grant && grant.resource === resource && grant.scope === scope && allowed.has(String(grant.email)));
  } });
  function returnToClient(state: string, field: 'error' | 'code', value: string) {
    const target = new URL(redirectUri);
    target.searchParams.set(field, value);
    target.searchParams.set('state', state);
    return redirect(target.href, cookie('', 0));
  }

  return async function preview(request: Request) {
    const url = new URL(request.url);
    const p = url.searchParams;
    const method = request.method;
    if (url.origin !== origin || (request.headers.has('Origin') && request.headers.get('Origin') !== origin))
      return error('forbidden_origin', 403);
    if (url.href.length > 8192 || !unique(p)) return error('invalid_request');
    try {
      if (url.pathname === '/mcp') {
        const response = await read(request);
        if (response.status === 401) response.headers.set('WWW-Authenticate', `Bearer resource_metadata="${resourceMeta}"`);
        return response;
      }
      if (method === 'GET' && ['/.well-known/oauth-protected-resource/mcp',
        '/.well-known/oauth-protected-resource'].includes(url.pathname))
        return json({ resource, authorization_servers: [origin], scopes_supported: [scope], bearer_methods_supported: ['header'] });
      if (method === 'GET' && url.pathname === '/.well-known/oauth-authorization-server')
        return json({ issuer: origin, authorization_endpoint: origin + '/oauth/authorize', token_endpoint: origin + '/oauth/token',
          response_types_supported: ['code'], grant_types_supported: ['authorization_code'],
          code_challenge_methods_supported: ['S256'], token_endpoint_auth_methods_supported: ['none'], scopes_supported: [scope] });
      if (method === 'GET' && url.pathname === '/oauth/authorize') {
        const state = p.get('state') ?? '';
        const challenge = p.get('code_challenge') ?? '';
        if (p.get('client_id') !== clientId || p.get('redirect_uri') !== redirectUri ||
            p.get('response_type') !== 'code' || p.get('code_challenge_method') !== 'S256' ||
            !opaque.test(challenge) || state.length < 16 || state.length > 512) return error('invalid_request');
        if (p.get('resource') !== resource) return error('invalid_target');
        if (p.has('scope') && p.get('scope') !== scope) return error('invalid_scope');
        const googleVerifier = token();
        const nonce = token();
        const browser = token();
        const id = await save('login', 300, { state, challenge, googleVerifier, nonce, browser: hash(browser) });
        const next = new URL(googleAuth);
        next.search = new URLSearchParams({ client_id: googleClientId, redirect_uri: callbackUrl, response_type: 'code',
          scope: 'openid email', state: id, nonce, code_challenge: hash(googleVerifier), code_challenge_method: 'S256' }).toString();
        return redirect(next.href, cookie(browser, 300));
      }
      if (method === 'GET' && url.pathname === '/oauth/callback') {
        const id = p.get('state') ?? '';
        const browser = (request.headers.get('Cookie') ?? '').split(';').map(part => part.trim())
          .find(part => part.startsWith(cookiePrefix))?.slice(cookiePrefix.length);
        const expected = browser && opaque.test(browser) && await load('login', id);
        if (!expected || expected.browser !== hash(browser!)) return error('invalid_request');
        const login = await load('login', id, true);
        if (!login || login.browser !== hash(browser!)) return error('invalid_request');
        if (p.has('error') || !p.get('code')) return returnToClient(String(login.state), 'error', 'access_denied');
        let identity;
        try {
          const response = await fetcher(googleToken, { method: 'POST', redirect: 'manual', signal: AbortSignal.timeout(5000),
            body: new URLSearchParams({ client_id: googleClientId, client_secret: googleClientSecret, redirect_uri: callbackUrl,
              code: p.get('code')!, grant_type: 'authorization_code', code_verifier: String(login.googleVerifier) }) });
          if (!response.ok) return error('temporarily_unavailable', 502);
          const { id_token: jwt } = await readJson(response, 65536);
          identity = await verifyGoogleIdToken(jwt, { clientId: googleClientId, nonce: login.nonce,
            fetchImpl: (address, init) => fetcher(address, { ...init, signal: AbortSignal.timeout(5000) }) });
        } catch { return error('access_denied', 403); }
        if (!identity.sub || !allowed.has(identity.email))
          return returnToClient(String(login.state), 'error', 'access_denied');
        const code = await save('code', 60, { email: identity.email, challenge: login.challenge, resource, clientId, redirectUri });
        return returnToClient(String(login.state), 'code', code);
      }
      if (method === 'POST' && url.pathname === '/oauth/token') {
        if (request.headers.has('Authorization') || p.size ||
            request.headers.get('Content-Type')?.split(';', 1)[0]?.trim().toLowerCase() !== 'application/x-www-form-urlencoded')
          return error('invalid_request');
        const reader = request.body?.getReader();
        if (!reader) return error('invalid_request');
        const chunks: Uint8Array[] = [];
        const deadline = AbortSignal.timeout(5000);
        let size = 0;
        const timedOut = new Promise<never>((_, reject) => deadline.addEventListener('abort', () => reject(new Error('timeout')), { once: true }));
        try {
          while (true) {
            const item = await Promise.race([reader.read(), timedOut]);
            if (item.done) break;
            size += item.value.byteLength;
            if (size > 8192) return error('invalid_request', 413);
            chunks.push(item.value);
          }
        } finally { void reader.cancel().catch(() => {}); }
        const form = new URLSearchParams(Buffer.concat(chunks).toString('utf8'));
        if (!unique(form) || form.get('client_id') !== clientId || form.get('redirect_uri') !== redirectUri)
          return error('invalid_request');
        if (form.get('grant_type') !== 'authorization_code') return error('unsupported_grant_type');
        if (form.get('resource') !== resource) return error('invalid_target');
        if (form.has('scope') || form.has('client_secret')) return error('invalid_request');
        const code = form.get('code') ?? '';
        const proof = form.get('code_verifier') ?? '';
        if (!verifier.test(proof)) return error('invalid_grant');
        const challenge = hash(proof);
        const candidate = await load('code', code);
        const valid = (value: RecordValue | null) => value && value.challenge === challenge &&
          value.clientId === clientId && value.redirectUri === redirectUri && value.resource === resource &&
          allowed.has(String(value.email));
        if (!valid(candidate)) return error('invalid_grant');
        const grant = await load('code', code, true);
        if (!valid(grant)) return error('invalid_grant');
        const accessToken = await save('access', 900, { email: grant!.email, scope, resource });
        return json({ access_token: accessToken, token_type: 'Bearer', expires_in: 900, scope });
      }
      return error('not_found', 404);
    } catch { return error('temporarily_unavailable', 503); }
  };
}
