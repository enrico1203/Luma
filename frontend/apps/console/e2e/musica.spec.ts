import { expect, test } from '@playwright/test';

test('il ritorno da Spotify completa l’accesso, poi si cerca e si ascolta un brano', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  await page.routeWebSocket('**/api/v1/ws', (ws) =>
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: { devices: {}, system: {}, media: null, connectors: { spotify: { id: 'spotify', status: 'ok', data: { login_url: null } } } },
      }),
    ),
  );
  const inviati: unknown[] = [];
  await page.route('**/api/v1/**', (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.slice('/api/v1'.length);
    if (req.method() === 'POST') {
      inviati.push([path, req.postDataJSON()]);
      return path === '/media/command' ? route.fulfill({ status: 204 }) : route.fulfill({ json: {} });
    }
    const risposte: Record<string, unknown> = {
      '/auth/me': { role: 'admin', setup_completed: true, user: { username: 'prova' } },
      '/connectors/catalog': [],
      '/media/outputs': [
        { id: 'd1', name: 'Soundbar', active: true },
        { id: 'd2', name: 'Telefono', active: false },
      ],
      '/media/search': [{ kind: 'track', uri: 'spotify:track:t1', title: 'Volta la carta', artist: 'Fabrizio De André', album: 'Rimini', art_url: null }],
    };
    return route.fulfill({ json: risposte[path] ?? { items: [] } });
  });
  await page.goto('/?code=c1&state=s1');
  await expect(page.getByRole('heading', { name: 'Connettori' })).toBeVisible();
  await expect.poll(() => inviati.length).toBe(1);
  await expect(page).toHaveURL(/^[^?]*$/);
  await page.getByRole('link', { name: 'Musica' }).click();
  await page.getByRole('textbox', { name: 'Cerca' }).fill('volta la carta');
  await page.getByRole('button', { name: 'Cerca' }).click();
  await page.getByRole('button', { name: 'Riproduci Volta la carta' }).click();
  await expect(page.getByRole('button', { name: 'Telefono' })).toBeVisible();
  await page.screenshot({ path: 'test-results/dove-ascoltare.png' });
  expect(inviati.length).toBe(1); // finché non si sceglie non parte niente
  await page.getByRole('button', { name: 'Telefono' }).click();
  await expect.poll(() => inviati.length).toBe(2);
  expect(inviati).toEqual([
    ['/connectors/spotify/actions/connect', { params: { url: expect.stringMatching(/\/\?code=c1&state=s1$/) } }],
    ['/media/command', { action: 'play', uri: 'spotify:track:t1', output_id: 'd2', volume: 30 }],
  ]);
  expect(errori).toEqual([]);
});
