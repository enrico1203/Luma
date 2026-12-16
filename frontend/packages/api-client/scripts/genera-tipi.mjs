// Punto di arrivo della fase successiva: quando contracts/openapi.json esiste,
// i tipi di src/schema.ts si generano da lì invece di scriverli a mano.
// Uso: npm run genera-tipi -w @luma/api-client
import { existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const qui = dirname(fileURLToPath(import.meta.url));
const contratto = resolve(qui, '../../../../contracts/openapi.json');
const uscita = resolve(qui, '../src/generati/openapi.ts');

if (!existsSync(contratto)) {
  console.log('contracts/openapi.json non c\'è ancora: restano i tipi scritti a mano in src/schema.ts');
  process.exit(0);
}
const r = spawnSync('npx', ['--yes', 'openapi-typescript', contratto, '-o', uscita], { stdio: 'inherit' });
process.exit(r.status ?? 1);
