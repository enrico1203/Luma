// Chiamate tipizzate su qualunque operazione di contracts/openapi.json, usate
// dalla console: api.GET('/api/v1/rooms'), api.POST('/api/v1/rooms', { body }).
// Un errore dell'API diventa un'eccezione ApiError, quindi dopo await `data`
// è sempre presente.

import createFetchClient, { type Middleware } from 'openapi-fetch';
import type { paths } from './generati/api';
import { ApiError, newIdempotencyKey } from './http';

function cookie(name: string): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|;\\s*)${name}=([^;]+)`));
  return m ? decodeURIComponent(m[1]) : null;
}

const regole: Middleware = {
  onRequest({ request }) {
    if (request.method !== 'GET') {
      const csrf = cookie('luma_csrf');
      if (csrf) request.headers.set('X-CSRF-Token', csrf);
      request.headers.set('Idempotency-Key', newIdempotencyKey());
    }
    return request;
  },
  async onResponse({ response }) {
    if (response.ok) return response;
    const body = (await response
      .clone()
      .json()
      .catch(() => null)) as { error?: { code: string; message: string; details?: Record<string, unknown> } } | null;
    const e = body?.error;
    throw new ApiError(response.status, e?.code ?? 'server_error', e?.message ?? `Errore ${response.status}`, e?.details);
  },
};

export function createApi(baseUrl = '', invia?: (request: Request) => Promise<Response>) {
  const api = createFetchClient<paths>({ baseUrl, credentials: 'same-origin', fetch: invia ?? globalThis.fetch });
  api.use(regole);
  return api;
}

export type Api = ReturnType<typeof createApi>;
