// Coda degli aggiornamenti dei sensori: si accumulano, si applicano una volta
// per fotogramma e restano in attesa finché c'è un gesto in corso.
// Due aggiornamenti con la stessa chiave si fondono: vince l'ultimo.

import { afterFrame } from './ticker';
import { isGestureActive, onGestureEnd } from './gestureLock';

export interface FrameQueue {
  enqueue(key: string, apply: () => void): void;
  /** Applica subito tutto, anche durante un gesto. */
  flush(): void;
  readonly size: number;
  destroy(): void;
}

export function createFrameQueue(options: { respectGestures?: boolean } = {}): FrameQueue {
  const respect = options.respectGestures ?? true;
  const pending = new Map<string, () => void>();
  let unsubscribe: (() => void) | null = null;

  const flush = () => {
    if (!pending.size) return;
    const items = Array.from(pending.values());
    pending.clear();
    for (const apply of items) apply();
  };

  const tick = () => {
    if (respect && isGestureActive()) {
      // Si riprende alla fine del gesto, senza girare a vuoto a ogni fotogramma.
      stop();
      return;
    }
    flush();
    stop();
  };

  const stop = () => {
    unsubscribe?.();
    unsubscribe = null;
  };

  const schedule = () => {
    if (!unsubscribe) unsubscribe = afterFrame(tick);
  };

  const offGestureEnd = onGestureEnd(() => {
    if (pending.size) schedule();
  });

  return {
    enqueue(key, apply) {
      pending.delete(key);
      pending.set(key, apply);
      if (respect && isGestureActive()) return;
      schedule();
    },
    flush,
    get size() {
      return pending.size;
    },
    destroy() {
      stop();
      offGestureEnd();
      pending.clear();
    },
  };
}
