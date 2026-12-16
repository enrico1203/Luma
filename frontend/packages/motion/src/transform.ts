// Scrittura diretta della trasformazione, fuori dalla reattività del framework.

export interface TransformValues {
  x?: number;
  y?: number;
  scale?: number;
  scaleX?: number;
  scaleY?: number;
  rotate?: number;
}

export function transformString(v: TransformValues): string {
  let s = `translate3d(${round(v.x ?? 0)}px, ${round(v.y ?? 0)}px, 0)`;
  if (v.scale !== undefined && v.scale !== 1) s += ` scale(${round(v.scale, 4)})`;
  if (v.scaleX !== undefined || v.scaleY !== undefined) s += ` scale(${round(v.scaleX ?? 1, 4)}, ${round(v.scaleY ?? 1, 4)})`;
  if (v.rotate) s += ` rotate(${round(v.rotate, 3)}deg)`;
  return s;
}

export function setTransform(el: HTMLElement | null | undefined, v: TransformValues) {
  if (el) el.style.transform = transformString(v);
}

export function setOpacity(el: HTMLElement | null | undefined, o: number) {
  if (el) el.style.opacity = String(round(Math.min(1, Math.max(0, o)), 3));
}

function round(n: number, digits = 2): number {
  const f = 10 ** digits;
  return Math.round(n * f) / f;
}

/** Limita `v` tra `min` e `max`. */
export function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}
