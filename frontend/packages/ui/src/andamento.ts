// Geometria dei grafici nel tempo, comune a console e display.

export interface Punto {
  ts: string;
  value: number;
  min?: number | null;
  max?: number | null;
}

export type Periodo = '6h' | '24h' | '7g' | '30g' | '1a';
type Risoluzione = 'raw' | '15m' | '1h' | '1d';

export const PERIODI: Record<Periodo, { nome: string; ore: number; risoluzione: Risoluzione }> = {
  '6h': { nome: '6 ore', ore: 6, risoluzione: 'raw' },
  '24h': { nome: '24 ore', ore: 24, risoluzione: '15m' },
  '7g': { nome: '7 giorni', ore: 24 * 7, risoluzione: '1h' },
  '30g': { nome: '30 giorni', ore: 24 * 30, risoluzione: '1h' },
  '1a': { nome: '1 anno', ore: 24 * 365, risoluzione: '1d' },
};
/** Oltre questo intervallo senza letture la linea si interrompe. */
const VUOTO_MS: Record<Risoluzione, number> = { raw: 10 * 60e3, '15m': 45 * 60e3, '1h': 3 * 3600e3, '1d': 3 * 86400e3 };

/** Divisioni tonde (1, 2, 5, 10...) che contengono tutti i valori. */
export function divisioni(min: number, max: number, minimo = 0): number[] {
  const ampiezza = Math.max(max - min, minimo) || 1;
  const grezzo = ampiezza / 3;
  const potenza = 10 ** Math.floor(Math.log10(grezzo));
  const passo = [1, 2, 5, 10].map((n) => n * potenza).find((p) => p >= grezzo)!;
  const out: number[] = [];
  const primo = Math.floor(min / passo + 1e-9);
  const ultimo = Math.max(Math.ceil(max / passo - 1e-9), primo + 1);
  for (let i = primo; i <= ultimo; i++) out.push(Number((i * passo).toPrecision(12)));
  return out;
}

/** Tratti continui: dove il sensore ha taciuto la linea non inventa valori. */
export function tratti(punti: Punto[], periodo: Periodo): Punto[][] {
  const vuoto = VUOTO_MS[PERIODI[periodo].risoluzione];
  const out: Punto[][] = [];
  let prima = -Infinity;
  for (const p of punti) {
    const t = Date.parse(p.ts);
    if (t - prima > vuoto) out.push([]);
    out[out.length - 1].push(p);
    prima = t;
  }
  return out;
}

/** Ore o giorni da scrivere sotto il grafico, su istanti tondi e in ora locale. */
export function tacche(periodo: Periodo, da: number, a: number): number[] {
  const t = new Date(da);
  const out: number[] = [];
  if (periodo === '1a') {
    t.setDate(1);
    t.setHours(0, 0, 0, 0);
    for (; t.getTime() <= a; t.setMonth(t.getMonth() + 2)) out.push(t.getTime());
  } else if (periodo === '7g' || periodo === '30g') {
    t.setHours(0, 0, 0, 0);
    for (; t.getTime() <= a; t.setDate(t.getDate() + (periodo === '7g' ? 1 : 7))) out.push(t.getTime());
  } else {
    const passo = periodo === '6h' ? 2 : 6;
    t.setHours(Math.floor(t.getHours() / passo) * passo, 0, 0, 0);
    for (; t.getTime() <= a; t.setHours(t.getHours() + passo)) out.push(t.getTime());
  }
  return out.filter((x) => x > da);
}

export function testoTacca(periodo: Periodo, t: number): string {
  const d = new Date(t);
  if (periodo === '6h' || periodo === '24h') return d.toLocaleTimeString('it', { hour: '2-digit', minute: '2-digit' });
  if (periodo === '7g') return d.toLocaleDateString('it', { weekday: 'short' });
  if (periodo === '30g') return d.toLocaleDateString('it', { day: 'numeric', month: 'short' });
  return d.toLocaleDateString('it', { month: 'short' });
}
