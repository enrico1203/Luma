// Prepara le immagini del kiosk a partire da docs/design/immagini.
// Ogni immagine esce già alla misura in cui viene mostrata (piano, sezione 7,
// regola 7) e in WebP. Le uscite stanno in src/assets/generati/, ignorata da git.
//
// Per i colori diversi dall'arancio della striscia LED si ricavano anche
// "maschere neutre": immagini in cui conta solo il canale alfa. Il kiosk le usa
// come mask-image di un livello a tinta unita, fermo; a muoversi è solo il
// livello intero, con transform. Vedi src/componenti/LuceParete.svelte.
import sharp from 'sharp';
import { mkdirSync, existsSync, statSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const qui = dirname(fileURLToPath(import.meta.url));
const sorgente = resolve(qui, '../../../../docs/design/immagini');
const uscita = resolve(qui, '../src/assets/generati');
mkdirSync(join(uscita, 'luce'), { recursive: true });
mkdirSync(join(uscita, 'maschere'), { recursive: true });

const forza = process.argv.includes('--forza');
const qualita = 82;
let fatti = 0;
let saltati = 0;

function aggiornato(dest, ...src) {
  if (forza || !existsSync(dest)) return false;
  const t = statSync(dest).mtimeMs;
  return src.every((s) => statSync(s).mtimeMs <= t) && statSync(fileURLToPath(import.meta.url)).mtimeMs <= t;
}

async function copertina(nome, dest, w, h, posizione = 'centre') {
  const src = join(sorgente, nome);
  const out = join(uscita, dest);
  if (aggiornato(out, src)) return saltati++;
  await sharp(src).resize(w, h, { fit: 'cover', position: posizione }).webp({ quality: qualita }).toFile(out);
  fatti++;
}

// Foto della parete per le schede della Home (grande 400×230, media 218×230 con lo stesso file).
const animazioni = ['spenta', 'tinta', 'onda', 'respiro', 'arcobaleno', 'fuoco', 'scia', 'scintille', 'tramonto'];
for (const a of animazioni) await copertina(`parete-${a}.jpg`, `parete-${a}.webp`, 400, 230);

// Base della schermata Striscia LED, già 868×175.
{
  const src = join(sorgente, 'parete-spenta-868x175.png');
  const out = join(uscita, 'parete-striscia.webp');
  if (!aggiornato(out, src)) {
    await sharp(src).resize(868, 175).webp({ quality: 86 }).toFile(out);
    fatti++;
  } else saltati++;
}

// Telecamera: pannello in diretta 572×396, scheda 218×230, miniature 96×64. Nodo: 280×396.
await copertina('telecamera-ingresso.jpg', 'ingresso-grande.webp', 572, 396);
await copertina('telecamera-ingresso.jpg', 'ingresso-scheda.webp', 218, 230);
await copertina('telecamera-ingresso.jpg', 'ingresso-mini.webp', 96, 64);
await copertina('nodo.jpg', 'nodo.webp', 280, 396);

// Strati di luce arancioni: già alla misura giusta (alti 175).
const strati = readdirSync(join(sorgente, 'luce')).filter((f) => f.endsWith('.png'));
for (const f of strati) {
  const src = join(sorgente, 'luce', f);
  const out = join(uscita, 'luce', f.replace(/\.png$/, '.webp'));
  if (aggiornato(out, src)) {
    saltati++;
    continue;
  }
  await sharp(src).webp({ quality: 85, alphaQuality: 90 }).toFile(out);
  fatti++;
}

// Maschere neutre degli strati che usano un colore (tinta unita, onda, respiro, scia).
// - <nome>-alone: alfa dello strato originale (la luce colorata);
// - <nome>-nucleo: solo la parte più calda e luminosa, che resta quasi bianca.
for (const nome of ['tinta', 'onda', 'scia']) {
  const src = join(sorgente, 'luce', `${nome}.png`);
  const alone = join(uscita, 'maschere', `${nome}-alone.webp`);
  const nucleo = join(uscita, 'maschere', `${nome}-nucleo.webp`);
  if (aggiornato(alone, src) && aggiornato(nucleo, src)) {
    saltati += 2;
    continue;
  }
  const { data, info } = await sharp(src).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const n = info.width * info.height;
  const a = Buffer.alloc(n * 4);
  const c = Buffer.alloc(n * 4);
  for (let i = 0; i < n; i++) {
    const r = data[i * 4];
    const g = data[i * 4 + 1];
    const b = data[i * 4 + 2];
    const al = data[i * 4 + 3];
    // Lo strato è quasi bianco dove la luce è debole: conta quanto è "colorato".
    const sat = Math.max(0, Math.min(1, (r - b) / 200));
    a[i * 4] = a[i * 4 + 1] = a[i * 4 + 2] = 255;
    a[i * 4 + 3] = Math.round(al * (0.35 + 0.65 * sat));
    const caldo = Math.max(0, Math.min(1, (g - 150) / 90)) * sat;
    c[i * 4] = c[i * 4 + 1] = c[i * 4 + 2] = 255;
    c[i * 4 + 3] = Math.round(al * caldo * 0.85);
  }
  const raw = { raw: { width: info.width, height: info.height, channels: 4 } };
  await sharp(a, raw).webp({ quality: 80, alphaQuality: 80 }).toFile(alone);
  await sharp(c, raw).webp({ quality: 80, alphaQuality: 80 }).toFile(nucleo);
  fatti += 2;
}

// Maschere per le schede della Home con un colore diverso dall'arancio:
// quanto la foto accesa è più luminosa della foto spenta.
for (const a of ['tinta', 'onda', 'respiro', 'scia']) {
  const acc = join(sorgente, `parete-${a}.jpg`);
  const spe = join(sorgente, 'parete-spenta.jpg');
  const out = join(uscita, 'maschere', `parete-${a}.webp`);
  if (aggiornato(out, acc, spe)) {
    saltati++;
    continue;
  }
  const opz = { fit: 'cover', position: 'centre' };
  const on = await sharp(acc).resize(400, 230, opz).removeAlpha().raw().toBuffer();
  const off = await sharp(spe).resize(400, 230, opz).removeAlpha().raw().toBuffer();
  const n = 400 * 230;
  const m = Buffer.alloc(n * 4);
  for (let i = 0; i < n; i++) {
    const lOn = 0.3 * on[i * 3] + 0.59 * on[i * 3 + 1] + 0.11 * on[i * 3 + 2];
    const lOff = 0.3 * off[i * 3] + 0.59 * off[i * 3 + 1] + 0.11 * off[i * 3 + 2];
    const caldo = on[i * 3] - on[i * 3 + 2] - (off[i * 3] - off[i * 3 + 2]);
    const v = Math.max(0, Math.min(255, (lOn - lOff) * 2.2 + caldo * 1.2));
    m[i * 4] = m[i * 4 + 1] = m[i * 4 + 2] = 255;
    m[i * 4 + 3] = Math.round(v);
  }
  await sharp(m, { raw: { width: 400, height: 230, channels: 4 } }).webp({ quality: 78, alphaQuality: 78 }).toFile(out);
  fatti++;
}

writeFileSync(join(uscita, 'LEGGIMI.txt'), 'Generato da scripts/prepara-immagini.mjs a partire da docs/design/immagini. Non modificare a mano.\n');
console.log(`immagini: ${fatti} generate, ${saltati} già aggiornate`);
