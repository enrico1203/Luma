import { expect, test } from 'vitest';
import { pagineApi, riservate } from '../src/copertura';
import contratto from '../../../../contracts/openapi.json';
import ts from 'typescript';

const sorgenti = import.meta.glob<string>('../src/**/*.{ts,svelte}', {
  eager: true,
  query: '?raw',
  import: 'default',
});

function operazioni(file: string) {
  const sorgente = sorgenti['../src/' + file];
  const script = file.endsWith('.svelte') ? sorgente.match(/<script[^>]*>([\s\S]*?)<\/script>/)?.[1] : sorgente;
  const chiamate = new Set<string>();
  function visita(n: ts.Node) {
    if (
      ts.isCallExpression(n) &&
      ts.isPropertyAccessExpression(n.expression) &&
      ts.isIdentifier(n.expression.expression) &&
      ['api', 'sessione'].includes(n.expression.expression.text) &&
      n.arguments.length &&
      ts.isStringLiteral(n.arguments[0])
    ) {
      chiamate.add(n.expression.name.text + ' ' + n.arguments[0].text);
    }
    ts.forEachChild(n, visita);
  }
  visita(ts.createSourceFile(file, script ?? '', ts.ScriptTarget.Latest, true, ts.ScriptKind.TS));
  // Anche gli eventi dei pulsanti possono chiamare direttamente l'API.
  if (file.endsWith('.svelte')) {
    const markup = sorgente.split('</script>')[1].replace(/<!--[\s\S]*?-->/g, '');
    for (const m of markup.matchAll(/\bapi\.(GET|POST|DELETE|PUT|PATCH)\(\s*['"]([^'"]+)['"]/g))
      chiamate.add(m[1] + ' ' + m[2]);
  }
  return chiamate;
}

test('ogni operazione OpenAPI ha una pagina o una motivazione esplicita', () => {
  const previste = Object.entries(contratto.paths).flatMap(([path, metodi]) =>
    Object.keys(metodi)
      .filter((m) => /^(get|put|post|patch|delete|head|options|trace)$/.test(m))
      .map((m) => m.toUpperCase() + ' ' + path),
  );
  const trovate = new Set<string>();
  for (const file of new Set(Object.values(pagineApi).flat())) {
    const azioni = operazioni(file);
    expect(azioni.size, file).toBeGreaterThan(0);
    for (const a of azioni) trovate.add(a);
  }
  for (const [a, motivo] of Object.entries(riservate)) {
    expect(motivo.trim()).not.toBe('');
    expect(trovate.has(a), a).toBe(false);
    trovate.add(a);
  }
  expect([...trovate].sort()).toEqual(previste.sort());
});
