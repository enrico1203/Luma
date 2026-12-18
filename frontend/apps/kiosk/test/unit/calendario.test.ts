import { describe, expect, it } from 'vitest';
import { coloreCalendario, eventiDelGiorno } from '../../src/lib/calendario';

const ev = (id: string, start: Date, end: Date, all_day = false) => ({
  id,
  title: id,
  start: start.toISOString(),
  end: end.toISOString(),
  all_day,
});

describe('eventiDelGiorno', () => {
  const giorno = new Date(2026, 11, 18);
  it('prende gli eventi che toccano il giorno, la fine esclusa', () => {
    const eventi = [
      ev('mattina', new Date(2026, 11, 18, 9), new Date(2026, 11, 18, 10)),
      ev('ieri', new Date(2026, 11, 17, 9), new Date(2026, 11, 17, 10)),
      ev('ferie', new Date(2026, 11, 17), new Date(2026, 11, 19), true),
      ev('domani', new Date(2026, 11, 19), new Date(2026, 11, 20), true),
      ev('notte', new Date(2026, 11, 17, 23), new Date(2026, 11, 18, 1)),
    ];
    expect(eventiDelGiorno(eventi, giorno).map((e) => e.id)).toEqual(['ferie', 'notte', 'mattina']);
  });
  it('tiene un evento senza durata', () => {
    const a = new Date(2026, 11, 18, 0, 0);
    expect(eventiDelGiorno([ev('zero', a, a)], giorno)).toHaveLength(1);
  });
});

describe('coloreCalendario', () => {
  it('sceglie il colore dal tipo', () => {
    const cal = [{ id: 'g', type: 'google_calendar', name: 'Google', writable: true, connected: true }];
    expect(coloreCalendario(cal, 'g')).toBe('var(--luma-accent-yellow)');
    expect(coloreCalendario([], 'local')).toBe('var(--luma-accent)');
    expect(coloreCalendario([], 'altro')).toBe('var(--luma-alpha-text-40)');
  });
});
