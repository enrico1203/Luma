// Descrizioni a parole di trigger, condizioni e azioni delle routine.

import type { Action, Condition, Device, State, Trigger } from '@luma/api-client';
import type { NomeIcona } from '@luma/ui';
import { descrizione } from './effetti';
import { nomiSensori, unitaSensori } from './sensori';
import { numero } from './formato';

export interface Voce {
  icona: NomeIcona;
  titolo: string;
  dettaglio: string;
}

const iconaCapacita: Record<string, NomeIcona> = {
  temperature: 'climate',
  humidity: 'humidity',
  pressure: 'pressure',
  illuminance: 'sun',
  uv_index: 'sun',
  voc_index: 'air',
};

const vocale = /^[aeiouàèéìòù]/i;

/** "all’ingresso", "al giardino", "alla cucina" */
export function alLuogo(nome: string): string {
  const n = nome.toLowerCase();
  if (vocale.test(n)) return `all’${n}`;
  if (n.endsWith('a')) return `alla ${n}`;
  return `al ${n}`;
}

/** "in giardino" */
export function inLuogo(nome: string): string {
  return `in ${nome.toLowerCase()}`;
}

function dispositivo(s: State | null, id: unknown): Device | undefined {
  return typeof id === 'string' ? s?.devices?.[id] : undefined;
}

function nomeLuogo(s: State | null, d: Device | undefined): string {
  if (!d) return 'dispositivo';
  const stanza = d.room_id ? s?.rooms?.[d.room_id]?.name : undefined;
  return stanza ?? d.name;
}

export function voceTrigger(s: State | null, t: Trigger): Voce {
  switch (t.kind) {
    case 'sensor': {
      const x = t as Extract<Trigger, { kind: 'sensor' }>;
      const d = dispositivo(s, x.device_id);
      const nome = nomiSensori[x.capability] ?? x.capability;
      const u = unitaSensori[x.capability] ?? '';
      return {
        icona: iconaCapacita[x.capability] ?? 'climate',
        titolo: `${nome} ${inLuogo(nomeLuogo(s, d))}`,
        dettaglio: `${x.op === 'lt' ? 'scende sotto' : 'sale sopra'} ${numero(x.value, x.value % 1 ? 1 : 0)}${u}`,
      };
    }
    case 'time': {
      const x = t as Extract<Trigger, { kind: 'time' }>;
      return { icona: 'clock', titolo: 'Orario', dettaglio: `alle ${x.at}` };
    }
    case 'motion': {
      const d = dispositivo(s, (t as { device_id?: string }).device_id);
      return { icona: 'motion', titolo: 'Movimento', dettaglio: d ? alLuogo(nomeLuogo(s, d)) : 'rilevato' };
    }
    case 'sun': {
      const x = t as Extract<Trigger, { kind: 'sun' }>;
      return { icona: 'sun', titolo: 'Sole', dettaglio: x.event === 'sunset' ? 'al tramonto' : 'all’alba' };
    }
    case 'offline': {
      const d = dispositivo(s, (t as { device_id?: string }).device_id);
      return { icona: 'radio', titolo: d?.name ?? 'Dispositivo', dettaglio: 'smette di rispondere' };
    }
    case 'waste': {
      const at = (t as { at?: string }).at;
      return { icona: 'recycle', titolo: 'Raccolta', dettaglio: `la sera prima${at ? `, ${at}` : ''}` };
    }
    default:
      return { icona: 'routine', titolo: 'Evento', dettaglio: String(t.kind) };
  }
}

export function voceCondizione(s: State | null, c: Condition): Voce {
  if (c.kind === 'time_range') {
    const x = c as Extract<Condition, { kind: 'time_range' }>;
    let dettaglio = 'tutto il giorno';
    if (x.after && x.before) dettaglio = `tra le ${x.after} e le ${x.before}`;
    else if (x.after) dettaglio = `dopo le ${x.after}`;
    else if (x.before) dettaglio = `prima delle ${x.before}`;
    return { icona: 'clock', titolo: 'Orario', dettaglio };
  }
  if (c.kind === 'device_state') {
    const x = c as Extract<Condition, { kind: 'device_state' }>;
    const d = dispositivo(s, x.device_id);
    return { icona: 'check', titolo: d?.name ?? 'Dispositivo', dettaglio: x.value ? 'acceso' : 'spento' };
  }
  return { icona: 'check', titolo: 'Condizione', dettaglio: String(c.kind) };
}

/** Le azioni consecutive sullo stesso dispositivo diventano una voce sola. */
export function vociAzioni(s: State | null, azioni: Action[]): Array<Voce & { indici: number[] }> {
  const out: Array<Voce & { indici: number[] }> = [];
  for (let i = 0; i < azioni.length; i++) {
    const a = azioni[i];
    if (a.kind === 'device') {
      const x = a as Extract<Action, { kind: 'device' }>;
      const gruppo: number[] = [i];
      while (i + 1 < azioni.length && azioni[i + 1].kind === 'device' && (azioni[i + 1] as { device_id: string }).device_id === x.device_id) {
        gruppo.push(++i);
      }
      const d = dispositivo(s, x.device_id);
      const parti: string[] = [];
      let effetto: string | undefined;
      let colore = d?.state.color;
      for (const k of gruppo) {
        const y = azioni[k] as Extract<Action, { kind: 'device' }>;
        if (y.capability === 'effect') effetto = String(y.value);
        else if (y.capability === 'color') colore = y.value as typeof colore;
        else if (y.capability === 'brightness') parti.push(`${y.value}%`);
        else if (y.capability === 'switch') parti.push(y.value ? 'Accesa' : 'Spenta');
      }
      if (effetto) parti.unshift(descrizione(effetto, colore));
      out.push({ icona: d?.kind === 'light' ? 'light' : 'settings', titolo: d?.name ?? 'Dispositivo', dettaglio: parti.join(', '), indici: gruppo });
    } else if (a.kind === 'media') {
      const x = a as Extract<Action, { kind: 'media' }>;
      out.push({
        icona: 'music',
        titolo: 'Musica',
        dettaglio: x.action === 'pause' ? 'Metti in pausa' : x.name ? `Playlist ${x.name}` : 'Riprendi la riproduzione',
        indici: [i],
      });
    } else if (a.kind === 'notify') {
      out.push({ icona: 'check', titolo: 'Avviso', dettaglio: String((a as { text?: string }).text ?? ''), indici: [i] });
    } else if (a.kind === 'wait') {
      out.push({ icona: 'clock', titolo: 'Attesa', dettaglio: `${(a as { seconds?: number }).seconds ?? 0} secondi`, indici: [i] });
    } else out.push({ icona: 'routine', titolo: 'Azione', dettaglio: String(a.kind), indici: [i] });
  }
  return out;
}

// Il backend riceve {type, params} per ogni blocco dell’editor.
export function aBlocco({ kind, ...params }: { kind: string }) {
  return { type: kind, params };
}
