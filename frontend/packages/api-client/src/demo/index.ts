// Backend finto in memoria per la modalità demo (?demo=1 o VITE_LUMA_DEMO=1).
// Espone gli stessi tipi dell'API vera: un `fetch` che risponde alle rotte
// REST e un WebSocket finto che manda fotografia, modifiche ed esiti dei comandi.
// Tutti i dati di esempio stanno in ./dati.ts.

import { applyPatch } from '../patch';
import type { SocketLike } from '../live';
import { connect, type ConnectOptions } from '../index';
import type {
  CommandAccepted,
  CommandStatus,
  Layout,
  LayoutCard,
  Routine,
  RoutineDraft,
  ServerMessage,
  State,
} from '../schema';
import {
  createDemoState,
  demoClips,
  demoGoals,
  demoHistory,
  demoLayout,
  demoOutputs,
  demoPendingNodes,
  demoPlaces,
  demoQueue,
  demoTemperature,
  demoTracks,
  demoWifi,
  type Scenario,
} from './dati';

export type { Scenario } from './dati';

export interface DemoOptions {
  scenario?: Scenario;
  /** orologio sostituibile nei test */
  now?: () => Date;
  /** ritardo della conferma dei comandi, in ms */
  commandDelayMs?: number;
  /** ritardo delle risposte REST, in ms */
  latencyMs?: number;
  /** aggiornamenti periodici dei sensori e della musica */
  live?: boolean;
  /** PIN delle impostazioni accettato dal backend finto */
  pin?: string;
  /** URL delle immagini al posto di quelle della telecamera */
  media?: { cameraFrame?: string; clipThumbnail?: string };
}

interface PendingTimer {
  id: ReturnType<typeof setTimeout>;
}

