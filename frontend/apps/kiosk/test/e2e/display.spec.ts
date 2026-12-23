import { expect, test } from '@playwright/test';

test('il display accetta otto cifre, blocca la sessione e aggiorna la Home dalla console', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  let versione = 0;
  let aggiorna: () => void;
  let sblocchi = 0,
    blocchi = 0;
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: {
          devices: {
            led: {
              id: 'led',
              kind: 'light',
              source: { type: 'wled' },
              name: 'Striscia LED',
              online: true,
              capabilities: ['switch', 'brightness', 'effect', 'color'],
              state: { on: true, effect: 'onda', brightness: 30 },
            },
          },
          system: {
            setup: { completed: true },
            network: { state: 'online', primary: 'ethernet' },
            display: { idle_s: 0, theme: 'light' },
            display_pin_set: true,
          },
          nodes: {},
          rooms: {},
          connectors: {},
          routines: { r1: { id: 'r1', name: 'Giardino', enabled: true, updated_at: new Date().toISOString() } },
          alarms: { items: { a: { id: 'a', time: '07:15', enabled: true, label: 'Mattina' } }, ringing: null },
          media: null,
        },
      }),
    );
    aggiorna = () => {
      versione++;
      ws.send(
        JSON.stringify({
          type: 'event',
          seq: 4,
          event: { kind: 'layout_changed', layout_id: 'kiosk', version: versione },
        }),
      );
    };
  });
  await page.route('**/api/v1/layouts/kiosk', (r) =>
    r.fulfill({
      json: {
        id: 'kiosk',
        version: versione,
        data: { cards: versione ? [{ id: 'uno', kind: 'alarm', ref: null, size: 'small' }] : [] },
      },
    }),
  );
  await page.route('**/api/v1/auth/kiosk/unlock', (r) => {
    sblocchi++;
    expect(r.request().postDataJSON().pin).toHaveLength(8);
    return r.fulfill({ json: { unlocked: true, expires_in: 120 } });
  });
  await page.route('**/api/v1/auth/kiosk/lock', (r) => {
    blocchi++;
    return r.fulfill({ json: { unlocked: false, expires_in: 0 } });
  });
  const premi = (name: string) => page.getByRole('button', { name, exact: true }).click();
  let richieste = 0;
  await page.route('**/api/v1/routines/goals', (r) => {
    richieste++;
    return r.fulfill({ json: [] });
  });
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Aggiungi scheda' })).toBeVisible();
  aggiorna!();
  await expect(page.getByTestId('scheda')).toBeVisible();
  await expect(page.getByText('Alle 07:15')).toBeVisible();
  await premi('Routine');
  await expect(page.getByRole('switch', { name: 'Attiva Giardino' })).toBeEnabled();
  await page.getByRole('radio', { name: 'Da un obiettivo' }).click();
  await expect(page.getByText('Non ci sono obiettivi disponibili.')).toBeVisible();
  await premi('Impostazioni');
  expect(richieste).toBe(1);
  await expect(page.getByText('Inserisci il PIN del display')).toBeVisible();
  await page.keyboard.type(Array.from({ length: 8 }, (_, i) => i).join(''));
  await premi('OK');
  await premi('Blocca');
  await expect(page.getByText('Inserisci il PIN del display')).toBeVisible();
  await expect.poll(() => blocchi).toBe(1);
  expect(sblocchi).toBe(1);
  expect(errori).toEqual([]);
});

