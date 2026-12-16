// Sa se in questo momento c'è un gesto in corso. La coda degli aggiornamenti
// dei sensori lo consulta per non toccare il DOM sotto il dito.

let active = 0;
const endListeners = new Set<() => void>();

export function beginGesture() {
  active++;
}

export function endGesture() {
  if (active === 0) return;
  active--;
  if (active === 0) for (const l of Array.from(endListeners)) l();
}

export function isGestureActive(): boolean {
  return active > 0;
}

export function onGestureEnd(cb: () => void): () => void {
  endListeners.add(cb);
  return () => endListeners.delete(cb);
}

/** Solo per i test. */
export function resetGestureLock() {
  active = 0;
  endListeners.clear();
}
