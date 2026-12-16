// Trasporto REST: base /api/v1, errori {error:{code}}, chiave di idempotenza
// sui comandi, cookie con CSRF per il browser oppure token Bearer.

import type { ApiErrorBody } from './schema';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** errore di rete o hub irraggiungibile: ha senso riprovare */
  get transient(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

/** Testi di riserva quando il server non risponde con un messaggio. */
const fallbackMessages: Record<string, string> = {
  network_error: 'Hub non raggiungibile',
  timeout: "L'hub non ha risposto in tempo",
  bad_response: "Risposta dell'hub non valida",
  unauthorized: 'Accesso scaduto',
  forbidden: 'Operazione non permessa',
  not_found: 'Elemento non trovato',
  server_error: "Errore interno dell'hub",
};

export type Auth =
  | { kind: 'none' }
  | { kind: 'cookie' }
  | {
      kind: 'bearer';
      getToken: () => string | null;
      /** rinnova il token di accesso; restituisce false se non ci riesce */
      refresh?: () => Promise<boolean>;
    };

export interface HttpOptions {
  /** di solito '/api/v1' sulla stessa origine */
  baseUrl?: string;
  auth?: Auth;
  fetch?: typeof fetch;
  timeoutMs?: number;
  /** tentativi in più per i comandi idempotenti quando la rete cade */
  commandRetries?: number;
  /** trasforma un percorso dell'API in un URL da usare in <img> o <video> */
  mediaUrl?: (path: string) => string;
  /** lettura dei cookie, sostituibile nei test */
  readCookie?: (name: string) => string | null;
}

export interface RequestOptions {
  query?: Record<string, string | number | boolean | null | undefined>;
  body?: unknown;
  /** aggiunge Idempotency-Key e riprova con la stessa chiave se la rete cade */
  idempotent?: boolean;
  idempotencyKey?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

function browserCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  for (const part of document.cookie.split(';')) {
    const [k, ...v] = part.trim().split('=');
    if (k === name) return decodeURIComponent(v.join('='));
  }
  return null;
}

export function newIdempotencyKey(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c?.randomUUID) return c.randomUUID();
  return 'k-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
}

export interface Http {
  request<T>(method: Method, path: string, options?: RequestOptions): Promise<T>;
  url(path: string, query?: RequestOptions['query']): string;
  mediaUrl(path: string): string;
  readonly baseUrl: string;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export function createHttp(options: HttpOptions = {}): Http {
  const baseUrl = (options.baseUrl ?? '/api/v1').replace(/\/$/, '');
  const auth: Auth = options.auth ?? { kind: 'cookie' };
  const doFetch = options.fetch ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  const timeoutMs = options.timeoutMs ?? 10000;
  const retries = options.commandRetries ?? 2;
  const readCookie = options.readCookie ?? browserCookie;

  function url(path: string, query?: RequestOptions['query']): string {
    let u = baseUrl + (path.startsWith('/') ? path : '/' + path);
    if (query) {
      const qs = Object.entries(query)
        .filter(([, v]) => v !== undefined && v !== null)
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
        .join('&');
      if (qs) u += (u.includes('?') ? '&' : '?') + qs;
    }
    return u;
  }

  async function once<T>(method: Method, path: string, o: RequestOptions, key: string | null, allowRefresh: boolean): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    let body: BodyInit | undefined;
    if (o.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(o.body);
    }
    if (key) headers['Idempotency-Key'] = key;
    if (auth.kind === 'cookie' && method !== 'GET') {
      const csrf = readCookie('luma_csrf');
      if (csrf) headers['X-CSRF-Token'] = csrf;
    }
    if (auth.kind === 'bearer') {
      const t = auth.getToken();
      if (t) headers['Authorization'] = `Bearer ${t}`;
    }

    const controller = new AbortController();
    const limit = o.timeoutMs ?? timeoutMs;
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, limit);
    const onAbort = () => controller.abort();
    o.signal?.addEventListener('abort', onAbort);

    let res: Response;
    try {
      res = await doFetch(url(path, o.query), {
        method,
        headers,
        body,
        signal: controller.signal,
        credentials: auth.kind === 'cookie' ? 'same-origin' : 'omit',
      });
    } catch (e) {
      if (o.signal?.aborted) throw e;
      const code = timedOut ? 'timeout' : 'network_error';
      throw new ApiError(0, code, fallbackMessages[code]);
    } finally {
      clearTimeout(timer);
      o.signal?.removeEventListener('abort', onAbort);
    }

    if (res.status === 401 && allowRefresh && auth.kind === 'bearer' && auth.refresh) {
      if (await auth.refresh()) return once<T>(method, path, o, key, false);
    }

    if (res.status === 204) return undefined as T;
    const text = await res.text();
    let data: unknown = undefined;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        if (res.ok) throw new ApiError(res.status, 'bad_response', fallbackMessages.bad_response);
      }
    }
    if (!res.ok) {
      const err = (data as ApiErrorBody | undefined)?.error;
      const code = err?.code ?? defaultCode(res.status);
      throw new ApiError(res.status, code, err?.message ?? fallbackMessages[code] ?? `Errore ${res.status}`, err?.details ?? {});
    }
    return data as T;
  }

  async function request<T>(method: Method, path: string, o: RequestOptions = {}): Promise<T> {
    const key = o.idempotent || o.idempotencyKey ? (o.idempotencyKey ?? newIdempotencyKey()) : null;
    let attempt = 0;
    for (;;) {
      try {
        return await once<T>(method, path, o, key, true);
      } catch (e) {
        // Con la chiave di idempotenza ripetere è sicuro: il server non esegue due volte.
        if (key && e instanceof ApiError && e.status === 0 && attempt < retries) {
          attempt++;
          await sleep(300 * attempt);
          continue;
        }
        throw e;
      }
    }
  }

  return {
    request,
    url,
    baseUrl,
    mediaUrl: (path: string) => (options.mediaUrl ? options.mediaUrl(path) : path.startsWith('/api/') ? path : url(path)),
  };
}

function defaultCode(status: number): string {
  if (status === 401) return 'unauthorized';
  if (status === 403) return 'forbidden';
  if (status === 404) return 'not_found';
  if (status >= 500) return 'server_error';
  return 'error_' + status;
}
