// Genera src/generati/icone.ts dalle icone SVG in docs/design/icone.
// Tiene solo il contenuto dell'SVG: dimensioni e colore li decide il componente Icon.
import { readFileSync, readdirSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve, basename } from 'node:path';
import { fileURLToPath } from 'node:url';

const qui = dirname(fileURLToPath(import.meta.url));
const cartella = resolve(qui, '../../../../docs/design/icone');
const destinazione = resolve(qui, '../src/generati/icone.ts');

const file = readdirSync(cartella).filter((f) => f.endsWith('.svg')).sort();
const voci = file.map((f) => {
  const svg = readFileSync(resolve(cartella, f), 'utf8');
  const interno = svg
    .replace(/^[\s\S]*?<svg[^>]*>/, '')
    .replace(/<\/svg>\s*$/, '')
    .replace(/\s+/g, ' ')
    .replace(/> </g, '><')
    .trim();
  return [basename(f, '.svg'), interno];
});

const ts = `// Generato da frontend/packages/ui/scripts/genera-icone.mjs a partire da docs/design/icone. Non modificare a mano.
export const icone = {
${voci.map(([n, c]) => `  ${JSON.stringify(n)}: ${JSON.stringify(c)},`).join('\n')}
} as const;

export type NomeIconaDesign = keyof typeof icone;
`;

if (process.argv.includes('--verifica')) {
  let attuale = '';
  try {
    attuale = readFileSync(destinazione, 'utf8');
  } catch {}
  if (attuale !== ts) {
    console.error('src/generati/icone.ts non è aggiornato: eseguire npm run genera -w @luma/ui');
    process.exit(1);
  }
  if (voci.length !== 32) {
    console.error(`attese 32 icone, trovate ${voci.length}`);
    process.exit(1);
  }
  console.log(`icone: ${voci.length} generate e aggiornate`);
} else {
  mkdirSync(dirname(destinazione), { recursive: true });
  writeFileSync(destinazione, ts);
  console.log('scritto', destinazione, voci.length, 'icone');
}
