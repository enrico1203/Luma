import { describe, expect, it } from 'vitest';
import { arcoSole, cielo, durata, livelloUv, luna, oraInParole, oraNelFuso, percorsoLuna, settimaneMese } from '../../src/lib/widget';

const frase = (h: number, m: number) =>
  oraInParole(new Date(2026, 11, 18, h, m))
    .map((p) => p.testo)
    .join(' ');

describe('ora in parole', () => {
  it('dice ore e minuti come si parla', () => {
    expect(frase(15, 15)).toBe('Sono le tre e un quarto');
    expect(frase(15, 0)).toBe('Sono le tre in punto');
    expect(frase(9, 31)).toBe('Sono le nove e mezza');
    expect(frase(9, 45)).toBe('Sono le dieci meno un quarto');
    expect(frase(20, 37)).toBe('Sono le nove meno venticinque');
  });

  it("usa il singolare per l'una, mezzogiorno e mezzanotte", () => {
    expect(frase(13, 0)).toBe("È l'una in punto");
    expect(frase(12, 10)).toBe('È mezzogiorno e dieci');
    expect(frase(0, 2)).toBe('È mezzanotte');
    expect(frase(23, 58)).toBe('È mezzanotte');
    expect(frase(0, 50)).toBe("È l'una meno dieci");
    expect(frase(11, 40)).toBe('È mezzogiorno meno venti');
  });
});

describe('luna', () => {
  it('riconosce le fasi di date note', () => {
    expect(luna(new Date(Date.UTC(2024, 3, 8, 18, 21))).nome).toBe('Luna nuova'); // eclissi di sole
    const piena = luna(new Date(Date.UTC(2024, 8, 18, 2, 34)));
    expect(piena.nome).toBe('Luna piena');
    expect(piena.luce).toBeGreaterThan(0.99);
    expect(luna(new Date(Date.UTC(2024, 3, 15, 19, 13))).nome).toBe('Primo quarto');
  });

  it('conta i giorni alla luna piena', () => {
    const nuova = luna(new Date(Date.UTC(2024, 3, 8, 18, 21)));
    expect(nuova.piena).toBeGreaterThan(14);
    expect(nuova.piena).toBeLessThan(15.5);
  });

  it('disegna la parte illuminata dal lato giusto', () => {
    // piena: mezzo bordo a sinistra e terminatore largo quanto il disco a destra
    expect(percorsoLuna(0.5, 10)).toBe('M 10.00 0 A 10.00 10.00 0 0 0 10.00 20.00 A 10.00 10.00 0 0 0 10.00 0 Z');
    expect(percorsoLuna(0.1, 10)).toContain('0 0 1 10.00 20.00'); // crescente: bordo a destra
    expect(percorsoLuna(0.9, 10)).toContain('0 0 0 10.00 20.00'); // calante: bordo a sinistra
  });
});

describe('sole e meteo', () => {
  it("colloca il sole tra alba e tramonto", () => {
    const alba = new Date(2026, 11, 18, 7, 45);
    const tramonto = new Date(2026, 11, 18, 16, 25);
    expect(arcoSole(new Date(2026, 11, 18, 12, 5), alba, tramonto)).toBeCloseTo(0.5);
    expect(arcoSole(new Date(2026, 11, 18, 6, 0), alba, tramonto)).toBeLessThan(0);
  });

  it('scrive le durate', () => {
    expect(durata(130 * 60000)).toBe('2 h 10 min');
    expect(durata(45 * 60000)).toBe('45 min');
    expect(durata(120 * 60000)).toBe('2 h');
  });

  it('sceglie la scena dalla descrizione del connettore', () => {
    expect(cielo('poco nuvoloso')).toBe('variabile');
    expect(cielo('rovesci di neve')).toBe('neve');
    expect(cielo('pioviggine')).toBe('pioggia');
    expect(cielo('sereno', true)).toBe('notte');
    expect(cielo('temporale')).toBe('temporale');
    expect(livelloUv(6.5)).toBe('alto');
  });
});

describe('calendario e fusi', () => {
  it('parte da lunedì', () => {
    const dicembre = settimaneMese(2026, 11); // il 1° dicembre 2026 è martedì
    expect(dicembre[0]).toEqual([null, 1, 2, 3, 4, 5, 6]);
    expect(dicembre.at(-1)).toEqual([28, 29, 30, 31, null, null, null]);
  });

  it("calcola l'ora negli altri fusi", () => {
    const d = new Date('2026-12-18T23:30:00Z');
    const tokyo = oraNelFuso(d, 'Asia/Tokyo');
    expect(tokyo.ora).toBe('08:30');
    expect(oraNelFuso(d, 'UTC').ora).toBe('23:30');
    expect(Math.abs(tokyo.giorno)).toBeLessThanOrEqual(1);
  });
});
