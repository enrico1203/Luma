import { afterEach, describe, expect, it } from 'vitest';
import { connectDemo } from '../src/demo';
import { ApiError } from '../src';

const opened: Array<ReturnType<typeof connectDemo>> = [];
function demo(o: Parameters<typeof connectDemo>[0] = {}) {
  const d = connectDemo({ live: false, latencyMs: 0, commandDelayMs: 5, ...o });
  opened.push(d);
  return d;
}
afterEach(() => {
  for (const d of opened.splice(0)) {
    d.live.close();
    d.backend.destroy();
  }
});

const until = async (cond: () => boolean, ms = 1000) => {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > ms) throw new Error('tempo scaduto');
    await new Promise((r) => setTimeout(r, 5));
  }
};

describe('backend demo', () => {
  it('manda la fotografia e applica i comandi con esito', async () => {
    const d = demo();
    d.live.connect();
    await until(() => d.live.state !== null);
    expect(d.live.state!.devices.led.state.on).toBe(true);
    const acc = await d.client.devices.command('led', 'switch', false);
    expect(acc.status).toBe('sent');
    expect(await d.commands.wait(acc)).toBe('confirmed');
    expect(d.live.state!.devices.led.state.on).toBe(false);
  });

  it('la stessa chiave di idempotenza non esegue due volte', async () => {
    const d = demo();
    const a = await d.client.devices.command('led', 'brightness', 40, 'chiave-1');
    const b = await d.client.devices.command('led', 'brightness', 90, 'chiave-1');
    expect(a.command_id).toBe(b.command_id);
  });

  it('errori con codice stabile', async () => {
    const d = demo();
    const e = await d.client.devices.command('nessuno', 'switch', true).catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe('device_not_found');
    const p = await d.client.auth.verifyPin('0000').catch((x) => x);
    expect(p.code).toBe('wrong_pin');
  });

  it('dopo una caduta riprende con resume senza perdere modifiche', async () => {
    const d = demo();
    d.live.connect();
    await until(() => d.live.state !== null);
    d.backend.dropConnections();
    d.backend.patch('devices/led/state/brightness', 33);
    await until(() => d.live.status === 'open' && d.live.state!.devices.led.state.brightness === 33, 3000);
    expect(d.live.seq).toBe(d.backend.seq);
  });

  it('routine: creazione, modifica e prova', async () => {
    const d = demo();
    const goals = await d.client.routines.goals();
    const draft = goals.items[1].draft;
    const r = await d.client.routines.create(draft);
    expect(d.backend.state.routines[r.id].name).toBe(draft.name);
    await d.client.routines.update(r.id, { enabled: false });
    expect(d.backend.state.routines[r.id].enabled).toBe(false);
    const t = await d.client.routines.test(draft);
    expect(t.actions.length).toBe(draft.actions.length);
    const bad = await d.client.routines.create({ ...draft, actions: [] }).catch((x) => x);
    expect(bad.code).toBe('routine_incomplete');
  });

  it('musica: pausa e brano successivo', async () => {
    const d = demo();
    d.live.connect();
    await until(() => d.live.state !== null);
    const first = d.backend.state.media!.track!.title;
    await d.commands.wait(await d.client.media.command('lettore', { action: 'pause' }));
    expect(d.backend.state.media!.playing).toBe(false);
    await d.commands.wait(await d.client.media.command('lettore', { action: 'next' }));
    expect(d.backend.state.media!.track!.title).not.toBe(first);
  });

  it('WiFi: password corta fallisce, giusta collega', async () => {
    const d = demo({ scenario: { noLink: true } });
    d.live.connect();
    await until(() => d.live.state !== null);
    expect(d.backend.state.system.network.status).toBe('no_link');
    const nets = await d.client.system.wifiNetworks();
    expect(nets.items.length).toBeGreaterThan(0);
    expect(await d.commands.wait(await d.client.system.wifiConnect('Casa', 'corta'))).toBe('failed');
    expect(await d.commands.wait(await d.client.system.wifiConnect('Casa', 'password-lunga'))).toBe('confirmed');
    expect(d.backend.state.system.network.status).toBe('ok');
  });

  it('layout: lettura e salvataggio', async () => {
    const d = demo();
    const l = await d.client.layouts.get('kiosk');
    const cards = [...l.cards].reverse();
    await d.client.layouts.put('kiosk', cards);
    expect((await d.client.layouts.get('kiosk')).cards[0].id).toBe(cards[0].id);
  });

  it('sveglia: posticipa', async () => {
    const d = demo();
    d.backend.patch('alarms/a1/ringing', true);
    await d.client.alarms.snooze('a1', 5);
    expect(d.backend.state.alarms.a1.ringing).toBe(false);
    expect(d.backend.state.alarms.a1.snoozed_until).toBeTruthy();
  });

  it('immagine della telecamera sostituita in demo', () => {
    const d = demo({ media: { cameraFrame: '/assets/ingresso.webp' } });
    expect(d.client.camera.frameUrl('ingresso')).toBe('/assets/ingresso.webp');
  });
});
