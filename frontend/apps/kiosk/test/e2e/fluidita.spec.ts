import { expect, test, type Page, type Locator, type TestInfo } from '@playwright/test';

async function apri(page: Page) {
  const errori: string[] = [];
  page.on('pageerror', (e) => errori.push(e.message));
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
  // In un contesto isolato Chromium misura i tempi con precisione sufficiente
  // a distinguere i 16,67 ms di un fotogramma a 60 Hz dal limite di 16,7 ms.
  await page.route('/', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      headers: {
        ...response.headers(),
        'Cross-Origin-Opener-Policy': 'same-origin',
        'Cross-Origin-Embedder-Policy': 'require-corp',
      },
    });
  });
  await page.goto('/');
  expect(await page.evaluate(() => crossOriginIsolated)).toBe(true);
  return errori;
}

async function rallenta(page: Page) {
  await page.evaluate(() => document.fonts.ready.then(() => true));
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 6 });
}

async function misura(cursore: Locator) {
  await cursore.evaluate((el) => {
    const tempi: number[] = [];
    const livello = el.querySelector<HTMLElement>('.livello') ?? el;
    const iniziale = livello.style.transform;
    let inizio = 0,
      primo = 0,
      fine = false;
    const frame = (t: number) => {
      if (fine) return;
      tempi.push(t);
      if (!primo && livello.style.transform !== iniziale) primo = performance.now() - inizio;
      requestAnimationFrame(frame);
    };
    el.addEventListener(
      'pointerdown',
      () => {
        inizio = performance.now();
        requestAnimationFrame(frame);
      },
      { once: true },
    );
    el.addEventListener(
      'pointerup',
      () => {
        fine = true;
        el.setAttribute('data-misura', JSON.stringify({ tempi, primo }));
      },
      { once: true },
    );
  });
}

async function verifica(cursore: Locator, info: TestInfo) {
  const { tempi, primo }: { tempi: number[]; primo: number } = JSON.parse((await cursore.getAttribute('data-misura'))!);
  const ms = tempi
    .slice(1)
    .map((t, i) => t - tempi[i])
    .sort((a, b) => a - b);
  const misure = { fotogrammi: ms.length, p95: ms[Math.ceil(ms.length * 0.95) - 1], max: ms.at(-1), primo };
  console.log(misure);
  await info.attach('fotogrammi.json', { body: JSON.stringify({ misure, ms }), contentType: 'application/json' });

  expect(ms.length).toBeGreaterThan(30);
  expect(primo).toBeGreaterThan(0);
  expect(primo).toBeLessThanOrEqual(50);
  expect(misure.p95).toBeLessThanOrEqual(16.7);
  expect(misure.max).toBeLessThanOrEqual(50);
}

test('Luci a 1024×600, CPU rallentata 6 volte e un solo comando al rilascio', async ({ page }, info) => {
  const comandi: { capability: string; value: number }[] = [];
  await page.route('**/api/v1/layouts/kiosk', (r) => r.fulfill({ json: { id: 'kiosk', data: { cards: [] } } }));
  await page.route('**/api/v1/devices/led/commands', (r) => {
    comandi.push(r.request().postDataJSON());
    return r.fulfill({ json: { command_id: 'prova', status: 'confirmed' } });
  });
  const errori = await apri(page);
  await page.getByRole('button', { name: 'Luci', exact: true }).click();
  const cursore = page.getByRole('slider', { name: 'Luminosità', exact: true });
  await expect(cursore).toBeVisible();
  await rallenta(page);
  const box = (await cursore.boundingBox())!;
  const y = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width * 0.3, y);
  await cursore.evaluate((el) => {
    const tempi: number[] = [];
    const livello = el.querySelector<HTMLElement>('.livello')!;
    const iniziale = livello.style.transform;
    let inizio = 0,
      primo = 0,
      fine = false;
    const frame = (t: number) => {
      if (fine) return;
      tempi.push(t);
      if (!primo && livello.style.transform !== iniziale) primo = performance.now() - inizio;
      requestAnimationFrame(frame);
    };
    el.addEventListener(
      'pointerdown',
      () => {
        inizio = performance.now();
        requestAnimationFrame(frame);
      },
      { once: true },
    );
    el.addEventListener(
      'pointerup',
      () => {
        fine = true;
        el.setAttribute('data-misura', JSON.stringify({ tempi, primo }));
      },
      { once: true },
    );
  });
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, y, { steps: 60 });
  expect(comandi).toEqual([]);
  await page.mouse.up();
  await expect.poll(() => comandi.length).toBe(1);
  expect(comandi[0].capability).toBe('brightness');
  expect(comandi[0].value).toBeGreaterThanOrEqual(78);
  expect(comandi[0].value).toBeLessThanOrEqual(81);
  await verifica(cursore, info);
  expect(errori).toEqual([]);
});

