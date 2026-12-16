import { expect, test } from '@playwright/test';

const eventi = (...e: object[]) => e.map((x) => `data: ${JSON.stringify(x)}\n\n`).join('');

test('l’agente chiede conferma, mostra l’operazione e la esegue', async ({ page }) => {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  await page.routeWebSocket('**/api/v1/ws', (ws) =>
    ws.send(JSON.stringify({ type: 'snapshot', seq: 1, state: { devices: {}, system: { agent: { enabled: true } } } })),
  );
  const decisioni: unknown[] = [];
  await page.route('**/api/v1/**', (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.slice('/api/v1'.length);
    const conversazione = { id: 'c1', title: 'Routine', updated_at: new Date().toISOString() };
    if (path === '/agent/conversations' && req.method() === 'POST') return route.fulfill({ status: 201, json: conversazione });
    if (path === '/agent/conversations') return route.fulfill({ json: [conversazione] });
    if (path.endsWith('/messages')) {
      expect(req.postDataJSON()).toEqual({ text: 'Crea una routine' });
      const conferma = { id: 'k1', summary: 'Creo la routine Buonanotte', operation: 'Crea una routine', method: 'POST', path: '/routines', body: {} };
      return route.fulfill({ contentType: 'text/event-stream', body: eventi({ type: 'confirm', ...conferma }, { type: 'done' }) });
    }
    if (path.endsWith('/confirm')) {
      decisioni.push(req.postDataJSON());
      const azione = { type: 'tool', summary: 'Creo la routine Buonanotte' };
      return route.fulfill({
        contentType: 'text/event-stream',
        body: eventi(
          { ...azione, status: 'running' },
          { ...azione, status: 'done' },
          { type: 'text', text: 'La routine ' },
          { type: 'text', text: 'è pronta.' },
          { type: 'done' },
        ),
      });
    }
    const risposte: Record<string, unknown> = {
      '/auth/me': { role: 'member', setup_completed: true, user: { username: 'prova' } },
    };
    return route.fulfill({ json: risposte[path] ?? { items: [] } });
  });
  await page.goto('/#/agente');
  await page.getByLabel('Messaggio').fill('Crea una routine');
  await page.getByRole('button', { name: 'Invia' }).click();
  await expect(page.getByText('Crea una routine · /routines')).toBeVisible();
  await page.getByRole('button', { name: 'Conferma' }).click();
  await expect(page.getByText('La routine è pronta.')).toBeVisible();
  await expect(page.locator('.azione')).toHaveText(['Creo la routine Buonanotte']);
  expect(decisioni).toEqual([{ confirmation_id: 'k1', approve: true }]);
  expect(errori).toEqual([]);
});
