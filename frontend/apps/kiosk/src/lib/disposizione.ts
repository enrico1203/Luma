// Disposizione delle schede della Home in pagine orizzontali.
// Misure dalle specifiche: area 868×520, righe da 230 con 16 di distanza,
// schede grandi 400×230, medie 218×230, piccole 218×107 (due in colonna).
// Funzioni pure, senza DOM: si provano con vitest e costano poco durante un gesto.

import type { CardSize, LayoutCard } from '@luma/api-client';

export const AREA_W = 868;
export const PASSO_PAGINA = 940;
export const GAP = 16;
export const RIGA_H = 230;
export const PICCOLA_H = 107;
export const MARGINE_ALTO = 20;
export const RIGHE = 2;

export const misure: Record<CardSize, { w: number; h: number }> = {
  small: { w: 218, h: PICCOLA_H },
  medium: { w: 218, h: RIGA_H },
  large: { w: 400, h: RIGA_H },
};

export interface Posizione {
  id: string;
  pagina: number;
  /** coordinate nella pagina */
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Disposizione {
  posizioni: Map<string, Posizione>;
  pagine: number;
}

export function disponi(schede: Pick<LayoutCard, 'id' | 'size'>[]): Disposizione {
  const posizioni = new Map<string, Posizione>();
  let pagina = 0;
  let riga = 0;
  let x = 0;
  let colonnaAperta: { x: number; y: number; pagina: number } | null = null;

  const yRiga = () => MARGINE_ALTO + riga * (RIGA_H + GAP);
  const nuovaRiga = () => {
    riga++;
    x = 0;
    colonnaAperta = null;
    if (riga >= RIGHE) {
      riga = 0;
      pagina++;
    }
  };

  for (const s of schede) {
    const m = misure[s.size] ?? misure.medium;
    if (s.size === 'small' && colonnaAperta) {
      const c: { x: number; y: number; pagina: number } = colonnaAperta;
      posizioni.set(s.id, { id: s.id, pagina: c.pagina, x: c.x, y: c.y + PICCOLA_H + GAP, w: m.w, h: m.h });
      colonnaAperta = null;
      continue;
    }
    if (x > 0 && x + m.w > AREA_W) nuovaRiga();
    const pos: Posizione = { id: s.id, pagina, x, y: yRiga(), w: m.w, h: m.h };
    posizioni.set(s.id, pos);
    colonnaAperta = s.size === 'small' ? { x, y: pos.y, pagina } : null;
    x += m.w + GAP;
  }
  const pagine = schede.length ? Math.max(...Array.from(posizioni.values(), (p) => p.pagina)) + 1 : 1;
  return { posizioni, pagine };
}

/** Coordinate assolute nella pista delle pagine. */
export function assoluta(p: Posizione): { x: number; y: number } {
  return { x: p.pagina * PASSO_PAGINA + p.x, y: p.y };
}

export function sposta<T>(lista: T[], da: number, a: number): T[] {
  const r = lista.slice();
  const [el] = r.splice(da, 1);
  r.splice(a, 0, el);
  return r;
}

/**
 * Durante il trascinamento: in quale posizione dell'elenco va la scheda
 * perché il suo centro finisca il più vicino possibile al punto (cx, cy),
 * espresso nelle coordinate della pista.
 */
export function indiceMigliore(schede: Pick<LayoutCard, 'id' | 'size'>[], id: string, cx: number, cy: number): number {
  const da = schede.findIndex((s) => s.id === id);
  if (da < 0) return -1;
  let migliore = da;
  let distanza = Infinity;
  for (let i = 0; i < schede.length; i++) {
    const ordine = sposta(schede, da, i);
    const p = disponi(ordine).posizioni.get(id)!;
    const a = assoluta(p);
    const d = (a.x + p.w / 2 - cx) ** 2 + (a.y + p.h / 2 - cy) ** 2;
    if (d < distanza - 1) {
      distanza = d;
      migliore = i;
    }
  }
  return migliore;
}

/** La misura più vicina a una larghezza e un'altezza trascinate con l'angolo. */
export function misuraVicina(w: number, h: number): CardSize {
  let best: CardSize = 'medium';
  let d = Infinity;
  for (const [k, m] of Object.entries(misure) as Array<[CardSize, { w: number; h: number }]>) {
    const x = (m.w - w) ** 2 + (m.h - h) ** 2;
    if (x < d) {
      d = x;
      best = k;
    }
  }
  return best;
}
