import { describe, expect, it } from 'vitest';
import { divisioni, tratti } from '@luma/ui';

describe('andamento', () => {
  it('sceglie divisioni tonde che contengono i valori', () => {
    expect(divisioni(1018.6, 1019.1)).toEqual([1018.6, 1018.8, 1019, 1019.2]);
    expect(divisioni(21.2, 21.4, 6)[0]).toBeLessThanOrEqual(21.2);
    expect(divisioni(5, 5).length).toBeGreaterThan(1);
    const d = divisioni(-3, 12);
    expect(d[0]).toBeLessThanOrEqual(-3);
    expect(d[d.length - 1]).toBeGreaterThanOrEqual(12);
  });
  it('interrompe la linea quando il sensore tace', () => {
    const p = (min: number) => ({ ts: new Date(min * 60e3).toISOString(), value: 1 });
    expect(tratti([p(0), p(15), p(30), p(120), p(135)], '24h').map((t) => t.length)).toEqual([3, 2]);
  });
});
