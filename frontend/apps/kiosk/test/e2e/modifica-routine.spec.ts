// Routine già fatte sul display: si modificano, si spengono e si eliminano; il PIN non serve.
import { expect, test, type Page } from '@playwright/test';

const definizione = {
  triggers: [{ type: 'time', params: { at: '07:00' } }],
  conditions: [],
  actions: [{ type: 'notify', params: { text: 'Sveglia' } }],
  goal: null,
  options: { cooldown_s: 60, hysteresis: null, match: 'any', mode: 'restart' },
};

async function apri(page: Page) {
  const richieste: { metodo: string; percorso: string; corpo: any }[] = [];
  const riassunto = { id: 'r1', name: 'Buongiorno', enabled: true, updated_at: new Date().toISOString() };
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: {
          devices: {},
          nodes: {},
          rooms: {},
          connectors: {},
          routines: { r1: riassunto, r2: { ...riassunto, id: 'r2', name: 'Notte', enabled: false } },
          alarms: { items: {}, ringing: null },
          media: null,
          system: {
            setup: { completed: true },
            network: { state: 'online', primary: 'ethernet' },
            display: { idle_s: 0, theme: 'light' },
            display_pin_set: true,
          },
        },
      }),
    );
  });
  await page.route('**/api/v1/**', (r) => {
    const percorso = new URL(r.request().url()).pathname.replace('/api/v1', '');
    const metodo = r.request().method();
    if (percorso === '/auth/me') return r.fulfill({ json: { kind: 'kiosk', role: 'display', username: 'display' } });
    if (percorso === '/layouts/kiosk') return r.fulfill({ json: { id: 'kiosk', data: { cards: [] } } });
    if (percorso.startsWith('/routines')) {
      if (metodo !== 'GET') richieste.push({ metodo, percorso, corpo: r.request().postDataJSON() });
      if (metodo === 'DELETE') return r.fulfill({ status: 204 });
      const intera = { ...riassunto, definition: definizione };
      return r.fulfill({ json: metodo === 'GET' ? { items: [intera, { ...intera, id: 'r2', name: 'Notte' }] } : intera });
    }
    return r.fulfill({ json: {} });
  });
  await page.setViewportSize({ width: 1024, height: 600 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Routine', exact: true }).click();
  await page.waitForTimeout(700);
  return richieste;
}

test('spegnere una routine senza PIN', async ({ page }) => {
  const richieste = await apri(page);
  const interruttore = page.getByRole('switch', { name: 'Attiva Buongiorno' });
  await expect(interruttore).toBeEnabled();
  await expect(interruttore).toHaveCSS('opacity', '1');
  await interruttore.click();
  await expect(interruttore).not.toBeChecked();
  expect(richieste).toEqual([{ metodo: 'PATCH', percorso: '/routines/r1', corpo: { enabled: false } }]);
});

test('modificare una routine conserva opzioni e stato', async ({ page }) => {
  const richieste = await apri(page);
  await page.getByRole('button', { name: 'Modifica Notte' }).click();
  await expect(page.getByRole('button', { name: 'Togli Orario' })).toBeVisible();
  await page.screenshot({ path: 'test-results/routine-modifica.png' });
  await page.getByRole('button', { name: 'Salva routine' }).click();
  await expect(page.getByText('Routine salvata')).toBeVisible();
  expect(richieste).toEqual([{ metodo: 'PATCH', percorso: '/routines/r2', corpo: { name: 'Notte', enabled: false, definition: definizione } }]);
});

test('eliminare una routine chiede conferma', async ({ page }) => {
  const richieste = await apri(page);
  await page.getByRole('button', { name: 'Modifica Buongiorno' }).click();
  await page.getByRole('button', { name: 'Elimina', exact: true }).first().click();
  const foglio = page.getByRole('dialog', { name: 'Eliminare “Buongiorno”?' });
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'test-results/routine-elimina.png' });
  expect(richieste).toEqual([]);
  await foglio.getByRole('button', { name: 'Elimina', exact: true }).click();
  await expect(page.getByText('Routine eliminata')).toBeVisible();
  expect(richieste.map((r) => r.metodo)).toEqual(['DELETE']);
});
