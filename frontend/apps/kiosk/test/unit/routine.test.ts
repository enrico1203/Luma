import { describe, expect, it } from 'vitest';
import type { State } from '@luma/api-client';
import { quandoParte } from '../../src/lib/routine';

const stato = { devices: { n1: { id: 'n1', name: 'Ingresso' } }, rooms: {} } as unknown as State;

describe('quandoParte', () => {
  it('descrive ogni trigger come nell’elenco delle routine', () => {
    expect(quandoParte(stato, [{ type: 'time', params: { at: '23:00' } }])).toBe('Alle 23:00');
    expect(quandoParte(stato, [{ type: 'motion', params: { device_id: 'n1' } }])).toBe('Movimento all’ingresso');
    expect(quandoParte(stato, [{ type: 'waste', params: { at: '21:30' } }])).toBe('La sera prima, 21:30');
  });

  it('unisce più trigger e resta vuota senza', () => {
    const orari = ['07:00', '08:00'].map((at) => ({ type: 'time', params: { at } }));
    expect(quandoParte(stato, orari)).toBe('Alle 07:00 o alle 08:00');
    expect(quandoParte(stato, [])).toBe('');
  });
});
