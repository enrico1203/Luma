import { describe, expect, it } from 'vitest';
import { LiveConnection, nextDelay, applyPatch, getPath, trackCommands, type SocketLike, type LiveMessage } from '../src';
import type { State } from '../src';

class MockSocket implements SocketLike {
  readyState = 0;
  sent: string[] = [];
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code?: number }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  open() {
    this.readyState = 1;
    this.onopen?.({});
  }
  msg(m: unknown) {
    this.onmessage?.({ data: JSON.stringify(m) });
  }
  drop() {
    this.readyState = 3;
    this.onclose?.({ code: 1006 });
  }
  send(d: string) {
    this.sent.push(d);
  }
  close() {
    this.readyState = 3;
  }
}

function manualTimers() {
  let id = 0;
  const pending = new Map<number, { cb: () => void; ms: number }>();
  return {
    timers: {
      set: (cb: () => void, ms: number) => {
        pending.set(++id, { cb, ms });
        return id;
      },
      clear: (h: unknown) => pending.delete(h as number),
    },
    pending,
    runAll() {
      const list = Array.from(pending.entries());
      pending.clear();
      for (const [, t] of list) t.cb();
    },
  };
}

const state = () => ({ devices: { led: { state: { on: false } } }, rooms: {}, nodes: {}, connectors: {}, routines: {}, system: {}, media: null, alarms: {} }) as unknown as State;

function setup() {
  const sockets: MockSocket[] = [];
  const t = manualTimers();
  const live = new LiveConnection({ url: 'ws://x', socket: () => {
    const s = new MockSocket();
    sockets.push(s);
    return s;
  }, timers: t.timers, random: () => 0.5 });
  const got: LiveMessage[] = [];
  live.subscribe((m) => got.push(m));
  live.connect();
  return { live, sockets, t, got };
}

describe('patch', () => {
  it('applica e rimuove con percorsi JSON Pointer', () => {
    const o: Record<string, unknown> = { a: { 'x/y': 1 } };
    applyPatch(o, 'a/x~1y', 2);
    expect(getPath(o, 'a/x~1y')).toBe(2);
    applyPatch(o, 'b/c/d', true);
    expect(getPath(o, 'b/c/d')).toBe(true);
    applyPatch(o, 'a/x~1y', undefined, true);
    expect(o.a).toEqual({});
  });
});

describe('LiveConnection', () => {
  it('fotografia, poi modifiche in ordine', () => {
    const { live, sockets, got } = setup();
    sockets[0].open();
    sockets[0].msg({ type: 'snapshot', seq: 10, state: state() });
    sockets[0].msg({ type: 'patch', seq: 11, path: 'devices/led/state/on', value: true });
    expect(live.seq).toBe(11);
    expect(live.state?.devices.led.state.on).toBe(true);
    expect(got.filter((m) => m.type === 'patch').length).toBe(1);
  });

  it('un buco nella numerazione chiede resume e scarta finché non torna in ordine', () => {
    const { live, sockets } = setup();
    const s = sockets[0];
    s.open();
    s.msg({ type: 'snapshot', seq: 10, state: state() });
    s.msg({ type: 'patch', seq: 12, path: 'devices/led/state/on', value: true });
    expect(live.seq).toBe(10);
    expect(JSON.parse(s.sent[0])).toEqual({ type: 'resume', seq: 10 });
    s.msg({ type: 'patch', seq: 13, path: 'devices/led/state/on', value: true });
    expect(s.sent.length).toBe(1); // non ripete la richiesta
    s.msg({ type: 'patch', seq: 11, path: 'devices/led/state/on', value: false });
    s.msg({ type: 'patch', seq: 12, path: 'devices/led/state/on', value: true });
    expect(live.seq).toBe(12);
    expect(live.state?.devices.led.state.on).toBe(true);
  });

  it('i duplicati dopo un resume si ignorano', () => {
    const { live, sockets } = setup();
    const s = sockets[0];
    s.open();
    s.msg({ type: 'snapshot', seq: 1, state: state() });
    s.msg({ type: 'patch', seq: 2, path: 'devices/led/state/on', value: true });
    s.msg({ type: 'patch', seq: 2, path: 'devices/led/state/on', value: false });
    expect(live.state?.devices.led.state.on).toBe(true);
  });

  it('si riconnette con attese crescenti e chiede resume dal numero raggiunto', () => {
    const { live, sockets, t } = setup();
    sockets[0].open();
    sockets[0].msg({ type: 'snapshot', seq: 5, state: state() });
    t.pending.clear(); // timer di stabilità
    sockets[0].drop();
    expect(live.status).toBe('reconnecting');
    const delays: number[] = [];
    for (let i = 0; i < 6; i++) {
      const [entry] = Array.from(t.pending.values());
      delays.push(entry.ms);
      t.runAll();
      sockets[sockets.length - 1].drop();
    }
    expect(delays).toEqual([500, 1000, 2000, 4000, 8000, 15000]);
    t.runAll();
    const last = sockets[sockets.length - 1];
    last.open();
    expect(JSON.parse(last.sent[0])).toEqual({ type: 'resume', seq: 5 });
    expect(live.status).toBe('open');
  });

  it('nextDelay applica il jitter entro i limiti', () => {
    const b = { initialMs: 1000, maxMs: 10000, factor: 2, jitter: 0.2 };
    expect(nextDelay(0, b, () => 0)).toBe(800);
    expect(nextDelay(0, b, () => 1)).toBe(1200);
    expect(nextDelay(10, b, () => 0.5)).toBe(10000);
  });

  it('close non riconnette', () => {
    const { live, sockets, t } = setup();
    sockets[0].open();
    live.close();
    expect(live.status).toBe('closed');
    expect(t.pending.size).toBe(0);
  });
});

describe('trackCommands', () => {
  it('risolve con l’esito del WebSocket, anche se arriva prima della risposta REST', async () => {
    const { live, sockets } = setup();
    const tr = trackCommands(live);
    sockets[0].open();
    sockets[0].msg({ type: 'snapshot', seq: 1, state: state() });
    const p = tr.wait({ command_id: 'a', status: 'sent' });
    sockets[0].msg({ type: 'event', seq: 2, event: { kind: 'command_result', command_id: 'a', status: 'confirmed' } });
    expect(await p).toBe('confirmed');
    sockets[0].msg({ type: 'event', seq: 3, event: { kind: 'command_result', command_id: 'b', status: 'failed' } });
    expect(await tr.wait({ command_id: 'b', status: 'sent' })).toBe('failed');
    expect(await tr.wait({ command_id: 'c', status: 'confirmed' })).toBe('confirmed');
  });

  it('scade se l’esito non arriva', async () => {
    const { live } = setup();
    const tr = trackCommands(live);
    expect(await tr.wait({ command_id: 'z', status: 'sent' }, 10)).toBe('expired');
  });
});
