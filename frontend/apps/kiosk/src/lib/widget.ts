// Calcoli dei widget della Home: ora in parole, fasi lunari, sole, meteo.
// Funzioni pure, senza DOM, provate con vitest.

export interface Parte {
  testo: string;
  forte: boolean;
}

const ORE = ['mezzanotte', "l'una", 'due', 'tre', 'quattro', 'cinque', 'sei', 'sette', 'otto', 'nove', 'dieci', 'undici', 'mezzogiorno'];
const MINUTI: Record<number, string> = {
  5: 'cinque',
  10: 'dieci',
  15: 'un quarto',
  20: 'venti',
  25: 'venticinque',
  30: 'mezza',
};

/** "Sono le tre e un quarto", arrotondato ai cinque minuti. Le parti forti sono ora e minuti. */
export function oraInParole(d: Date): Parte[] {
  let minuti = Math.round(d.getMinutes() / 5) * 5;
  let ora = d.getHours();
  if (minuti === 60) {
    minuti = 0;
    ora++;
  }
  const meno = minuti > 30;
  if (meno) ora++;
  ora %= 24;
  const indice = ora === 12 ? 12 : ora % 12;
  const nome = ORE[indice];
  const singolare = indice === 0 || indice === 1 || indice === 12;
  const parti: Parte[] = [];
  if (singolare) {
    parti.push({ testo: 'È', forte: false }, { testo: nome, forte: true });
  } else {
    parti.push({ testo: 'Sono le', forte: false }, { testo: nome, forte: true });
  }
  if (minuti === 0) {
    if (!singolare || indice === 1) parti.push({ testo: 'in punto', forte: false });
  } else {
    parti.push({ testo: meno ? 'meno' : 'e', forte: false }, { testo: MINUTI[meno ? 60 - minuti : minuti], forte: true });
  }
  return parti;
}

// --- luna -------------------------------------------------------------------

const MESE_SINODICO = 29.530588853;
const LUNA_NUOVA_RIFERIMENTO = Date.UTC(2000, 0, 6, 18, 14);
const GIORNO_MS = 86400000;

export interface Luna {
  /** da 0 (nuova) a 1, con 0,5 alla luna piena */
  fase: number;
  /** parte illuminata, da 0 a 1 */
  luce: number;
  nome: string;
  /** giorni alla prossima luna piena */
  piena: number;
}

const NOMI_LUNA: Array<[number, string]> = [
  [0.0625, 'Luna nuova'],
  [0.1875, 'Falce crescente'],
  [0.3125, 'Primo quarto'],
  [0.4375, 'Gibbosa crescente'],
  [0.5625, 'Luna piena'],
  [0.6875, 'Gibbosa calante'],
  [0.8125, 'Ultimo quarto'],
  [0.9375, 'Falce calante'],
  [1, 'Luna nuova'],
];

export function luna(d: Date): Luna {
  const eta = ((((d.getTime() - LUNA_NUOVA_RIFERIMENTO) / GIORNO_MS) % MESE_SINODICO) + MESE_SINODICO) % MESE_SINODICO;
  const fase = eta / MESE_SINODICO;
  const luce = (1 - Math.cos(2 * Math.PI * fase)) / 2;
  const nome = NOMI_LUNA.find(([limite]) => fase < limite)?.[1] ?? 'Luna nuova';
  const piena = (((MESE_SINODICO / 2 - eta) % MESE_SINODICO) + MESE_SINODICO) % MESE_SINODICO;
  return { fase, luce, nome, piena };
}

/**
 * Parte illuminata di un disco di raggio r con centro (r, r), vista dall'emisfero nord:
 * crescente a destra, calante a sinistra. Metà bordo del disco più l'ellisse del terminatore.
 */
export function percorsoLuna(fase: number, r: number): string {
  const rx = Math.abs(Math.cos(2 * Math.PI * fase)) * r;
  const crescente = fase < 0.5;
  const bordo = crescente ? 1 : 0;
  const terminatore = crescente ? (fase < 0.25 ? 0 : 1) : fase < 0.75 ? 0 : 1;
  const f = (n: number) => n.toFixed(2);
  return `M ${f(r)} 0 A ${f(r)} ${f(r)} 0 0 ${bordo} ${f(r)} ${f(2 * r)} A ${f(rx)} ${f(r)} 0 0 ${terminatore} ${f(r)} 0 Z`;
}