const json = (status: number, body: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

const fail = (status: number, code: string, message: string) => json(status, { error: { code, message, details: {} } });

let commandCounter = 0;

export class DemoBackend {
  state: State;
  layout: Layout;
  seq = 1;
  readonly options: Required<Pick<DemoOptions, 'commandDelayMs' | 'latencyMs' | 'pin'>> & DemoOptions;
  private sockets = new Set<FakeSocket>();
  private history: ServerMessage[] = [];
  private timers: PendingTimer[] = [];
  private intervals: Array<ReturnType<typeof setInterval>> = [];
  private seenKeys = new Map<string, CommandAccepted>();
  private pinAttempts = 0;

  constructor(options: DemoOptions = {}) {
    this.options = { commandDelayMs: 350, latencyMs: 60, pin: '1234', ...options };
    this.state = createDemoState(this.now(), options.scenario);
    this.layout = demoLayout();
    if (options.live !== false) this.startLive();
  }

  now(): Date {
    return this.options.now ? this.options.now() : new Date();
  }

  destroy() {
    for (const t of this.timers) clearTimeout(t.id);
    for (const i of this.intervals) clearInterval(i);
    this.timers = [];
    this.intervals = [];
    for (const s of this.sockets) s.serverClose();
  }

  // ---------- WebSocket ----------

  socketFactory = (_url: string): SocketLike => {
    const s = new FakeSocket(this);
    this.sockets.add(s);
    this.later(() => s.serverOpen(), 20);
    return s;
  };

  /** chiamato dal socket quando si apre */
  onSocketOpen(s: FakeSocket) {
    s.deliver({ type: 'snapshot', seq: this.seq, state: structuredClone(this.state) });
  }

  onSocketMessage(s: FakeSocket, raw: string) {
    let msg: { type?: string; seq?: number };
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }
    if (msg.type === 'resume' && typeof msg.seq === 'number') {
      const missing = this.history.filter((m) => m.seq > (msg.seq as number));
      const first = missing[0];
      if (first && first.seq === (msg.seq as number) + 1) for (const m of missing) s.deliver(m);
      else if (!missing.length && msg.seq === this.seq) return;
      else s.deliver({ type: 'snapshot', seq: this.seq, state: structuredClone(this.state) });
    }
  }

  onSocketClose(s: FakeSocket) {
    this.sockets.delete(s);
  }

  /** Simula la caduta della connessione (per provare la riconnessione). */
  dropConnections() {
    for (const s of Array.from(this.sockets)) s.serverClose();
  }

  private broadcast(m: ServerMessage) {
    this.history.push(m);
    if (this.history.length > 500) this.history.shift();
    for (const s of this.sockets) s.deliver(m);
  }

  patch(path: string, value: unknown, remove = false) {
    applyPatch(this.state as unknown as Record<string, unknown>, path, value, remove);
    this.seq++;
    this.broadcast(remove ? { type: 'patch', seq: this.seq, path, op: 'remove' } : { type: 'patch', seq: this.seq, path, value: structuredClone(value) });
  }

  event(event: Record<string, unknown> & { kind: string }) {
    this.seq++;
    this.broadcast({ type: 'event', seq: this.seq, event });
  }

  // ---------- simulazione ----------

  private later(fn: () => void, ms: number) {
    const t: PendingTimer = { id: setTimeout(() => {
      this.timers = this.timers.filter((x) => x !== t);
      fn();
    }, ms) };
    this.timers.push(t);
  }

  private startLive() {
    // Sensori del giardino ogni 5 secondi, con piccole variazioni.
    this.intervals.push(
      setInterval(() => {
        const g = this.state.devices.giardino;
        if (!g) return;
        const t = demoTemperature(this.now());
        if (t !== g.state.temperature) this.patch('devices/giardino/state/temperature', t);
        this.patch('devices/giardino/updated_at', this.now().toISOString());
      }, 5000),
    );
    // Avanzamento del brano.
    this.intervals.push(
      setInterval(() => {
        const m = this.state.media;
        if (!m || !m.playing || !m.track) return;
        const elapsed = m.position_ms + (this.now().getTime() - Date.parse(m.position_at));
        if (elapsed >= m.track.duration_ms) this.nextTrack(1);
      }, 1000),
    );
    if (this.options.scenario?.alarm) {
      this.later(() => {
        this.patch('alarms/a1/ringing', true);
        this.patch('alarms/a1/ringing_since', this.now().toISOString());
      }, 1500);
    }
    if (this.options.scenario?.noLink) {
      // dopo un minuto il cavo "torna"
      this.later(() => this.patch('system/network', { status: 'ok', via: 'ethernet', ssid: null, signal: null }), 60000);
    }
  }

  private nextTrack(dir: 1 | -1) {
    const m = this.state.media;
    if (!m) return;
    const i = Math.max(0, demoTracks.findIndex((t) => t.title === m.track?.title));
    const n = demoTracks[(i + dir + demoTracks.length) % demoTracks.length];
    this.patch('media/track', { ...n, art_url: null });
    this.patch('media/position_ms', 0);
    this.patch('media/position_at', this.now().toISOString());
  }

  private mediaPosition(): number {
    const m = this.state.media!;
    if (!m.playing) return m.position_ms;
    return m.position_ms + (this.now().getTime() - Date.parse(m.position_at));
  }

  private accept(key: string | null, apply: () => CommandStatus | void, deviceId?: string): CommandAccepted {
    if (key && this.seenKeys.has(key)) return this.seenKeys.get(key)!;
    const accepted: CommandAccepted = { command_id: `cmd-${++commandCounter}`, status: 'sent' };
    if (key) this.seenKeys.set(key, accepted);
    this.later(() => {
      let status: CommandStatus = 'confirmed';
      try {
        status = apply() ?? 'confirmed';
      } catch {
        status = 'failed';
      }
      this.event({ kind: 'command_result', command_id: accepted.command_id, status, device_id: deviceId });
    }, this.options.commandDelayMs);
    return accepted;
  }

  private deviceCommand(id: string, body: { capability?: string; value?: unknown }): CommandStatus | void {
    const d = this.state.devices[id];
    if (!d) return 'failed';
    const v = body.value;
    const base = `devices/${id}/state`;
    switch (body.capability) {
      case 'switch':
        this.patch(`${base}/on`, !!v);
        break;
      case 'brightness':
        this.patch(`${base}/brightness`, Math.max(0, Math.min(100, Number(v))));
        if (!d.state.on) this.patch(`${base}/on`, true);
        break;
      case 'color':
        this.patch(`${base}/color`, v);
        if (!d.state.on) this.patch(`${base}/on`, true);
        break;
      case 'effect':
        this.patch(`${base}/effect`, v);
        if (!d.state.on) this.patch(`${base}/on`, true);
        break;
      case 'sound_reactive':
        this.patch(`${base}/sound_reactive`, !!v);
        break;
      case 'camera': {
        const o = (v ?? {}) as { record_motion?: boolean };
        if (o.record_motion !== undefined) this.patch(`${base}/record_motion`, !!o.record_motion);
        break;
      }
      case 'media_player':
        return this.mediaCommand(v as { action: string; [k: string]: unknown });
      default:
        return 'failed';
    }
    this.patch(`devices/${id}/updated_at`, this.now().toISOString());
  }

  private mediaCommand(a: { action: string; [k: string]: unknown }): CommandStatus | void {
    const m = this.state.media;
    if (!m) return 'failed';
    const now = this.now().toISOString();
    switch (a.action) {
      case 'play':
      case 'pause': {
        const pos = this.mediaPosition();
        this.patch('media/position_ms', pos);
        this.patch('media/position_at', now);
        this.patch('media/playing', a.action === 'play');
        break;
      }
      case 'next':
        this.nextTrack(1);
        break;
      case 'previous':
        if (this.mediaPosition() > 3000) {
          this.patch('media/position_ms', 0);
          this.patch('media/position_at', now);
        } else this.nextTrack(-1);
        break;
      case 'seek':
        this.patch('media/position_ms', Number(a.position_ms) || 0);
        this.patch('media/position_at', now);
        break;
      case 'volume':
        this.patch('media/volume', Math.max(0, Math.min(100, Number(a.volume))));
        break;
      case 'shuffle':
        this.patch('media/shuffle', !!a.shuffle);
        break;
      case 'repeat':
        this.patch('media/repeat', a.repeat);
        break;
      case 'like':
        this.patch('media/liked', !!a.liked);
        break;
      case 'transfer': {
        const out = demoOutputs().find((o) => o.id === a.output_id);
        if (!out) return 'failed';
        this.patch('media/output_name', out.name);
        break;
      }
      default:
        return 'failed';
    }
  }

  // ---------- REST ----------

  fetch = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(raw, 'http://demo.local');
    const method = (init.method ?? 'GET').toUpperCase();
    const headers = new Headers(init.headers);
    const key = headers.get('Idempotency-Key');
    let body: Record<string, unknown> = {};
    if (typeof init.body === 'string' && init.body) body = JSON.parse(init.body);
    if (this.options.latencyMs) await new Promise((r) => setTimeout(r, this.options.latencyMs));
    if (init.signal?.aborted) throw new DOMException('aborted', 'AbortError');
    const path = url.pathname.replace(/^\/api\/v1/, '');
    try {
      return this.route(method, path, url.searchParams, body, key);
    } catch (e) {
      return fail(500, 'server_error', (e as Error).message);
    }
  };

  private route(method: string, path: string, q: URLSearchParams, body: Record<string, unknown>, key: string | null): Response {
    const seg = path.split('/').filter(Boolean).map(decodeURIComponent);
    const is = (m: string, ...parts: Array<string | null>) =>
      method === m && seg.length === parts.length && parts.every((p, i) => p === null || p === seg[i]);
    const now = this.now();

    if (is('GET', 'state')) return json(200, this.state);

    if (is('POST', 'auth', 'pin')) {
      if (this.pinAttempts >= 5) return fail(429, 'too_many_attempts', 'Troppi tentativi, riprova tra un minuto');
      if (body.pin === this.options.pin) {
        this.pinAttempts = 0;
        return json(200, { ok: true, expires_at: new Date(now.getTime() + 5 * 60000).toISOString() });
      }
      this.pinAttempts++;
      return fail(401, 'wrong_pin', 'PIN errato');
    }

    if (is('POST', 'devices', null, 'commands')) {
      const id = seg[1];
      if (!this.state.devices[id]) return fail(404, 'device_not_found', 'Dispositivo non trovato');
      if (!this.state.devices[id].online) return fail(409, 'device_offline', 'Dispositivo non raggiungibile');
      return json(202, this.accept(key, () => this.deviceCommand(id, body), id));
    }

    if (is('GET', 'history')) {
      const from = new Date(q.get('from') ?? now.getTime() - 86400000);
      const to = new Date(q.get('to') ?? now);
      return json(200, {
        device_id: q.get('device_id'),
        capability: q.get('capability'),
        points: demoHistory(q.get('capability') ?? 'temperature', from, to, q.get('bucket') ?? '15m'),
      });
    }

    if (is('GET', 'camera', null, 'clips')) {
      const clips = demoClips(now).map((c) => ({
        ...c,
        thumbnail_url: this.options.media?.clipThumbnail ?? c.thumbnail_url,
      }));
      return json(200, { items: clips.slice(0, Number(q.get('limit') ?? 20)), next_cursor: null });
    }

    if (is('GET', 'routines')) return json(200, { items: Object.values(this.state.routines), next_cursor: null });
    if (is('GET', 'routines', 'goals')) return json(200, { items: demoGoals(), next_cursor: null });
    if (is('POST', 'routines', 'test')) {
      const d = body as unknown as RoutineDraft;
      return json(200, {
        triggers: d.triggers.map((_, index) => ({ index, met: index === 0 })),
        conditions: d.conditions.map((_, index) => ({ index, met: true })),
        actions: d.actions.map((_, index) => ({ index, status: 'confirmed' })),
      });
    }
    if (is('POST', 'routines')) {
      const d = body as unknown as RoutineDraft;
      if (!d.name || !d.triggers?.length || !d.actions?.length)
        return fail(422, 'routine_incomplete', 'Servono un nome, almeno un SE e almeno un ALLORA');
      const id = `r${Object.keys(this.state.routines).length + 1}-${Date.now().toString(36)}`;
      const r: Routine = { ...d, id, updated_at: now.toISOString() };
      this.patch(`routines/${id}`, r);
      return json(201, r);
    }
    if (is('PATCH', 'routines', null)) {
      const r = this.state.routines[seg[1]];
      if (!r) return fail(404, 'routine_not_found', 'Routine non trovata');
      for (const [k, v] of Object.entries(body)) this.patch(`routines/${seg[1]}/${k}`, v);
      return json(200, this.state.routines[seg[1]]);
    }
    if (is('DELETE', 'routines', null)) {
      if (!this.state.routines[seg[1]]) return fail(404, 'routine_not_found', 'Routine non trovata');
      this.patch(`routines/${seg[1]}`, undefined, true);
      return new Response(null, { status: 204 });
    }

    if (is('GET', 'nodes', 'pending')) return json(200, { items: demoPendingNodes(now), next_cursor: null });
    if (is('POST', 'nodes', 'pending', null, 'confirm')) {
      const p = demoPendingNodes(now).find((n) => n.id === seg[2]);
      if (!p) return fail(404, 'node_not_found', 'Nodo non trovato');
      if (body.code !== p.code) return fail(422, 'wrong_code', 'Il codice non corrisponde a quello sul nodo');
      const id = `n${Object.keys(this.state.nodes).length + 1}`;
      const config = (body.config ?? {}) as { name?: string; uplink?: { type: 'mqtt' | 'lora' } };
      const node = {
        id,
        name: config.name ?? 'Nuovo nodo',
        online: true,
        uplink: config.uplink?.type ?? 'mqtt',
        version: '0.1.0',
        rev: 1,
        desired_rev: 1,
        modules: {},
        last_seen: now.toISOString(),
      };
      this.patch(`nodes/${id}`, node);
      return json(201, node);
    }
    if (is('POST', 'nodes', null, 'commands')) {
      if (!this.state.nodes[seg[1]]) return fail(404, 'node_not_found', 'Nodo non trovato');
      return json(202, this.accept(key, () => undefined));
    }

    if (is('GET', 'layouts', null)) return json(200, this.layout);
    if (is('PUT', 'layouts', null)) {
      const cards = (body.cards ?? []) as LayoutCard[];
      this.layout = { id: seg[1], cards, updated_at: now.toISOString() };
      return json(200, this.layout);
    }

    if (is('GET', 'system', 'wifi', 'networks')) return json(200, { items: demoWifi(), next_cursor: null });
    if (is('POST', 'system', 'wifi', 'connect')) {
      const ssid = String(body.ssid ?? '');
      const net = demoWifi().find((n) => n.ssid === ssid);
      const pass = body.password as string | null;
      return json(
        202,
        this.accept(key, () => {
          if (!body.hidden && !net) return 'failed';
          if (net?.secure && (!pass || pass.length < 8)) return 'failed';
          this.patch('system/network', { status: 'ok', via: 'wifi', ssid, signal: net?.signal ?? 50 });
        }),
      );
    }
    if (is('POST', 'system', 'display')) {
      for (const [k, v] of Object.entries(body)) this.patch(`system/display/${k}`, v);
      return json(200, this.state.system.display);
    }
    if (is('POST', 'system', 'setup', 'admin')) {
      if (!body.username || String(body.password ?? '').length < 8)
        return fail(422, 'weak_password', 'La password deve avere almeno 8 caratteri');
      this.markSetup('account');
      return new Response(null, { status: 204 });
    }
    if (is('GET', 'system', 'setup', 'places')) {
      const term = (q.get('q') ?? '').toLowerCase();
      return json(200, { items: demoPlaces().filter((p) => p.name.toLowerCase().includes(term)), next_cursor: null });
    }
    if (is('POST', 'system', 'setup', 'location')) {
      this.markSetup('posizione');
      return new Response(null, { status: 204 });
    }
    if (is('POST', 'system', 'setup', 'tunnel')) {
      if (String(body.token ?? '').length < 20) return fail(422, 'invalid_token', 'Il token del tunnel non è valido');
      this.markSetup('tunnel');
      return new Response(null, { status: 204 });
    }
    if (is('POST', 'system', 'setup', 'complete')) {
      this.patch('system/setup/completed', true);
      return new Response(null, { status: 204 });
    }

    if (is('GET', 'media', 'queue')) return json(200, { items: demoQueue(), next_cursor: null });
    if (is('GET', 'media', 'outputs')) return json(200, { items: demoOutputs(), next_cursor: null });

    if (is('POST', 'alarms', null, 'snooze') || is('POST', 'alarms', null, 'dismiss')) {
      const id = seg[1];
      if (!this.state.alarms[id]) return fail(404, 'alarm_not_found', 'Sveglia non trovata');
      const snooze = seg[2] === 'snooze';
      this.patch(`alarms/${id}/ringing`, false);
      this.patch(`alarms/${id}/ringing_since`, null);
      if (snooze) {
        const minutes = Number(body.minutes ?? 9);
        this.patch(`alarms/${id}/snoozed_until`, new Date(now.getTime() + minutes * 60000).toISOString());
      }
      return new Response(null, { status: 204 });
    }

    return fail(404, 'not_found', 'Percorso non trovato');
  }

  private markSetup(step: string) {
    const done = this.state.system.setup.done;
    if (!done.includes(step)) this.patch('system/setup/done', [...done, step]);
  }
}

