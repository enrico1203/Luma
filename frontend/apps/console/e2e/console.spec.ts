import { test, expect } from '@playwright/test';

test('prima accensione da telefono e connessione a una rete nascosta', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  let admin = false;
  let completato = false;
  let connesso = false;
  const posizione = { name: 'Comune', latitude: 45, longitude: 10 };
  const scritture: string[] = [];
  await page.routeWebSocket('**/api/v1/ws', () => {});
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.slice('/api/v1'.length);
    if (req.method() !== 'GET') scritture.push(path);
    if (path === '/auth/me') {
      if (!admin) return route.fulfill({ status: 401, json: { error: { code: 'auth_required' } } });
      return route.fulfill({ json: { role: 'admin', setup_completed: completato } });
    }
    if (path === '/setup/admin') {
      expect(req.postDataJSON().use_cookies).toBe(true);
      admin = true;
    }
    if (path === '/setup/complete') completato = true;
    if (path === '/setup/location') expect(req.postDataJSON()).toEqual(posizione);
    if (path === '/system/network/wifi/connect') {
      expect(req.postDataJSON()).toMatchObject({ hidden: true, ssid: 'Prova' });
      connesso = true;
    }
    const risposte: Record<string, unknown> = {
      '/setup': { completed: completato, has_admin: admin, language: 'it', tunnel_configured: true },
      '/setup/places': { items: [{ ...posizione, region: 'Regione' }] },
      '/setup/location': { location: posizione },
      '/system/network': { result: { primary: connesso ? 'wifi' : 'ethernet' } },
      '/history/series': [],
      '/capabilities': [],
    };
    return route.fulfill({ json: risposte[path] ?? { items: [] } });
  });

  await page.goto('/');
  await page.getByLabel('Nome utente').fill('prova');
  await page.getByLabel('Password').fill(crypto.randomUUID());
  await page.getByText('Crea account', { exact: true }).click();
  await page.getByText('Configura il WiFi dell’hub').click();
  await page.getByText('Rete nascosta').click();
  await page.getByLabel('Nome della rete').fill('Prova');
  await page.getByRole('button', { name: 'Collega', exact: true }).click();
  await expect(page.getByText('WiFi collegato.')).toBeVisible();
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByText('Continua', { exact: true }).click();
  await page.getByLabel('Comune', { exact: true }).fill('Comune');
  await page.getByRole('button', { name: 'Cerca', exact: true }).click();
  await page.getByRole('button', { name: /Regione/ }).click();
  await expect(page.getByText('Il tunnel Cloudflare è già configurato.')).toBeVisible();
  await page.getByText('Concludi la configurazione').click();
  await expect(page.getByRole('heading', { name: 'Casa', exact: true })).toBeVisible();
  expect(scritture).toEqual([
    '/setup/admin',
    '/system/network/wifi/connect',
    '/setup/general',
    '/setup/location',
    '/setup/complete',
  ]);
  expect(errori).toEqual([]);
});

test('alla scadenza del WebSocket rinnova la sessione e dopo la revoca torna all’accesso', async ({
  page,
  context,
  baseURL,
}) => {
  await context.addCookies([{ name: 'luma_csrf', value: crypto.randomUUID(), url: baseURL! }]);
  let valida = true,
    revocata = false,
    rinnovi = 0,
    connessioni = 0;
  let scade: () => void;
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    connessioni++;
    scade = () => {
      valida = false;
      ws.close({ code: 4401 });
    };
  });
  await page.route('**/api/v1/**', (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith('/auth/refresh')) {
      rinnovi++;
      valida = !revocata;
    }
    if (path.endsWith('/auth/me') || path.endsWith('/auth/refresh')) {
      if (!valida) return r.fulfill({ status: 401, json: { error: { code: 'auth_required' } } });
      return r.fulfill({ json: { role: 'admin', setup_completed: true } });
    }
    return r.fulfill({ json: path.endsWith('/capabilities') || path.endsWith('/history/series') ? [] : { items: [] } });
  });
  await page.goto('/');
  await expect.poll(() => connessioni).toBe(1);
  scade!();
  await expect.poll(() => connessioni).toBe(2);
  expect(rinnovi).toBe(1);
  revocata = true;
  scade!();
  await expect(page.getByLabel('Nome utente')).toBeVisible();
  expect(rinnovi).toBe(2);
});

test('un campo JSON non valido impedisce il salvataggio del connettore', async ({ page }) => {
  const scritture: unknown[] = [];
  await page.routeWebSocket('**/api/v1/ws', () => {});
  await page.route('**/api/v1/**', (r) => {
    const url = r.request().url();
    if (url.endsWith('/auth/me')) return r.fulfill({ json: { role: 'admin', setup_completed: true } });
    if (url.endsWith('/connectors/catalog'))
      return r.fulfill({
        json: [
          {
            type: 'prova',
            name: 'Calendario di prova',
            secret_fields: [],
            config_schema: { type: 'object', properties: { eventi: { type: 'array' } } },
          },
        ],
      });
    if (r.request().method() === 'POST') scritture.push(r.request().postDataJSON().config);
    return r.fulfill({ json: { items: [] } });
  });
  await page.goto('/#/connettori');
  await page.getByText('Calendario di prova').click();
  const campo = page.getByLabel('eventi (JSON)');
  const salva = page.getByRole('button', { name: 'Salva connettore' });
  await campo.fill('[');
  await salva.click();
  await expect(campo).toBeFocused();
  expect(scritture).toEqual([]);
  await campo.fill('["lunedì"]');
  await salva.click();
  await expect.poll(() => scritture).toEqual([{ eventi: ['lunedì'] }]);
});
