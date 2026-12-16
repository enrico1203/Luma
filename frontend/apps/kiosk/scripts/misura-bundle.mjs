// Misura il JavaScript iniziale compresso del kiosk e fallisce oltre 150 KB
// (obiettivo della sezione 7 del piano). Iniziale = script di index.html.
import { readFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';

const LIMITE_KB = 150;
const html = readFileSync('dist/index.html', 'utf8');
const script = [...html.matchAll(/<script[^>]+src="\/([^"]+\.js)"/g)].map((m) => m[1]);
const precaricati = [...html.matchAll(/<link[^>]+rel="modulepreload"[^>]+href="\/([^"]+\.js)"/g)].map((m) => m[1]);

let totale = 0;
for (const file of [...script, ...precaricati]) {
  const kb = gzipSync(readFileSync(`dist/${file}`)).length / 1024;
  totale += kb;
  console.log(`${file}: ${kb.toFixed(1)} KB compressi`);
}
console.log(`JavaScript iniziale: ${totale.toFixed(1)} KB su ${LIMITE_KB} KB`);
if (totale > LIMITE_KB) {
  console.error('Oltre il limite.');
  process.exit(1);
}
