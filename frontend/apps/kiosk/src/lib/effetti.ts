// Animazioni della striscia LED e colori proposti.
// I valori RGB qui sono dati per il dispositivo (quello che la striscia deve
// emettere) e per l'anteprima dei LED, non colori dell'interfaccia: questi
// ultimi arrivano solo dai token.

import type { Rgb } from '@luma/api-client';

export type IdEffetto = 'tinta' | 'onda' | 'respiro' | 'arcobaleno' | 'fuoco' | 'scia' | 'scintille' | 'tramonto';

/** colore di un LED nell'anteprima: null = colore scelto dall'utente */
export type PuntoLed = [Rgb | null, number];

export interface Effetto {
  id: IdEffetto;
  nome: string;
  usaColore: boolean;
  punti: PuntoLed[];
  puntiScuro?: PuntoLed[];
}

const p = (c: Rgb | null, o = 1): PuntoLed => [c, o];
const ARANCIO_SCINTILLE: Rgb = [242, 168, 51];
const BIANCO_SCINTILLE: Rgb = [255, 240, 220];

export const effetti: Effetto[] = [
  { id: 'tinta', nome: 'Tinta unita', usaColore: true, punti: [p(null), p(null), p(null), p(null), p(null), p(null), p(null)] },
  { id: 'onda', nome: 'Onda', usaColore: true, punti: [p(null, 0.25), p(null, 0.6), p(null), p(null, 0.6), p(null, 0.25), p(null, 0.6), p(null)] },
  { id: 'respiro', nome: 'Respiro', usaColore: true, punti: [p(null, 0.2), p(null, 0.45), p(null, 0.75), p(null), p(null, 0.75), p(null, 0.45), p(null, 0.2)] },
  {
    id: 'arcobaleno',
    nome: 'Arcobaleno',
    usaColore: false,
    punti: [p([255, 0, 0]), p([255, 191, 0]), p([128, 255, 0]), p([0, 255, 128]), p([0, 170, 255]), p([43, 0, 255]), p([255, 0, 212])],
  },
  {
    id: 'fuoco',
    nome: 'Fuoco',
    usaColore: false,
    punti: [p([255, 60, 0]), p([255, 150, 20]), p([255, 90, 0]), p([255, 200, 60]), p([255, 70, 0]), p([255, 160, 30]), p([230, 40, 0])],
  },
  { id: 'scia', nome: 'Scia', usaColore: true, punti: [p(null, 0.08), p(null, 0.08), p(null, 0.2), p(null, 0.4), p(null, 0.65), p(null), p(null, 0.08)] },
  {
    id: 'scintille',
    nome: 'Scintille',
    usaColore: false,
    punti: [0.25, 1, 0.25, 0.25, 0.9, 0.25, 1].map((o) => p(ARANCIO_SCINTILLE, o)),
    puntiScuro: [0.12, 1, 0.12, 0.12, 0.9, 0.12, 1].map((o) => p(BIANCO_SCINTILLE, o)),
  },
  {
    id: 'tramonto',
    nome: 'Tramonto',
    usaColore: false,
    punti: [p([255, 190, 60]), p([255, 150, 40]), p([255, 110, 40]), p([245, 80, 70]), p([215, 60, 110]), p([160, 60, 150]), p([100, 60, 170])],
  },
];

export const effettoPerId = (id: string | undefined | null): Effetto => effetti.find((e) => e.id === id) ?? effetti[1];

export interface ColoreLed {
  id: string;
  nome: string;
  rgb: Rgb;
}

export const coloriLed: ColoreLed[] = [
  { id: 'arancione', nome: 'arancione', rgb: [255, 122, 0] },
  { id: 'bianco-caldo', nome: 'bianco caldo', rgb: [255, 214, 170] },
  { id: 'rosso', nome: 'rosso', rgb: [255, 45, 45] },
  { id: 'verde', nome: 'verde', rgb: [50, 205, 110] },
  { id: 'blu', nome: 'blu', rgb: [45, 120, 255] },
  { id: 'viola', nome: 'viola', rgb: [165, 80, 255] },
];

export function stessoColore(a: Rgb | undefined | null, b: Rgb): boolean {
  return !!a && Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) < 24;
}

/** nome del colore più vicino tra quelli proposti */
export function nomeColore(c: Rgb | undefined | null): string {
  if (!c) return 'arancione';
  let best = coloriLed[0];
  let d = Infinity;
  for (const k of coloriLed) {
    const x = (k.rgb[0] - c[0]) ** 2 + (k.rgb[1] - c[1]) ** 2 + (k.rgb[2] - c[2]) ** 2;
    if (x < d) {
      d = x;
      best = k;
    }
  }
  return d < 3000 ? best.nome : 'personalizzato';
}

export function eArancio(c: Rgb | undefined | null): boolean {
  return !c || stessoColore(c, coloriLed[0].rgb);
}

/** "Onda arancione", "Arcobaleno", con ", segue il suono" se serve */
export function descrizione(effetto: string | undefined, colore: Rgb | undefined, suono = false): string {
  const e = effettoPerId(effetto);
  const base = e.usaColore ? `${e.nome} ${nomeColore(colore)}` : e.nome;
  return suono ? `${base}, segue il suono` : base;
}

export const rgbCss = (c: Rgb) => `rgb(${c[0]} ${c[1]} ${c[2]})`;
