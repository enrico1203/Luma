// Calendario: eventi di un giorno e colore di ciascun calendario.

import type { CalendarEvent, CalendarInfo } from '@luma/api-client';

export const stessoGiorno = (a: Date, b: Date) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** Eventi che toccano un giorno: prima quelli di tutto il giorno, poi per ora di inizio. La fine è esclusa. */
export function eventiDelGiorno(eventi: CalendarEvent[], giorno: Date): CalendarEvent[] {
  const inizio = new Date(giorno.getFullYear(), giorno.getMonth(), giorno.getDate()).getTime();
  const fine = new Date(giorno.getFullYear(), giorno.getMonth(), giorno.getDate() + 1).getTime();
  return eventi
    .filter((e) => {
      const a = new Date(e.start).getTime();
      const b = new Date(e.end ?? e.start).getTime();
      return a < fine && (b > inizio || (b === a && a >= inizio));
    })
    .sort((x, y) => Number(!!y.all_day) - Number(!!x.all_day) || x.start.localeCompare(y.start));
}

const COLORI: Record<string, string> = {
  local: 'var(--luma-accent)',
  google_calendar: 'var(--luma-accent-yellow)',
  microsoft_calendar: 'var(--luma-accent-red)',
};

/** Colore del punto di un calendario, secondo il suo tipo; iCal in grigio. */
export function coloreCalendario(calendari: CalendarInfo[], id: string): string {
  const tipo = calendari.find((c) => c.id === id)?.type ?? (id === 'local' ? 'local' : '');
  return COLORI[tipo] ?? 'var(--luma-alpha-text-40)';
}
