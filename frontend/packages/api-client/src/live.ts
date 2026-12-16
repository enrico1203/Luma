// Connessione WebSocket a /api/v1/ws: fotografia iniziale, poi modifiche
// numerate. Se cade la connessione si chiede di ripartire
// dall'ultimo ricevuto ("resume"); il server rimanda le modifiche mancanti o
// una nuova fotografia. Riconnessione con attese crescenti.

import { applyPatch } from './patch';
import type { ClientMessage, LiveEvent, ServerMessage, State } from './schema';

export type LiveStatus = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed';

export interface SocketLike {
  readyState: number;
  send(data: string): void;
  close(code?: number, reason?: string): void;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev: { code?: number }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
}

export type SocketFactory = (url: string) => SocketLike;

export interface Backoff {
  initialMs: number;
  maxMs: number;
  factor: number;
  /** variazione casuale, 0.2 = ±20% */
  jitter: number;
}

export interface LiveOptions {
  url: string;
  socket?: SocketFactory;
  /** Prima di riprovare, lascia al client il tempo di rinnovare la sessione. */
  onUnauthorized?: () => Promise<void>;
  backoff?: Partial<Backoff>;
  /** dopo quanti ms di connessione stabile l'attesa torna al minimo */
  stableAfterMs?: number;
  random?: () => number;
  timers?: {
    set(cb: () => void, ms: number): unknown;
    clear(h: unknown): void;
  };
}

export type LiveMessage =
  | { type: 'snapshot'; state: State; seq: number }
  | { type: 'patch'; path: string; value: unknown; remove: boolean; seq: number }
  | { type: 'event'; event: LiveEvent; seq: number }
  | { type: 'status'; status: LiveStatus };

const OPEN = 1;

export function nextDelay(attempt: number, b: Backoff, random: () => number): number {
  const base = Math.min(b.maxMs, b.initialMs * Math.pow(b.factor, attempt));
  const spread = base * b.jitter;
  return Math.max(0, Math.round(base - spread + random() * spread * 2));
}

/** Indirizzo del WebSocket sulla stessa origine della pagina. */
export function sameOriginWsUrl(path = '/api/v1/ws'): string {
  if (typeof location === 'undefined') return path;
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${location.host}${path}`;
}

export class LiveConnection {
  state: State | null = null;
  seq = 0;
  status: LiveStatus = 'idle';
  /** numero di riconnessioni dall'avvio, utile per la diagnostica */
  reconnects = 0;

  private socket: SocketLike | null = null;
  private listeners = new Set<(m: LiveMessage) => void>();
  private attempt = 0;
  private retryTimer: unknown = null;
  private stableTimer: unknown = null;
  private stopped = false;
  private backoff: Backoff;
  private opts: LiveOptions;
  private timers: NonNullable<LiveOptions['timers']>;
  private random: () => number;

  constructor(options: LiveOptions) {
    this.opts = options;
    this.backoff = { initialMs: 500, maxMs: 15000, factor: 2, jitter: 0.2, ...options.backoff };
    this.timers = options.timers ?? { set: (cb, ms) => setTimeout(cb, ms), clear: (h) => clearTimeout(h as ReturnType<typeof setTimeout>) };
    this.random = options.random ?? Math.random;
  }

  subscribe(listener: (m: LiveMessage) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  connect() {
    this.stopped = false;
    this.open();
  }

  close() {
    this.stopped = true;
    this.clearTimers();
    const s = this.socket;
    this.socket = null;
    if (s) {
      s.onclose = null;
      s.close(1000, 'chiusura');
    }
    this.setStatus('closed');
  }

  /** Forza una riconnessione, per esempio quando torna la rete. */
  reconnectNow() {
    if (this.stopped) return;
    this.clearTimers();
    this.attempt = 0;
    const s = this.socket;
    this.socket = null;
    if (s) {
      s.onclose = null;
      s.close(4000, 'riconnessione');
    }
    this.open();
  }

  private open() {
    this.clearTimers();
    this.setStatus(this.reconnects > 0 || this.seq > 0 ? 'reconnecting' : 'connecting');
    const factory: SocketFactory = this.opts.socket ?? ((u) => new WebSocket(u) as unknown as SocketLike);
    let s: SocketLike;
    try {
      s = factory(this.opts.url);
    } catch {
      this.scheduleRetry();
      return;
    }
    this.socket = s;
    s.onopen = () => {
      if (this.socket !== s) return;
      this.setStatus('open');
      if (this.seq > 0) this.sendResume();
      this.stableTimer = this.timers.set(() => {
        this.attempt = 0;
      }, this.opts.stableAfterMs ?? 5000);
    };
    s.onmessage = (ev) => {
      if (this.socket !== s) return;
      this.handle(ev.data);
    };
    s.onerror = () => {
      /* segue sempre onclose */
    };
    s.onclose = async ({ code }) => {
      if (this.socket !== s) return;
      if (code === 4401 && this.opts.onUnauthorized) {
        this.clearTimers();
        this.setStatus('reconnecting');
        try {
          await this.opts.onUnauthorized();
        } catch {
          // Un errore di rete segue la stessa attesa delle disconnessioni.
        }
        if (this.socket !== s) return;
      }
      this.socket = null;
      if (this.stopped) return;
      this.scheduleRetry();
    };
  }

  private scheduleRetry() {
    this.clearTimers();
    this.setStatus('reconnecting');
    const delay = nextDelay(this.attempt, this.backoff, this.random);
    this.attempt++;
    this.reconnects++;
    this.retryTimer = this.timers.set(() => this.open(), delay);
  }

  private sendResume() {
    const msg: ClientMessage = { type: 'resume', seq: this.seq };
    if (this.socket && this.socket.readyState === OPEN) this.socket.send(JSON.stringify(msg));
  }

  private handle(raw: unknown) {
    let msg: ServerMessage;
    try {
      msg = typeof raw === 'string' ? JSON.parse(raw) : (raw as ServerMessage);
    } catch {
      return;
    }
    if (!msg || typeof msg !== 'object') return;

    if (msg.type === 'snapshot') {
      this.state = msg.state;
      this.seq = msg.seq;
      this.emit({ type: 'snapshot', state: msg.state, seq: msg.seq });
      return;
    }

    if (msg.type !== 'patch' && msg.type !== 'event') return;
    if (!this.state) return; // senza fotografia non si applica nulla
    if (msg.seq <= this.seq) return; // già visto (dopo un resume)
    // Il server raggruppa le patch e filtra gli eventi in base ai permessi.
    // Sullo stesso WebSocket l'ordine è garantito, la numerazione può saltare.
    this.seq = msg.seq;
    if (msg.type === 'patch') {
      const remove = msg.op === 'remove';
      applyPatch(this.state as unknown as Record<string, unknown>, msg.path, msg.value, remove);
      this.emit({ type: 'patch', path: msg.path, value: msg.value, remove, seq: msg.seq });
    } else {
      this.emit({ type: 'event', event: msg.event, seq: msg.seq });
    }
  }

  private emit(m: LiveMessage) {
    for (const l of Array.from(this.listeners)) l(m);
  }

  private setStatus(s: LiveStatus) {
    if (this.status === s) return;
    this.status = s;
    this.emit({ type: 'status', status: s });
  }

  private clearTimers() {
    if (this.retryTimer !== null) this.timers.clear(this.retryTimer);
    if (this.stableTimer !== null) this.timers.clear(this.stableTimer);
    this.retryTimer = null;
    this.stableTimer = null;
  }
}