// --- sole -------------------------------------------------------------------

/** Dove si trova il sole tra alba (0) e tramonto (1); fuori da questo intervallo è notte. */
export function arcoSole(adesso: Date, alba: Date, tramonto: Date): number {
  return (adesso.getTime() - alba.getTime()) / (tramonto.getTime() - alba.getTime());
}

/** "2 h 10 min", "45 min" */
export function durata(ms: number): string {
  const minuti = Math.max(0, Math.round(ms / 60000));
  const h = Math.floor(minuti / 60);
  const m = minuti % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

// --- meteo ------------------------------------------------------------------

export type Cielo = 'sereno' | 'notte' | 'variabile' | 'nuvoloso' | 'nebbia' | 'pioggia' | 'neve' | 'temporale';

/** Dalla descrizione del connettore meteo (backend, condition) alla scena da disegnare. */
export function cielo(condizione: string, notte = false): Cielo {
  const c = condizione.toLowerCase();
  if (c.includes('temporale')) return 'temporale';
  if (c.includes('neve')) return 'neve';
  if (c.includes('pioggia') || c.includes('pioviggine') || c.includes('rovesci')) return 'pioggia';
  if (c.includes('nebbia')) return 'nebbia';
  if (c.includes('poco nuvoloso')) return 'variabile';
  if (c.includes('nuvoloso')) return 'nuvoloso';
  return notte ? 'notte' : 'sereno';
}

/** Indice UV secondo la scala dell'OMS. */
export function livelloUv(uv: number): string {
  if (uv < 3) return 'basso';
  if (uv < 6) return 'moderato';
  if (uv < 8) return 'alto';
  if (uv < 11) return 'molto alto';
  return 'estremo';
}

/** Granuli per metro cubo: soglie indicative, uguali per tutte le piante. */
export function livelloPolline(granuli: number): string {
  if (granuli < 10) return 'basso';
  if (granuli < 50) return 'medio';
  return 'alto';
}

// --- calendario del mese ----------------------------------------------------

/** Le settimane del mese, da lunedì; null per le caselle vuote. */
export function settimaneMese(anno: number, mese: number): Array<Array<number | null>> {
  const primo = (new Date(anno, mese, 1).getDay() + 6) % 7;
  const giorni = new Date(anno, mese + 1, 0).getDate();
  const caselle: Array<number | null> = [...Array<null>(primo).fill(null), ...Array.from({ length: giorni }, (_, i) => i + 1)];
  while (caselle.length % 7) caselle.push(null);
  return Array.from({ length: caselle.length / 7 }, (_, i) => caselle.slice(i * 7, i * 7 + 7));
}

// --- orologi del mondo ------------------------------------------------------

export const CITTA = [
  { nome: 'Londra', zona: 'Europe/London' },
  { nome: 'New York', zona: 'America/New_York' },
  { nome: 'Tokyo', zona: 'Asia/Tokyo' },
  { nome: 'Sydney', zona: 'Australia/Sydney' },
];

/** Ore e minuti in un fuso, e di quanti giorni differisce da quello locale (−1, 0, +1). */
export function oraNelFuso(d: Date, zona: string): { ora: string; giorno: number; scarto: number } {
  const parti = new Intl.DateTimeFormat('en-CA', {
    timeZone: zona,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(d);
  const v = (t: string) => Number(parti.find((p) => p.type === t)?.value);
  const la = Date.UTC(v('year'), v('month') - 1, v('day'), v('hour'), v('minute'));
  const qui = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes());
  const giorno = Math.round((Date.UTC(v('year'), v('month') - 1, v('day')) - Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())) / GIORNO_MS);
  const pad = (n: number) => String(n).padStart(2, '0');
  return { ora: `${pad(v('hour'))}:${pad(v('minute'))}`, giorno, scarto: Math.round((la - qui) / 3600000) };
}

/** Notte se l'ora è prima dell'alba o dopo il tramonto di oggi. Senza dati, dalle 20 alle 7. */
export function eNotte(adesso: Date, alba?: string, tramonto?: string): boolean {
  if (!alba || !tramonto) return adesso.getHours() >= 20 || adesso.getHours() < 7;
  const t = adesso.getTime();
  return t < new Date(alba).getTime() || t > new Date(tramonto).getTime();
}
