import { expect, test, type Page } from '@playwright/test';

// La stanghetta del cursore deve restare alla stessa distanza dal bordo del
// riempimento anche quando il kiosk è scalato (modalità hub dalla console).

async function apri(page: Page, remoto: boolean) {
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
  await page.route('**/api/v1/auth/me', (r) =>
    r.fulfill({
      json: {
        kind: remoto ? 'user' : 'kiosk',
        role: 'admin',
        username: 'prova',
      },
    }),
  );
  await page.route('**/api/v1/layouts/kiosk', (r) => r.fulfill({ json: { id: 'kiosk', data: { cards: [] } } }));
  await page.route('**/api/v1/devices/led/commands', (r) => r.fulfill({ json: { command_id: 'x', status: 'confirmed' } }));
  await page.goto('/');
}

for (const [nome, remoto, w, h] of [
  ['display', false, 1024, 600],
  ['web', true, 1600, 900],
  ['web-piccolo', true, 800, 500],
] as const) {
  test(`cursore ${nome}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await apri(page, remoto);
    await page.getByRole('button', { name: 'Luci', exact: true }).click();
    const c = page.getByRole('slider', { name: 'Luminosità', exact: true });
    await expect(c).toBeVisible();
    await page.waitForTimeout(800);
    const box = (await c.boundingBox())!;
    const y = box.y + box.height / 2;
    const misura = () =>
      c.evaluate((el) => {
        const r = el.querySelector('.livello')!.getBoundingClientRect();
        const p = el.querySelector('.presa')!.getBoundingClientRect();
        return { distanza: r.right - p.left };
      });
    const distanze: number[] = [];
    await page.mouse.move(box.x + box.width * 0.3, y);
    await page.mouse.down();
    for (const f of [0.4, 0.6, 0.8, 0.95, 1.2]) {
      await page.mouse.move(box.x + box.width * f, y, { steps: 8 });
      distanze.push((await misura()).distanza);
    }
    await page.mouse.up();
    await page.waitForTimeout(600);
    distanze.push((await misura()).distanza);
    const attesa = 14 * (remoto ? Math.min(w / 1024, h / 600) : 1);
    for (const d of distanze) expect(Math.abs(d - attesa)).toBeLessThanOrEqual(1.5);
  });
}
