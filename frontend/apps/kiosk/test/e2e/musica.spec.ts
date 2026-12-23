import { expect, test } from '@playwright/test';

test('la schermata Musica comanda il lettore, mostra la coda e cambia dispositivo', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  const media = {
    playing: true,
    track: { title: 'Volta la carta', artist: 'Fabrizio De André', album: 'Rimini', art_url: null, duration_ms: 230_000 },
    position_ms: 60_000,
    position_at: new Date().toISOString(),
    shuffle: false,
    repeat: 'off',
    volume: 40,
    liked: false,
    source: { kind: 'playlist', name: 'Sera', service: 'Spotify' },
    queue_length: 1,
    output_name: 'Telefono',
  };
  await page.routeWebSocket('**/api/v1/ws', (ws) =>
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: {
          devices: {},
          nodes: {},
          rooms: {},
          routines: {},
          connectors: { spotify: { id: 'spotify', status: 'ok' } },
          alarms: { items: {}, ringing: null },
          system: {
            setup: { completed: true },
            network: { state: 'online', primary: 'ethernet' },
            display: { idle_s: 0, theme: 'light' },
          },
          media,
        },
      }),
    ),
  );
  const comandi: unknown[] = [];
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.slice('/api/v1'.length);
    if (path === '/media/command') {
      comandi.push(route.request().postDataJSON());
      if (comandi.length === 3) return route.fulfill({ status: 502, json: { error: { code: 'connector_action_failed', message: 'Nessun dispositivo Spotify acceso' } } });
      return route.fulfill({ status: 204 });
    }
    const risposte: Record<string, unknown> = {
      '/media/queue': [{ title: 'Coda di lupo', artist: 'Fabrizio De André', album: 'Rimini', art_url: null }],
      '/media/outputs': [
        { id: 'd1', name: 'Telefono', active: true },
        { id: 'd2', name: 'Salotto', active: false },
      ],
    };
    return route.fulfill({ json: risposte[path] ?? { items: [], data: { cards: [] }, version: 1 } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Musica', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Volta la carta' })).toBeVisible();
  await page.screenshot({ path: 'test-results/musica.png' });

  await page.getByRole('button', { name: 'Coda · 1' }).click();
  await expect(page.getByText('Coda di lupo')).toBeVisible();
  await page.getByRole('button', { name: 'Chiudi' }).click();
  await page.getByRole('button', { name: 'Dispositivi' }).click();
  await page.getByRole('button', { name: 'Salotto' }).click();

  const schermata = page.locator('.musica .player');
  await schermata.getByRole('button', { name: 'Pausa' }).click();
  await expect(schermata.getByRole('button', { name: 'Riproduci' })).toBeVisible();
  // un comando rifiutato riporta l'interfaccia allo stato vero
  await page.getByRole('button', { name: 'Aggiungi ai preferiti' }).click();
  await expect(page.getByText('Nessun dispositivo Spotify acceso')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Aggiungi ai preferiti' })).toBeVisible();
  expect(comandi).toEqual([{ action: 'transfer', output_id: 'd2' }, { action: 'pause' }, { action: 'like', liked: true }]);
  // play chiede dove ascoltare e parte a volume basso
  await schermata.getByRole('button', { name: 'Riproduci' }).click();
  const scelta = page.getByRole('dialog', { name: 'Dove vuoi ascoltare?' });
  await expect(scelta.getByRole('button', { name: 'Salotto' })).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'test-results/dove-ascoltare.png' });
  expect(comandi.length).toBe(3);
  await scelta.getByRole('button', { name: 'Salotto' }).click();
  await expect.poll(() => comandi[3]).toEqual({ action: 'play', output_id: 'd2', volume: 30 });
  expect(errori).toEqual([]);
});
