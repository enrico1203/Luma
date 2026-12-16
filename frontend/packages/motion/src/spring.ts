// Molle interrompibili. Il valore e la velocità restano sempre quelli correnti:
// cambiare obiettivo a metà corsa riparte da lì con la velocità che c'era,
// e al rilascio di un trascinamento si passa la velocità del dito.

import { onFrame } from './ticker';

export interface SpringConfig {
  stiffness: number;
  damping: number;
  mass: number;
  /** distanza dall'obiettivo sotto cui la molla si ferma */
  restDelta: number;
  /** velocità (unità al secondo) sotto cui la molla si ferma */
  restSpeed: number;
}

/**
 * Configurazione nello stile di SwiftUI: `response` è il periodo in secondi,
 * `dampingRatio` 1 significa nessun rimbalzo.
 */
export function springConfig(response = 0.42, dampingRatio = 0.86, extra: Partial<SpringConfig> = {}): SpringConfig {
  const mass = extra.mass ?? 1;
  const stiffness = Math.pow((2 * Math.PI) / response, 2) * mass;
  const damping = (4 * Math.PI * dampingRatio * mass) / response;
  return { stiffness, damping, mass, restDelta: 0.01, restSpeed: 0.5, ...extra };
}

export const presets = {
  /** spostamenti di schede e pagine */
  standard: springConfig(0.42, 0.86),
  /** interruttori, piccoli elementi */
  rapida: springConfig(0.28, 0.9),
  /** apertura a tutto schermo */
  morbida: springConfig(0.55, 0.88),
  /** ritorno con un leggero rimbalzo */
  elastica: springConfig(0.5, 0.7),
} as const;

const MAX_STEP_MS = 4;

/** Una molla su un solo numero, senza dipendenze dal DOM: comoda da provare. */
export class SpringValue {
  value: number;
  velocity = 0;
  target: number;
  config: SpringConfig;

  constructor(value: number, config: SpringConfig = presets.standard) {
    this.value = value;
    this.target = value;
    this.config = config;
  }

  get atRest(): boolean {
    return (
      Math.abs(this.target - this.value) <= this.config.restDelta &&
      Math.abs(this.velocity) <= this.config.restSpeed
    );
  }

  /** Avanza di `dtMs` millisecondi. Restituisce true quando è ferma. */
  step(dtMs: number): boolean {
    const { stiffness, damping, mass } = this.config;
    let rest = dtMs;
    while (rest > 0) {
      const h = Math.min(rest, MAX_STEP_MS) / 1000;
      rest -= MAX_STEP_MS;
      const force = -stiffness * (this.value - this.target) - damping * this.velocity;
      this.velocity += (force / mass) * h;
      this.value += this.velocity * h;
    }
    if (this.atRest) {
      this.value = this.target;
      this.velocity = 0;
      return true;
    }
    return false;
  }
}

export interface ToOptions<K extends string> {
  velocity?: Partial<Record<K, number>>;
  config?: SpringConfig;
}

/**
 * Un gruppo di molle aggiornate insieme, con una sola chiamata a `onUpdate`
 * per fotogramma. Tipico uso: x, y e scala di un elemento.
 */
export class Springs<K extends string> {
  private springs: Record<K, SpringValue>;
  private unsubscribe: (() => void) | null = null;
  private restWaiters: Array<() => void> = [];
  private onUpdate: (values: Record<K, number>) => void;
  private current: Record<K, number>;

  constructor(initial: Record<K, number>, onUpdate: (values: Record<K, number>) => void, config: SpringConfig = presets.standard) {
    this.onUpdate = onUpdate;
    this.springs = {} as Record<K, SpringValue>;
    this.current = { ...initial };
    for (const k of Object.keys(initial) as K[]) this.springs[k] = new SpringValue(initial[k], config);
  }

  get(key: K): number {
    return this.springs[key].value;
  }

  velocity(key: K): number {
    return this.springs[key].velocity;
  }

  target(key: K): number {
    return this.springs[key].target;
  }

  get moving(): boolean {
    return this.unsubscribe !== null;
  }

  /** Porta le molle verso i nuovi obiettivi, partendo da dove sono adesso. */
  to(targets: Partial<Record<K, number>>, options: ToOptions<K> = {}): Promise<void> {
    for (const k of Object.keys(targets) as K[]) {
      const s = this.springs[k];
      s.target = targets[k] as number;
      if (options.config) s.config = options.config;
      const v = options.velocity?.[k];
      if (v !== undefined) s.velocity = v;
    }
    this.start();
    return new Promise((resolve) => this.restWaiters.push(resolve));
  }

  /** Salta subito ai valori indicati, senza animazione. */
  set(values: Partial<Record<K, number>>) {
    for (const k of Object.keys(values) as K[]) {
      const s = this.springs[k];
      s.value = s.target = values[k] as number;
      s.velocity = 0;
    }
    this.emit();
    if (Object.values<SpringValue>(this.springs).every((s) => s.atRest)) this.finish();
  }

  /** Ferma tutto dove si trova: serve quando il dito tocca un elemento in movimento. */
  stop() {
    for (const s of Object.values<SpringValue>(this.springs)) {
      s.target = s.value;
      s.velocity = 0;
    }
    this.finish();
  }

  /** Avanza di dt millisecondi. Usato dal ticker e dai test. */
  step(dt: number): boolean {
    let allRest = true;
    for (const s of Object.values<SpringValue>(this.springs)) {
      if (!s.step(dt)) allRest = false;
    }
    this.emit();
    if (allRest) this.finish();
    return allRest;
  }

  destroy() {
    this.unsubscribe?.();
    this.unsubscribe = null;
    this.restWaiters = [];
  }

  private start() {
    if (this.unsubscribe) return;
    this.unsubscribe = onFrame((_t, dt) => this.step(dt));
  }

  private emit() {
    for (const k of Object.keys(this.springs) as K[]) this.current[k] = this.springs[k].value;
    this.onUpdate(this.current);
  }

  private finish() {
    this.unsubscribe?.();
    this.unsubscribe = null;
    const waiters = this.restWaiters;
    this.restWaiters = [];
    for (const w of waiters) w();
  }
}

/**
 * Dove si fermerebbe un oggetto lanciato con velocità `v` (unità/s):
 * serve a scegliere la pagina di destinazione di uno scorrimento.
 */
export function projection(value: number, velocity: number, decelerationRate = 0.998): number {
  return value + (velocity / 1000) * decelerationRate / (1 - decelerationRate);
}

/** Resistenza oltre i bordi, come iOS. */
export function rubberband(overshoot: number, dimension: number, constant = 0.55): number {
  const sign = Math.sign(overshoot);
  const x = Math.abs(overshoot);
  return sign * (1 - 1 / ((x * constant) / dimension + 1)) * dimension;
}
