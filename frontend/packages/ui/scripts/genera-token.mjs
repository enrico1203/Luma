// Genera src/generati/token.css da docs/design/token.json.
// Con --verifica controlla che il risultato coincida con docs/design/token.css
// (stesse variabili e stessi valori) e con il file già generato.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const qui = dirname(fileURLToPath(import.meta.url));
const radice = resolve(qui, '../../../..');
const sorgente = resolve(radice, 'docs/design/token.json');
const riferimento = resolve(radice, 'docs/design/token.css');
const destinazione = resolve(qui, '../src/generati/token.css');

const token = JSON.parse(readFileSync(sorgente, 'utf8'));

function nomeVariabile(nome) {
  // "color/alpha/accent-40" -> "--luma-alpha-accent-40", "color/bg" -> "--luma-bg"
  return '--luma-' + nome.replace(/^color\//, '').replace(/\//g, '-');
}

function valoreCss(v) {
  const m = /^#([0-9a-f]{6})(?:@([0-9.]+))?$/i.exec(v.trim());
  if (!m) throw new Error(`Valore non riconosciuto: ${v}`);
  const hex = m[1].toLowerCase();
  if (m[2] === undefined) return `#${hex}`;
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  return `rgb(${r} ${g} ${b} / ${Number(m[2])})`;
}

function blocco(modo) {
  return Object.entries(token)
    .map(([nome, valori]) => `  ${nomeVariabile(nome)}: ${valoreCss(valori[modo])};`)
    .join('\n');
}

// Alias derivati dai token, non colori nuovi:
// - su-accento: testo e icone sull'arancio, sempre scuri (README di design);
// - su-foto: testo chiaro sopra le fotografie, uguale nei due temi.
const chiaro = token['color/text'].Chiaro;
const scuro = token['color/text'].Dark;
const alias = `  --luma-su-accento: ${valoreCss(chiaro)};\n  --luma-su-foto: ${valoreCss(scuro)};`;

const css = `/* Generato da frontend/packages/ui/scripts/genera-token.mjs a partire da docs/design/token.json. Non modificare a mano. */
:root,
[data-tema='chiaro'] {
${blocco('Chiaro')}
${alias}
  color-scheme: light;
}

[data-tema='scuro'] {
${blocco('Dark')}
${alias}
  color-scheme: dark;
}
`;

function variabili(testo, selettore) {
  const i = testo.indexOf(selettore);
  const corpo = testo.slice(testo.indexOf('{', i) + 1, testo.indexOf('}', i));
  const mappa = new Map();
  for (const riga of corpo.split('\n')) {
    const m = /^\s*(--[\w-]+):\s*([^;]+);/.exec(riga);
    if (m) mappa.set(m[1], m[2].trim());
  }
  return mappa;
}

if (process.argv.includes('--verifica')) {
  const rif = readFileSync(riferimento, 'utf8');
  let errori = 0;
  for (const sel of ["[data-tema='chiaro']", "[data-tema='scuro']"]) {
    const attese = variabili(rif, sel);
    const ottenute = variabili(css, sel);
    for (const [k, v] of attese) {
      if (ottenute.get(k) !== v) {
        console.error(`${sel} ${k}: atteso ${v}, generato ${ottenute.get(k)}`);
        errori++;
      }
    }
  }
  let attuale = '';
  try {
    attuale = readFileSync(destinazione, 'utf8');
  } catch {}
  if (attuale !== css) {
    console.error('src/generati/token.css non è aggiornato: eseguire npm run genera -w @luma/ui');
    errori++;
  }
  if (errori) process.exit(1);
  console.log('token: generati e coerenti con docs/design/token.css');
} else {
  mkdirSync(dirname(destinazione), { recursive: true });
  writeFileSync(destinazione, css);
  console.log('scritto', destinazione);
}