test('Clima distingue un valore assente da zero e ignora lo storico arrivato in ritardo', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  await page.routeWebSocket('**/api/v1/ws', (ws) =>
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 7,
        state: {
          devices: {
            esterno: {
              id: 'esterno',
              kind: 'sensor',
              name: 'Giardino',
              source: { type: 'node', node_id: 'n2' },
              online: true,
              updated_at: new Date().toISOString(),
              capabilities: ['temperature', 'humidity', 'illuminance'],
              state: { temperature: 8.4, illuminance: 0 },
            },
          },
          nodes: { n2: { id: 'n2', name: 'Nodo 2', uplink: 'lora', online: true, rssi: -87 } },
          system: {
            setup: { completed: true },
            network: { state: 'online', primary: 'ethernet' },
            display: { idle_s: 0, theme: 'light' },
          },
          rooms: {},
          connectors: {},
          routines: {},
          alarms: { items: {}, ringing: null },
          media: null,
        },
      }),
    ),
  );
  await page.route('**/api/v1/layouts/kiosk', (r) => r.fulfill({ json: { id: 'kiosk', data: { cards: [] } } }));
  const breve = Promise.withResolvers<void>();
  const iniziata = Promise.withResolvers<void>();
  await page.route('**/api/v1/history?*', async (r) => {
    const params = new URL(r.request().url()).searchParams;
    expect(params.get('device_id')).toBe('esterno');
    const giorno = params.get('resolution') === '15m';
    if (giorno) {
      iniziata.resolve();
      await breve.promise;
    }
    await r.fulfill({ json: { points: [{ ts: new Date(Date.now() - 60000).toISOString(), value: giorno ? 8 : 17 }] } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Clima' }).click();
  await iniziata.promise;
  await expect(page.getByText('Nodo 2, segnale LoRa buono')).toBeVisible();
  await expect(page.getByText('0 lux', { exact: true })).toBeVisible();
  await expect(page.getByText('–', { exact: true })).toBeVisible();
  await page.getByRole('radio', { name: '7 giorni' }).click();
  await expect(page.getByText('Max 17,0°')).toBeVisible();
  const fine = page.waitForResponse((r) => r.url().includes('resolution=15m'));
  breve.resolve();
  await (await fine).finished();
  await page.evaluate(
    () => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  );
  await expect(page.getByText('Max 17,0°')).toBeVisible();
  expect(errori).toEqual([]);
});

test('notifiche, agente con la tastiera e routine da un obiettivo', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  let notifica: () => void;
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    const stato = {
      devices: {},
      nodes: {},
      rooms: {},
      connectors: {},
      routines: {},
      media: null,
      alarms: { items: {}, ringing: null },
      system: {
        setup: { completed: true },
        network: { state: 'online', primary: 'ethernet' },
        display: { idle_s: 0, theme: 'light' },
        agent: { enabled: true },
      },
    };
    ws.send(JSON.stringify({ type: 'snapshot', seq: 1, state: stato }));
    notifica = () =>
      ws.send(
        JSON.stringify({
          type: 'event',
          seq: 2,
          event: { kind: 'notification', id: 1, title: 'Promemoria', text: 'Chiama il medico', level: 'info' },
        }),
      );
  });
  const frasi: string[] = [];
  await page.route('**/api/v1/**', (r) => {
    const path = new URL(r.request().url()).pathname.slice('/api/v1'.length);
    if (path.endsWith('/messages')) {
      frasi.push(r.request().postDataJSON().text);
      return r.fulfill({ contentType: 'text/event-stream', body: 'data: {"type":"text","text":"Sono qui."}\n\ndata: {"type":"done"}\n\n' });
    }
    const risposte: Record<string, unknown> = {
      '/layouts/kiosk': { id: 'kiosk', version: 0, data: { cards: [] } },
      '/agent/conversations': { id: 'c1' },
      '/notifications': {
        items: [{ id: 1, ts: new Date().toISOString(), title: 'Promemoria', text: 'Chiama il medico', level: 'info', source: 'promemoria', read: true }],
      },
      '/routines/goals': [{ id: 'silent_device', name: 'Dispositivo fermo', description: 'Avvisami', requires: [], missing: [] }],
      '/routines/goals/silent_device/draft': {
        name: 'Dispositivo fermo',
        missing: [],
        definition: {
          triggers: [{ type: 'device_unreachable', params: { device_id: null } }],
          conditions: [],
          actions: [{ type: 'notify', params: { text: 'Un dispositivo ha smesso di rispondere' } }],
        },
      },
    };
    return r.fulfill({ json: risposte[path] ?? {} });
  });
  const lette = page.waitForResponse('**/api/v1/notifications*');
  await page.goto('/');
  await (await lette).finished(); // l'elenco iniziale non deve coprire quella che arriva dopo
  const premi = (name: string) => page.getByRole('button', { name, exact: true }).click();
  await expect(page.getByRole('button', { name: 'Notifiche', exact: true })).toBeVisible();
  notifica!();
  await expect(page.getByText('Promemoria: Chiama il medico')).toBeVisible();
  await premi('Notifiche, 1 da leggere');
  await expect(page.getByRole('heading', { name: 'Notifiche' })).toBeVisible();
  await expect(page.getByRole('listitem').getByText('Promemoria: Chiama il medico')).toBeVisible();

  await premi('Luma Agent');
  const pannello = page.getByRole('dialog', { name: 'Luma', exact: true });
  for (const tasto of ['c', 'i', 'a', 'o']) await pannello.getByRole('button', { name: tasto, exact: true }).click();
  await pannello.getByRole('button', { name: 'Invia' }).click();
  await expect(pannello.getByText('Sono qui.')).toBeVisible();
  expect(frasi).toEqual(['ciao']);
  await page.screenshot({ path: 'test-results/agente.png' });
  expect(await page.locator('.kiosk').evaluate((e) => e.scrollTop)).toBe(0);
  await page.mouse.click(500, 10);

  await premi('Routine');
  await page.getByRole('radio', { name: 'Da un obiettivo' }).click();
  await page.getByRole('button', { name: /Dispositivo fermo/ }).click();
  await expect(page.getByText('smette di rispondere')).toBeVisible();
  await expect(page.getByText('Un dispositivo ha smesso di rispondere')).toBeVisible();
  await page.screenshot({ path: 'test-results/obiettivo.png' });
  expect(errori).toEqual([]);
});

