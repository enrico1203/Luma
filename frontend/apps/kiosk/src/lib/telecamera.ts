// Indirizzi della telecamera. Il backend li esporrà con la fase 7
// (piano, sezione 10): finché non sono in contracts/openapi.json non esiste
// nessun dispositivo con la capacità camera e queste funzioni non si usano.
// Quando arrivano, vanno spostati nel client generato.

import type { Clip } from '@luma/api-client';

const base = '/api/v1/camera';

export const fotogramma = (id: string, t: number) => `${base}/${encodeURIComponent(id)}/frame?t=${t}`;
export const flusso = (id: string) => `${base}/${encodeURIComponent(id)}/stream`;

export async function clip(id: string, limit: number): Promise<Clip[]> {
  const r = await fetch(`${base}/${encodeURIComponent(id)}/clips?limit=${limit}`, { credentials: 'same-origin' });
  if (!r.ok) return [];
  return ((await r.json()) as { items: Clip[] }).items;
}
