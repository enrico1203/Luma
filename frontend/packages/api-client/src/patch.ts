// Applicazione delle modifiche del WebSocket: `path` è una sequenza di chiavi
// separate da "/", con l'escape di JSON Pointer (~1 per "/", ~0 per "~").

export function splitPath(path: string): string[] {
  return path
    .replace(/^\//, '')
    .split('/')
    .filter((p) => p !== '')
    .map((p) => p.replace(/~1/g, '/').replace(/~0/g, '~'));
}

/**
 * Modifica `target` sul posto. Crea gli oggetti intermedi che mancano.
 * Con `remove` cancella la chiave (o l'elemento dell'array).
 */
export function applyPatch(target: Record<string, unknown>, path: string, value: unknown, remove = false): void {
  const keys = splitPath(path);
  if (!keys.length) throw new Error('percorso vuoto');
  let node: Record<string, unknown> | unknown[] = target;
  for (let i = 0; i < keys.length - 1; i++) {
    const k = keys[i];
    const next = (node as Record<string, unknown>)[k];
    if (next === null || typeof next !== 'object') {
      if (remove) return;
      const created: Record<string, unknown> = {};
      (node as Record<string, unknown>)[k] = created;
      node = created;
    } else node = next as Record<string, unknown>;
  }
  const last = keys[keys.length - 1];
  if (remove) {
    if (Array.isArray(node)) node.splice(Number(last), 1);
    else delete (node as Record<string, unknown>)[last];
    return;
  }
  if (Array.isArray(node) && last === '-') node.push(value);
  else (node as Record<string, unknown>)[last] = value;
}

export function getPath(target: unknown, path: string): unknown {
  let node = target;
  for (const k of splitPath(path)) {
    if (node === null || typeof node !== 'object') return undefined;
    node = (node as Record<string, unknown>)[k];
  }
  return node;
}