test('“Hey Luma” apre il pannello, manda la frase e si richiude se nessuno parla', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  let seq = 1;
  let senti: (evento: object) => void;
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    const stato = {
      system: {
        setup: { completed: true },
        network: { state: 'online', primary: 'ethernet' },
        display: { idle_s: 0, theme: 'light' },
        agent: { enabled: true },
        voice: { status: 'ok', detail: null },
      },
      devices: {},
      nodes: {},
      rooms: {},
      connectors: {},
      routines: {},
      alarms: { items: {}, ringing: null },
      media: null,
    };
    ws.send(JSON.stringify({ type: 'snapshot', seq, state: stato }));
    senti = (evento) => ws.send(JSON.stringify({ type: 'event', seq: ++seq, event: { kind: 'voice', ...evento } }));
  });
  const frasi: string[] = [];
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/messages')) {
      frasi.push(route.request().postDataJSON().text);
      const eventi = [{ type: 'text', text: 'Domani è sereno.' }, { type: 'done' }];
      return route.fulfill({
        contentType: 'text/event-stream',
        body: eventi.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(''),
      });
    }
    return route.fulfill({ json: path.endsWith('/agent/conversations') ? { id: 'c1' } : { items: [], data: { cards: [] }, version: 1 } });
  });
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Luma Agent' })).toBeVisible();
  const ascolto = page.getByText('Ti ascolto…');

  senti!({ phase: 'listening' });
  await expect(ascolto).toBeVisible();
  senti!({ phase: 'idle' });
  await expect(ascolto).toBeHidden();

  senti!({ phase: 'listening' });
  senti!({ phase: 'phrase', text: 'Che tempo fa domani?' });
  await expect(page.getByText('Domani è sereno.')).toBeVisible();
  await expect(page.getByText('Scrivi, oppure di’ “Hey Luma”')).toBeVisible();
  // riaprire il pannello non rimanda la frase, e il silenzio non chiude una conversazione
  await page.getByRole('button', { name: 'Chiudi' }).click();
  await page.getByRole('button', { name: 'Luma Agent' }).click();
  senti!({ phase: 'listening' });
  await expect(ascolto).toBeVisible();
  senti!({ phase: 'idle' });
  await expect(page.getByText('Domani è sereno.')).toBeVisible();
  expect(frasi).toEqual(['Che tempo fa domani?']);
  expect(errori).toEqual([]);
});
