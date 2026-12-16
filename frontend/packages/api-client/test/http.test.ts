import { describe, expect, it, vi } from 'vitest';
import { ApiError, createHttp, createClient } from '../src';

function fakeFetch(responses: Array<Response | Error>) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fn = vi.fn(async (url: RequestInfo | URL, init: RequestInit = {}) => {
    calls.push({ url: String(url), init });
    const r = responses.shift();
    if (!r) throw new Error('nessuna risposta preparata');
    if (r instanceof Error) throw r;
    return r;
  });
  return { fn: fn as unknown as typeof fetch, calls };
}

const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('http', () => {
  it('usa la base /api/v1 e la query', async () => {
    const f = fakeFetch([ok({ items: [], next_cursor: null })]);
    const http = createHttp({ fetch: f.fn });
    await http.request('GET', '/routines', { query: { limit: 5, cursor: null } });
    expect(f.calls[0].url).toBe('/api/v1/routines?limit=5');
  });

  it('trasforma {error:{code}} in ApiError con codice e messaggio', async () => {
    const f = fakeFetch([ok({ error: { code: 'node_not_found', message: 'Nodo non trovato', details: { id: 'n9' } } }, 404)]);
    const http = createHttp({ fetch: f.fn });
    const e = (await http.request('GET', '/nodes/n9').catch((x: unknown) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe('node_not_found');
    expect(e.status).toBe(404);
    expect(e.message).toBe('Nodo non trovato');
    expect(e.details).toEqual({ id: 'n9' });
  });

  it('usa un codice di riserva quando il corpo non è JSON', async () => {
    const f = fakeFetch([new Response('<html>bad gateway</html>', { status: 502 })]);
    const e = (await createHttp({ fetch: f.fn }).request('GET', '/state').catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('server_error');
    expect(e.transient).toBe(true);
  });

  it('manda X-CSRF-Token dal cookie solo nelle richieste che modificano', async () => {
    const f = fakeFetch([ok({}), ok({})]);
    const http = createHttp({ fetch: f.fn, auth: { kind: 'cookie' }, readCookie: (n) => (n === 'luma_csrf' ? 'abc' : null) });
    await http.request('GET', '/state');
    await http.request('POST', '/routines', { body: {} });
    expect(new Headers(f.calls[0].init.headers).get('X-CSRF-Token')).toBeNull();
    expect(new Headers(f.calls[1].init.headers).get('X-CSRF-Token')).toBe('abc');
    expect(f.calls[1].init.credentials).toBe('same-origin');
  });

  it('con bearer manda il token e rinnova una volta dopo 401', async () => {
    let token = 'vecchio';
    const refresh = vi.fn(async () => {
      token = 'nuovo';
      return true;
    });
    const f = fakeFetch([ok({ error: { code: 'unauthorized', message: 'Accesso scaduto' } }, 401), ok({ ok: 1 })]);
    const http = createHttp({ fetch: f.fn, auth: { kind: 'bearer', getToken: () => token, refresh } });
    const r = await http.request<{ ok: number }>('GET', '/state');
    expect(r.ok).toBe(1);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(new Headers(f.calls[0].init.headers).get('Authorization')).toBe('Bearer vecchio');
    expect(new Headers(f.calls[1].init.headers).get('Authorization')).toBe('Bearer nuovo');
    expect(f.calls[1].init.credentials).toBe('omit');
  });

  it('i comandi hanno una Idempotency-Key e la ripetono quando la rete cade', async () => {
    const f = fakeFetch([new TypeError('rete'), ok({ command_id: 'c1', status: 'sent' }, 202)]);
    const client = createClient({ fetch: f.fn, commandRetries: 2 });
    const r = await client.devices.command('led', { capability: 'switch', value: true });
    expect(r).toEqual({ command_id: 'c1', status: 'sent' });
    const k1 = new Headers(f.calls[0].init.headers).get('Idempotency-Key');
    const k2 = new Headers(f.calls[1].init.headers).get('Idempotency-Key');
    expect(k1).toBeTruthy();
    expect(k1).toBe(k2);
    expect(JSON.parse(f.calls[0].init.body as string)).toEqual({ capability: 'switch', value: true });
  });

  it('senza chiave di idempotenza non ripete', async () => {
    const f = fakeFetch([new TypeError('rete'), ok({})]);
    const e = (await createHttp({ fetch: f.fn }).request('PUT', '/layouts/kiosk', { body: {} }).catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('network_error');
    expect(f.calls.length).toBe(1);
  });

  it('scade dopo il tempo massimo', async () => {
    const never = vi.fn((_u: RequestInfo | URL, init: RequestInit = {}) =>
      new Promise<Response>((_, reject) => init.signal?.addEventListener('abort', () => reject(new DOMException('x', 'AbortError')))),
    );
    const e = (await createHttp({ fetch: never as unknown as typeof fetch, timeoutMs: 20 }).request('GET', '/state').catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('timeout');
  });

  it('204 restituisce undefined', async () => {
    const f = fakeFetch([new Response(null, { status: 204 })]);
    expect(await createHttp({ fetch: f.fn }).request('DELETE', '/routines/r1')).toBeUndefined();
  });
});
