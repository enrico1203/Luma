// Formati italiani per ore, date, numeri e durate. Nessun testo di esempio qui.

const oraFmt = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', hour12: false });
const giornoFmt = new Intl.DateTimeFormat('it-IT', { weekday: 'long', day: 'numeric', month: 'long' });
const settimanaFmt = new Intl.DateTimeFormat('it-IT', { weekday: 'long' });
const breveFmt = new Intl.DateTimeFormat('it-IT', { weekday: 'short' });

export const maiuscola = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

export function ora(d: Date | string | number): string {
  return oraFmt.format(new Date(d));
}

/** "Mercoledì 16 dicembre" */
export function dataLunga(d: Date): string {
  return maiuscola(giornoFmt.format(d));
}

export function giornoSettimana(d: Date): string {
  return maiuscola(settimanaFmt.format(d));
}

export function giornoBreve(d: Date): string {
  return breveFmt.format(d).replace('.', '');
}

export function numero(v: number, decimali = 0): string {
  return new Intl.NumberFormat('it-IT', { minimumFractionDigits: decimali, maximumFractionDigits: decimali }).format(v);
}

/** "8,4°" */
export function gradi(v: number | undefined | null, decimali = 1): string {
  if (v === undefined || v === null || Number.isNaN(v)) return '–';
  return `${numero(v, decimali)}°`;
}

function inizioGiorno(d: Date): number {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  return x.getTime();
}

/** differenza in giorni di calendario tra due date */
export function giorniDa(oggi: Date, d: Date): number {
  return Math.round((inizioGiorno(d) - inizioGiorno(oggi)) / 86400000);
}

/** "oggi", "domani", "dopodomani", "ieri" o il giorno della settimana */
export function giornoRelativo(oggi: Date, d: Date): string {
  const n = giorniDa(oggi, d);
  if (n === 0) return 'oggi';
  if (n === 1) return 'domani';
  if (n === 2) return 'dopodomani';
  if (n === -1) return 'ieri';
  return settimanaFmt.format(d);
}

/** "17:12" se oggi, "Ieri, 18:20", altrimenti "Lun, 18:20" */
export function quando(oggi: Date, d: Date): string {
  const n = giorniDa(oggi, d);
  if (n === 0) return ora(d);
  if (n === -1) return `Ieri, ${ora(d)}`;
  return `${maiuscola(giornoBreve(d))}, ${ora(d)}`;
}

export function secondi(s: number): string {
  const n = Math.round(s);
  return n === 1 ? '1 secondo' : `${n} secondi`;
}

/** "adesso", "1 minuto fa", "5 minuti fa", "2 ore fa" */
export function fa(adesso: Date, d: Date | string | null | undefined): string {
  if (!d) return 'mai';
  const s = Math.max(0, (adesso.getTime() - new Date(d).getTime()) / 1000);
  if (s < 45) return 'adesso';
  const m = Math.round(s / 60);
  if (m < 60) return m === 1 ? '1 minuto fa' : `${m} minuti fa`;
  const h = Math.round(m / 60);
  if (h < 24) return h === 1 ? "un'ora fa" : `${h} ore fa`;
  const g = Math.round(h / 24);
  return g === 1 ? 'ieri' : `${g} giorni fa`;
}

/** "1:42" */
export function minSec(ms: number): string {
  const t = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
}

export function plurale(n: number, uno: string, molti: string): string {
  return `${n} ${n === 1 ? uno : molti}`;
}
