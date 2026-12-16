import { describe, expect, it } from 'vitest';
import { disponi, indiceMigliore, misuraVicina, sposta, assoluta } from '../../src/lib/disposizione';
import type { CardSize } from '@luma/api-client';

const s = (id: string, size: CardSize) => ({ id, size });

describe('disposizione della Home', () => {
  it('riproduce la Home disegnata', () => {
    const d = disponi([s('led', 'large'), s('giardino', 'medium'), s('ingresso', 'medium'), s('oggi', 'large'), s('musica', 'medium'), s('raccolta', 'small'), s('pacchi', 'small')]);
    const p = (id: string) => d.posizioni.get(id)!;
    expect(p('led')).toMatchObject({ pagina: 0, x: 0, y: 20, w: 400, h: 230 });
    expect(p('giardino')).toMatchObject({ x: 416, y: 20 });
    expect(p('ingresso')).toMatchObject({ x: 650, y: 20 });
    expect(p('oggi')).toMatchObject({ x: 0, y: 266 });
    expect(p('musica')).toMatchObject({ x: 416, y: 266 });
    expect(p('raccolta')).toMatchObject({ x: 650, y: 266, h: 107 });
    expect(p('pacchi')).toMatchObject({ x: 650, y: 389, h: 107 });
    expect(d.pagine).toBe(1);
  });

  it('va a pagina nuova dopo due righe', () => {
    const d = disponi([s('a', 'large'), s('b', 'large'), s('c', 'large'), s('d', 'large'), s('e', 'medium')]);
    expect(d.posizioni.get('c')).toMatchObject({ pagina: 0, y: 266 });
    expect(d.posizioni.get('e')).toMatchObject({ pagina: 1, x: 0, y: 20 });
    expect(d.pagine).toBe(2);
    expect(assoluta(d.posizioni.get('e')!).x).toBe(940);
  });

  it('trova la posizione di arrivo trascinando', () => {
    const lista = [s('a', 'medium'), s('b', 'medium'), s('c', 'medium')];
    // centro della terza colonna
    expect(indiceMigliore(lista, 'a', 650 + 109, 20 + 115)).toBe(2);
    expect(sposta(lista, 0, 2).map((x) => x.id)).toEqual(['b', 'c', 'a']);
  });

  it('sceglie la misura più vicina all’angolo trascinato', () => {
    expect(misuraVicina(410, 220)).toBe('large');
    expect(misuraVicina(220, 100)).toBe('small');
    expect(misuraVicina(250, 240)).toBe('medium');
  });
});
