// Un solo requestAnimationFrame per tutta l'interfaccia. Gira solo finché c'è
// qualcuno iscritto, così a schermo fermo il processore resta libero.

export type FrameCallback = (time: number, dt: number) => void;

export interface Scheduler {
  request(cb: (t: number) => void): number;
  cancel(id: number): void;
  now(): number;
}

const browserScheduler: Scheduler = {
  request: (cb) => requestAnimationFrame(cb),
  cancel: (id) => cancelAnimationFrame(id),
  now: () => performance.now(),
};

const fallbackScheduler: Scheduler = {
  request: (cb) => setTimeout(() => cb(Date.now()), 16) as unknown as number,
  cancel: (id) => clearTimeout(id),
  now: () => Date.now(),
};

let scheduler: Scheduler =
  typeof requestAnimationFrame === 'function' ? browserScheduler : fallbackScheduler;

const callbacks = new Set<FrameCallback>();
const afterCallbacks = new Set<FrameCallback>();
let handle = 0;
let lastTime = 0;

/** Statistiche usate dai test di fluidità: tempo di JavaScript per fotogramma. */
export const frameStats = {
  enabled: false,
  /** durata in ms del lavoro fatto nel ticker, un valore per fotogramma */
  work: [] as number[],
  max: 2000,
};

function loop(time: number) {
  handle = 0;
  const dt = lastTime ? Math.min(time - lastTime, 64) : 1000 / 60;
  lastTime = time;
  const start = frameStats.enabled ? scheduler.now() : 0;
  for (const cb of Array.from(callbacks)) cb(time, dt);
  for (const cb of Array.from(afterCallbacks)) cb(time, dt);
  if (frameStats.enabled) {
    frameStats.work.push(scheduler.now() - start);
    if (frameStats.work.length > frameStats.max) frameStats.work.shift();
  }
  if (callbacks.size || afterCallbacks.size) handle = scheduler.request(loop);
  else lastTime = 0;
}

function ensureRunning() {
  if (!handle) handle = scheduler.request(loop);
}

/** Chiama `cb` a ogni fotogramma finché non si annulla l'iscrizione. */
export function onFrame(cb: FrameCallback): () => void {
  callbacks.add(cb);
  ensureRunning();
  return () => {
    callbacks.delete(cb);
  };
}

/** Come onFrame, ma dopo tutte le molle: serve alla coda degli aggiornamenti. */
export function afterFrame(cb: FrameCallback): () => void {
  afterCallbacks.add(cb);
  ensureRunning();
  return () => {
    afterCallbacks.delete(cb);
  };
}

/** Esegue `cb` una volta al prossimo fotogramma. */
export function nextFrame(cb: FrameCallback): () => void {
  const once: FrameCallback = (t, dt) => {
    callbacks.delete(once);
    cb(t, dt);
  };
  return onFrame(once);
}

export function now(): number {
  return scheduler.now();
}

/** Solo per i test: sostituisce requestAnimationFrame e l'orologio. */
export function setScheduler(s: Scheduler | null) {
  if (handle) scheduler.cancel(handle);
  handle = 0;
  lastTime = 0;
  scheduler = s ?? (typeof requestAnimationFrame === 'function' ? browserScheduler : fallbackScheduler);
  if (callbacks.size || afterCallbacks.size) ensureRunning();
}

/** Solo per i test. */
export function resetTicker() {
  callbacks.clear();
  afterCallbacks.clear();
  if (handle) scheduler.cancel(handle);
  handle = 0;
  lastTime = 0;
}
