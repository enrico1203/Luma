import { test, expect } from '@playwright/test';

test('primo avvio dal display senza servizi esterni', async ({ page }) => {
  test.skip(process.env.LUMA_TEST_KIOSK_VUOTO !== '1', 'Richiede Caddy e un hub di prova vuoto');
  const base = 'http://127.0.0.1:18427';
  expect(await (await page.request.get(base + '/api/v1/setup')).json()).toMatchObject({
    completed: false,
    has_admin: false,
  });
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  await page.goto(base);
  const avvio = page.getByRole('dialog', { name: 'Prima accensione' });
  await expect(avvio.getByRole('img', { name: /Apri la console/ })).toBeVisible();
  await avvio.getByRole('button', { name: 'Avanti', exact: true }).click();
  await page.keyboard.type(crypto.randomUUID());
  await avvio.getByRole('button', { name: 'Conferma', exact: true }).click();
  await avvio.getByRole('button', { name: 'Salta posizione' }).click();
  await avvio.getByRole('button', { name: 'Salta', exact: true }).click();
  await expect(avvio).toBeHidden();
  expect(await (await page.request.get(base + '/api/v1/setup')).json()).toMatchObject({
    completed: true,
    has_admin: true,
  });
  await page.getByRole('button', { name: 'Aggiungi scheda' }).click();
  const salvataggio = page.waitForResponse((r) => r.url().endsWith('/layouts/kiosk') && r.request().method() === 'PUT');
  await page.getByRole('button', { name: /Striscia LED/i }).click();
  expect((await salvataggio).ok()).toBeTruthy();
  await page.reload();
  await expect(page.getByTestId('scheda')).toBeVisible();
  await page.getByRole('button', { name: 'Luci', exact: true }).click();
  await expect(page.getByRole('slider', { name: 'Luminosità' })).toBeVisible();
  await page.getByRole('switch', { name: 'Segui il suono' }).click();
  await expect
    .poll(
      async () =>
        (await (await page.request.get(base + '/api/v1/devices')).json()).items.find(
          (d: { kind: string }) => d.kind === 'light',
        )?.state.effect,
    )
    .toBe('suono');
  expect(errori).toEqual([]);
});
