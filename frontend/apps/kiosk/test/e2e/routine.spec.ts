// Il foglio "Cosa fare" cambia altezza scegliendo Avviso: deve restare aperto.
import { expect, test, type Page } from '@playwright/test';
async function apri(page: Page, remoto: boolean) {
  await page.routeWebSocket('**/api/v1/ws', (ws) => {
    ws.send(
      JSON.stringify({
        type: 'snapshot',
        seq: 1,
        state: {
          devices: {
            hub: {
              id: 'hub',
              kind: 'camera',
              source: { type: 'hub' },
              name: 'Webcam',
              online: true,
              capabilities: ['camera', 'motion'],
              state: { record_motion: true },
            },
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
          connectors: { telegram: { id: 'telegram', name: 'Telegram', status: 'ok', data: { bot: 'luma_bot', pair_code: '1', chats: [] } } },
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
  await page.route('**/api/v1/routines**', (r) => r.fulfill({ json: { items: [] } }));
  await page.goto('/');
}
for (const [nome, remoto, w, h] of [
  ['display', false, 1024, 600],
  ['web', true, 1600, 900],
] as const) {
  test(`routine avviso ${nome}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await apri(page, remoto);
    await page.getByRole('button', { name: 'Routine', exact: true }).click();
    await page.waitForTimeout(700);
    await page.getByRole('button', { name: 'Aggiungi azione' }).click();
    await page.waitForTimeout(700);
    await page.getByRole('dialog', { name: 'Cosa fare' }).getByText('Avviso', { exact: true }).click();
    await page.waitForTimeout(900);
    const box = (await page.getByRole('dialog', { name: 'Cosa fare' }).boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(h + 1);
    await expect(page.getByText('Testo dell’avviso')).toBeInViewport();
  });
}

test('routine dalla telecamera con il video su Telegram', async ({ page }) => {
  await apri(page, false);
  await page.getByRole('button', { name: 'Routine', exact: true }).click();
  await page.waitForTimeout(700);
  await page.getByRole('button', { name: 'Scegli quando parte' }).click();
  await page.getByText('Telecamera', { exact: true }).click();
  await page.getByRole('button', { name: 'Pollice in su' }).click();
  await page.getByRole('button', { name: 'Aggiungi', exact: true }).first().click();
  await expect(page.getByText('La telecamera vede')).toBeVisible();
  await page.getByRole('button', { name: 'Aggiungi azione' }).click();
  await page.waitForTimeout(700);
  const allora = page.getByRole('dialog', { name: 'Cosa fare' });
  await allora.getByText('Telegram', { exact: true }).click();
  await allora.getByText('Con il video', { exact: true }).click();
  for (const t of 'ciao') await allora.getByRole('button', { name: t, exact: true }).first().click();
  await allora.getByRole('button', { name: 'Aggiungi', exact: true }).first().click();
  await expect(page.getByText('Telegram, con video')).toBeVisible();
});
