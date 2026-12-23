// Vista con più telecamere e grafici della schermata Clima, con dati finti.
import { expect, test, type Page } from '@playwright/test';

const adesso = Date.now();
const immagine = '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect width="640" height="360" fill="gray"/></svg>';

async function apri(page: Page, quante = 2) {
  const telecamere = ['Soggiorno', 'Ingresso', 'Garage', 'Cantina'].slice(0, quante).map((name, i) => ({
    id: i ? `n${i}` : 'hub',
    kind: 'camera',
    source: { type: i ? 'node' : 'hub' },
    name,
    online: i < 3,
    capabilities: ['camera', 'motion'],
    state: { record_motion: true, motion: i === 1, ...(i ? {} : { record_audio: false }) },
  }));
  const sensore = {
    id: 'g1',
    kind: 'sensor',
    source: { type: 'node' },
    name: 'Giardino',
    online: true,
    capabilities: ['temperature', 'humidity', 'pressure', 'illuminance', 'uv_index', 'voc_index'],
    state: { temperature: 27.4, humidity: 41, pressure: 1018.7, illuminance: 320, uv_index: 1, voc_index: 100 },
  };
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: {
          devices: Object.fromEntries([...telecamere, sensore].map((d) => [d.id, d])),
          system: {
            setup: { completed: true },
            network: { state: 'online', primary: 'ethernet' },
            display: { idle_s: 0, theme: 'light' },
            tunnel: { connected: true },
          },
          nodes: {},
          rooms: {},
          connectors: {},
          routines: {},
          alarms: { items: {}, ringing: null },
          media: null,
        },
      }),
    );
  });
  await page.route('**/api/v1/**', (r) => {
    const url = new URL(r.request().url());
    const percorso = url.pathname.replace('/api/v1', '');
    if (percorso === '/auth/me') return r.fulfill({ json: { kind: 'kiosk', role: 'admin', username: 'prova' } });
    if (percorso === '/layouts/kiosk') return r.fulfill({ json: { id: 'kiosk', data: { cards: [] } } });
    if (/frame|thumbnail|mjpeg/.test(percorso)) return r.fulfill({ contentType: 'image/svg+xml', body: immagine });
    if (percorso.endsWith('/clips')) {
      const id = percorso.split('/')[2];
      const items = [1, 2, 3].map((k) => ({
        id: `${id}-${k}`,
        device_id: id,
        started_at: new Date(adesso - k * (id === 'hub' ? 40 : 65) * 60e3).toISOString(),
        duration_s: 30,
        thumbnail_url: `/api/v1/camera/clips/${id}-${k}/thumbnail`,
        video_url: `/api/v1/camera/clips/${id}-${k}/video`,
      }));
      return r.fulfill({ json: { items, next_cursor: null } });
    }
    if (percorso === '/history') {
      const base = { temperature: 24, humidity: 45, pressure: 1016 }[url.searchParams.get('metric')!] ?? 50;
      const punti = Array.from({ length: 96 }, (_, k) => ({ ts: new Date(adesso - (96 - k) * 900e3).toISOString(), value: base + 3 * Math.sin(k / 14) }));
      return r.fulfill({ json: { points: punti.filter((_, k) => k < 40 || k > 50), resolution: '15m' } });
    }
    return r.fulfill({ status: 404, json: { error: { code: 'not_found', message: '' } } });
  });
  await page.setViewportSize({ width: 1024, height: 600 });
  await page.goto('/');
}

test('tutte le telecamere insieme, poi una', async ({ page }) => {
  await apri(page);
  await page.getByRole('button', { name: 'Telecamera', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Telecamere' })).toBeVisible();
  await expect(page.getByRole('listitem')).toHaveCount(5);
  await page.waitForTimeout(900);
  await page.screenshot({ path: 'test-results/telecamere.png' });
  await page.getByRole('button', { name: 'Apri Ingresso' }).click();
  await expect(page.getByRole('heading', { name: 'Ingresso' })).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'test-results/telecamera-una.png' });
});

test('quattro telecamere stanno nello schermo', async ({ page }) => {
  await apri(page, 4);
  await page.getByRole('button', { name: 'Telecamera', exact: true }).click();
  const ultima = page.getByRole('button', { name: 'Apri Cantina' });
  await expect(ultima).toBeInViewport({ ratio: 1 });
  await expect(ultima.getByText('Non risponde')).toBeVisible();
  await page.screenshot({ path: 'test-results/telecamere-quattro.png' });
});

test('la misura toccata va nel grafico grande', async ({ page }) => {
  await apri(page);
  await page.getByRole('button', { name: 'Clima', exact: true }).click();
  await expect(page.getByRole('img', { name: 'Andamento: Temperatura' })).toBeVisible();
  await page.waitForTimeout(700); // la schermata finisce di entrare
  await page.getByRole('button', { name: 'Mostra il grafico: Pressione' }).click();
  expect(await page.evaluate(() => scrollY)).toBe(0);
  await expect(page.getByRole('img', { name: 'Andamento: Pressione' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mostra il grafico: Temperatura' })).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'test-results/clima.png' });
});

test('se il video parte senza immagini restano i fotogrammi', async ({ page }) => {
  await apri(page);
  await page.getByRole('button', { name: 'Telecamera', exact: true }).click();
  const ingresso = page.getByRole('button', { name: 'Apri Ingresso' });
  await expect(ingresso.getByRole('img')).toBeVisible();
  await ingresso.locator('video').dispatchEvent('playing');
  await page.waitForTimeout(1500);
  await expect(ingresso.getByRole('img')).toBeVisible();
});
