import { describe, expect, it } from 'vitest';
import { temaDa } from '../../src/lib/tema';

const alle = (h: number, m = 0) => new Date(2026, 11, 16, h, m);

describe('tema', () => {
  it('scelta esplicita', () => {
    expect(temaDa('scuro', alle(12))).toBe('scuro');
    expect(temaDa('chiaro', alle(23))).toBe('chiaro');
  });
  it('automatico senza meteo: sera dalle 19 alle 7', () => {
    expect(temaDa('auto', alle(18, 59))).toBe('chiaro');
    expect(temaDa('auto', alle(19))).toBe('scuro');
    expect(temaDa('auto', alle(6, 59))).toBe('scuro');
    expect(temaDa('auto', alle(7))).toBe('chiaro');
  });
  it('automatico con alba e tramonto', () => {
    const alba = alle(7, 41).toISOString();
    const tramonto = alle(16, 33).toISOString();
    expect(temaDa('auto', alle(17), alba, tramonto)).toBe('chiaro');
    expect(temaDa('auto', alle(17, 5), alba, tramonto)).toBe('scuro');
    expect(temaDa('auto', alle(7, 40), alba, tramonto)).toBe('scuro');
    expect(temaDa('auto', alle(8), alba, tramonto)).toBe('chiaro');
  });
});