test('Home a 1024×600, cambio pagina con CPU rallentata 6 volte', async ({ page }, info) => {
  const cards = ['weather', 'alarm', 'nodes', 'routines', 'parcels'].map((kind) => ({ id: kind, kind, size: 'large' }));
  await page.route('**/api/v1/layouts/kiosk', (r) => r.fulfill({ json: { id: 'kiosk', version: 1, data: { cards } } }));
  const errori = await apri(page);
  await expect(page.getByRole('button', { name: 'Pagina 2', exact: true })).toBeVisible();
  await rallenta(page);
  const pista = page.getByTestId('pista');
  await page.mouse.move(900, 280);
  await misura(pista);
  await page.mouse.down();
  await page.mouse.move(150, 280, { steps: 60 });
  await page.mouse.up();
  await expect(page.getByLabel('Pagina 2 di 2')).toBeVisible();
  await verifica(pista, info);
  expect(errori).toEqual([]);
});

test('Home, pressione lunga, riordino e cambio misura con salvataggi al rilascio', async ({page},info)=>{
  let cards=['weather','alarm','nodes'].map(kind=>({id:kind,kind,size:'medium'}));
  let versione=1;
  await page.route('**/api/v1/layouts/kiosk', r=>{
    if(r.request().method()==='PUT'){
      const body=r.request().postDataJSON();
      expect(body.version).toBe(versione);
      cards=body.data.cards;
      versione++;
    }
    return r.fulfill({json:{id:'kiosk',version:versione,data:{cards}}});
  });
  const errori=await apri(page);
  const meteo=page.locator('[data-id="weather"]');
  await expect(meteo).toBeVisible();
  await rallenta(page);
  await meteo.hover();
  await page.mouse.down();
  const fine=page.getByRole('button',{name:'Fine',exact:true});
  await expect(fine).toBeVisible();
  await page.mouse.up();
  const nodi=page.locator('[data-id="nodes"]');
  await nodi.hover();
  const a=(await meteo.boundingBox())!;
  await misura(nodi);
  await page.mouse.down();
  await page.mouse.move(a.x+a.width/2,a.y+a.height/2,{steps:60});
  expect(versione).toBe(1);
  await page.mouse.up();
  await expect.poll(()=>cards.map(c=>c.id)).toEqual(['nodes','weather','alarm']);
  await verifica(nodi,info);
  const angolo=nodi.getByRole('button',{name:'Cambia misura'});
  await angolo.hover();
  const b=(await angolo.boundingBox())!;
  await page.mouse.down();
  await page.mouse.move(b.x+b.width/2+182,b.y+b.height/2,{steps:20});
  expect(versione).toBe(2);
  await page.mouse.up();
  await expect.poll(()=>cards[0].size).toBe('large');
  expect(versione).toBe(3);
  await fine.click();
  await page.reload();
  await expect(page.getByTestId('scheda').first()).toHaveAttribute('data-id','nodes');
  await expect(nodi).toHaveCSS('width','400px');
  expect(errori).toEqual([]);
});
