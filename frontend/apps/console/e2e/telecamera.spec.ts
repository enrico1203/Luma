import { test, expect, type Page } from '@playwright/test';

// Nodo simulato vero (sim-node-n1) su un hub temporaneo: il video arriva dal
// nodo, il movimento diventa una clip e si vede da console e display.
test('dal movimento alla clip, su console e display', async ({ page, browser }) => {
  const codice = process.env.LUMA_TEST_CODICE_NODO;
  test.skip(!codice, 'Richiede un hub temporaneo con un nodo simulato da abbinare');
  test.setTimeout(150_000);
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
  const api = 'http://127.0.0.1:18426/api/v1';
  const password = crypto.randomUUID();
  const accesso = await (await page.request.post(api + '/setup/admin', { data: { username: 'prova', password } })).json();
  const headers = { Authorization: `Bearer ${accesso.access_token}` };
  expect((await page.request.post(api + '/setup/complete', { headers })).ok()).toBe(true);
  const { items } = await (await page.request.get(api + '/nodes/enrollments', { headers })).json();
  const abbinamento = await page.request.post(`${api}/nodes/enrollments/${items[0].claim_id}/approve`, {
    headers,
    data: { code: codice, name: 'Ingresso', uplink: { type: 'mqtt' }, modules: { camera: { enabled: true } } },
  });
  expect(abbinamento.status(), await abbinamento.text()).toBe(201);

  await page.goto('http://127.0.0.1:18426/#/telecamera');
  await page.getByLabel('Nome utente').fill('prova');
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Entra' }).click();
  const diretta = (p: Page) => p.locator('video[aria-label="Ingresso in diretta"]');
  await expect(diretta(page)).toHaveClass(/visibile/, { timeout: 45_000 });
  await expect
    .poll(() => diretta(page).evaluate((v: HTMLVideoElement) => v.videoWidth))
    .toBe(640);

  // il video di prova si muove per 10 secondi ogni 30
  const clip = page.getByRole('button', { name: /Guarda la clip/ });
  await expect(clip.first()).toBeVisible({ timeout: 70_000 });
  await clip.first().click();
  await expect
    .poll(() => page.locator('video[aria-label^="Clip del"]').evaluate((v: HTMLVideoElement) => v.duration))
    .toBeGreaterThan(10);

  // zona da ignorare: resta nella configurazione del nodo
  const area = page.getByRole('application', { name: 'Zone da ignorare' });
  await area.scrollIntoViewIfNeeded();
  const r = (await area.boundingBox())!;
  await page.mouse.move(r.x + 10, r.y + 10);
  await page.mouse.down();
  await page.mouse.move(r.x + r.width / 2, r.y + r.height / 2, { steps: 5 });
  await page.mouse.up();
  await page.getByRole('button', { name: 'Salva le zone' }).click();
  await expect
    .poll(async () => (await (await page.request.get(api + '/nodes/n1', { headers })).json()).applied_rev, { timeout: 20_000 })
    .toBe(2);

  const display = await browser.newPage({ viewport: { width: 1024, height: 600 } });
  display.on('pageerror', (e) => errori.push(e.message));
  await display.goto('http://127.0.0.1:18427');
  await display.getByRole('button', { name: 'Telecamera', exact: true }).click();
  await expect(diretta(display)).toHaveClass(/visibile/, { timeout: 45_000 });
  await display.locator('button.clip').first().click();
  await expect
    .poll(() => display.locator('video.riempi').evaluate((v: HTMLVideoElement) => v.currentTime))
    .toBeGreaterThan(1);
  await display.screenshot({ path: 'test-results/telecamera-display.png' });
  await page.screenshot({ path: 'test-results/telecamera-console.png', fullPage: true });
  await display.getByRole('button', { name: 'Torna alla diretta' }).click();
  await display.getByRole('switch', { name: 'Registra i movimenti' }).click();
  await expect
    .poll(async () => (await (await page.request.get(api + '/devices/n1', { headers })).json()).state.record_motion)
    .toBe(false);
  // il nodo riavvia la telecamera: la diretta riprende da sola
  await display.waitForTimeout(3000);
  await expect(diretta(display)).toHaveClass(/visibile/, { timeout: 40_000 });
  const istante = () => diretta(display).evaluate((v: HTMLVideoElement) => v.currentTime);
  await expect.poll(istante).toBeLessThan(25); // collegamento nuovo
  const prima = await istante();
  await expect.poll(istante).toBeGreaterThan(prima);
  expect(errori).toEqual([]);
});
