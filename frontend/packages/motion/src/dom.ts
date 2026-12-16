// Collega i riconoscitori al DOM. Un solo ascoltatore su window per ogni dito,
// che distribuisce i movimenti agli elementi interessati.

import { Arena, GestureRecognizer, type GestureOptions } from './gesture';

const arenas = new Map<number, Arena>();

function arenaFor(e: PointerEvent): Arena {
  let arena = arenas.get(e.pointerId);
  if (arena) return arena;
  arena = new Arena();
  arenas.set(e.pointerId, arena);
  const id = e.pointerId;
  const onMove = (ev: PointerEvent) => {
    if (ev.pointerId !== id) return;
    arena!.move(ev.clientX, ev.clientY, ev.timeStamp);
  };
  const onUp = (ev: PointerEvent) => {
    if (ev.pointerId !== id) return;
    cleanup();
    arena!.up(ev.clientX, ev.clientY, ev.timeStamp);
  };
  const onCancel = (ev: PointerEvent) => {
    if (ev.pointerId !== id) return;
    cleanup();
    arena!.cancel();
  };
  const cleanup = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onCancel);
    arenas.delete(id);
  };
  window.addEventListener('pointermove', onMove, { passive: true });
  window.addEventListener('pointerup', onUp);
  window.addEventListener('pointercancel', onCancel);
  return arena;
}

export interface GestureHandle {
  update(options: GestureOptions): void;
  destroy(): void;
  recognizer: GestureRecognizer;
}

/** Azione Svelte (`use:gesture={opzioni}`) o funzione normale. */
export function gesture(node: HTMLElement, options: GestureOptions): GestureHandle {
  const recognizer = new GestureRecognizer(options);
  node.style.touchAction = 'none';
  const onDown = (e: PointerEvent) => {
    if (recognizer.options.enabled === false) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    recognizer.down(e.clientX, e.clientY, e.timeStamp, e.pointerId, arenaFor(e));
  };
  node.addEventListener('pointerdown', onDown);
  return {
    recognizer,
    update(o) {
      recognizer.options = o;
    },
    destroy() {
      node.removeEventListener('pointerdown', onDown);
      recognizer.cancel();
    },
  };
}