/** WebSocket finto collegato al backend demo. */
export class FakeSocket implements SocketLike {
  readyState = 0;
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code?: number }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;

  constructor(private backend: DemoBackend) {}

  serverOpen() {
    if (this.readyState !== 0) return;
    this.readyState = 1;
    this.onopen?.({});
    this.backend.onSocketOpen(this);
  }

  deliver(m: ServerMessage) {
    if (this.readyState !== 1) return;
    const data = JSON.stringify(m);
    queueMicrotask(() => this.onmessage?.({ data }));
  }

  serverClose() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.backend.onSocketClose(this);
    this.onclose?.({ code: 1006 });
  }

  send(data: string) {
    if (this.readyState !== 1) return;
    this.backend.onSocketMessage(this, data);
  }

  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.backend.onSocketClose(this);
    this.onclose?.({ code: 1000 });
  }
}

/** Client, WebSocket e tracciamento dei comandi collegati al backend finto. */
export function connectDemo(options: DemoOptions & Omit<ConnectOptions, 'fetch' | 'socket'> = {}) {
  const backend = new DemoBackend(options);
  const media = options.media;
  const luma = connect({
    ...options,
    fetch: backend.fetch as typeof fetch,
    socket: backend.socketFactory,
    wsUrl: 'demo://ws',
    mediaUrl: (path) => {
      if (media?.cameraFrame && /\/camera\/[^/]+\/(frame|stream)/.test(path)) return media.cameraFrame;
      return path;
    },
  });
  return { ...luma, backend };
}
