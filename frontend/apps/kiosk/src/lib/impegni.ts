// Impegni da mostrare: eventi del calendario e promemoria con una scadenza.

import type { State } from '@luma/api-client';

export interface Impegno {
  id: string;
  calendario: string;
  inizio: Date;
  fine: Date;
  titolo: string;
  promemoria: boolean;
  tuttoIlGiorno: boolean;
}

export function impegni(stato: State | null): Impegno[] {
  const eventi = stato?.calendar?.events ?? [];
  const promemoria = Object.entries(stato?.alarms?.reminders ?? {});
  return [
    ...eventi.map((e) => ({
      id: `${e.calendar ?? 'local'}:${e.id}`,
      calendario: e.calendar ?? 'local',
      inizio: new Date(e.start),
      fine: new Date(e.end ?? e.start),
      titolo: e.title,
      promemoria: false,
      tuttoIlGiorno: !!e.all_day,
    })),
    ...promemoria.map(([id, r]) => ({
      id: `promemoria:${id}`,
      calendario: 'promemoria',
      inizio: new Date(r.due_at),
      fine: new Date(r.due_at),
      titolo: r.text,
      promemoria: true,
      tuttoIlGiorno: false,
    })),
  ].sort((a, b) => a.inizio.getTime() - b.inizio.getTime());
}
