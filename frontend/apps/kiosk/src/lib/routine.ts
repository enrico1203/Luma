// Descrizioni a parole di trigger, condizioni e azioni delle routine.

import type { Block, Device, State } from '@luma/api-client';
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

/** "per almeno 10 minuti", oppure niente */
const durata = (p: Parametri) => (p.for_min ? ` per almeno ${p.for_min} minuti` : '');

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

// I parametri arrivano dal backend, che li ha già validati (GET /routines/blocks).
type Parametri = Record<string, any>;

function voceSensore(s: State | null, p: Parametri, [sotto, sopra]: [string, string]): Voce {
  return {
    icona: iconaCapacita[p.capability] ?? 'climate',
    titolo: `${nomiSensori[p.capability] ?? p.capability} ${inLuogo(nomeLuogo(s, dispositivo(s, p.device_id)))}`,
    dettaglio: `${p.op === 'lt' ? sotto : sopra} ${numero(p.value, p.value % 1 ? 1 : 0)}${unitaSensori[p.capability] ?? ''}`,
  };
}

const conDurata = (v: Voce, p: Parametri): Voce => ({ ...v, dettaglio: v.dettaglio + durata(p) });

const voceStato = (s: State | null, p: Parametri): Voce => ({
  icona: 'check',
  titolo: dispositivo(s, p.device_id)?.name ?? 'Dispositivo',
  dettaglio: p.value === true ? 'acceso' : p.value === false ? 'spento' : String(p.value),
});

export const nomiGesti: Record<string, string> = {
  pollice_su: 'pollice in su',
  pollice_giu: 'pollice in giù',
  mano_aperta: 'mano aperta',
  pugno: 'pugno',
  indice_su: 'indice in su',
  vittoria: 'segno di vittoria',
  ti_amo: 'segno “ti amo”',
};

/** Cosa può riconoscere la webcam dell'hub (trigger camera_detection). */
export const nomiRiconosciuti: Record<string, string> = { persona: 'una persona', mano: 'una mano', ...nomiGesti };

const nomiMeteo: Record<string, string> = {
  temperature_c: 'Temperatura fuori',
  humidity: 'Umidità fuori',
  wind_kmh: 'Vento',
  rain_percent: 'Probabilità di pioggia',
  uv_index: 'Indice UV',
  max_c: 'Massima di oggi',
  min_c: 'Minima di oggi',
};

export function voceTrigger(s: State | null, { type, params }: Block): Voce {
  const p: Parametri = params ?? {};
  const d = dispositivo(s, p.device_id);
  switch (type) {
    case 'sensor_value':
      return p.for_min
        ? conDurata(voceSensore(s, p, ['sotto', 'sopra']), p)
        : voceSensore(s, p, ['scende sotto', 'sale sopra']);
    case 'sensor_change': {
      const unita = unitaSensori[p.capability] ?? '';
      const dettaglio = `${p.direction === 'up' ? 'sale' : 'scende'} di ${numero(p.delta, p.delta % 1 ? 1 : 0)}${unita} in ${p.minutes} minuti`;
      return { ...voceSensore(s, { ...p, value: 0 }, ['', '']), dettaglio };
    }
    case 'device_state':
      return conDurata(voceStato(s, p), p);
    case 'time':
      return { icona: 'clock', titolo: 'Orario', dettaglio: `alle ${p.at}` };
    case 'motion':
      return { icona: 'motion', titolo: 'Movimento', dettaglio: d ? alLuogo(nomeLuogo(s, d)) : 'rilevato' };
    case 'gesture':
      return { icona: 'camera', titolo: 'Gesto', dettaglio: nomiGesti[String(p.gesture)] ?? String(p.gesture) };
    case 'camera_detection':
      return { icona: 'camera', titolo: 'La telecamera vede', dettaglio: nomiRiconosciuti[String(p.object)] ?? String(p.object) };
    case 'sun':
      return { icona: 'sun', titolo: 'Sole', dettaglio: p.event === 'sunrise' ? 'all’alba' : 'al tramonto' };
    case 'device_unreachable':
      return { icona: 'radio', titolo: d?.name ?? 'Un dispositivo', dettaglio: p.for_min ? `non risponde da ${p.for_min} minuti` : 'smette di rispondere' };
    case 'device_online':
      return { icona: 'radio', titolo: d?.name ?? 'Un dispositivo', dettaglio: 'torna in linea' };
    case 'waste':
      return { icona: 'recycle', titolo: 'Raccolta', dettaglio: `la sera prima, ${p.at}` };
    case 'calendar_event':
      return { icona: 'calendar', titolo: 'Impegno', dettaglio: p.contains || 'qualsiasi evento' };
    case 'telegram_message':
      return { icona: 'chat', titolo: 'Telegram', dettaglio: p.contains || 'qualsiasi messaggio' };
    default:
      return { icona: 'routine', titolo: 'Evento', dettaglio: type };
  }
}

/** "Alle 23:00", "Movimento all’ingresso": quando parte una routine, per l'elenco. */
export function quandoParte(s: State | null, trigger: Block[]): string {
  const testo = trigger
    .map((t) => {
      const { titolo, dettaglio } = voceTrigger(s, t);
      return ['time', 'sun', 'waste'].includes(t.type) ? dettaglio : `${titolo} ${dettaglio}`;
    })
    .join(' o ');
  return testo.charAt(0).toUpperCase() + testo.slice(1);
}

export function voceCondizione(s: State | null, { type, params }: Block): Voce {
  const p: Parametri = params ?? {};
  switch (type) {
    case 'time_range': {
      let dettaglio = 'tutto il giorno';
      if (p.after && p.before) dettaglio = `tra le ${p.after} e le ${p.before}`;
      else if (p.after) dettaglio = `dopo le ${p.after}`;
      else if (p.before) dettaglio = `prima delle ${p.before}`;
      return { icona: 'clock', titolo: 'Orario', dettaglio };
    }
    case 'device_state':
      return voceStato(s, p);
    case 'sensor_value':
      return voceSensore(s, p, ['sotto', 'sopra']);
    case 'presence':
      return { icona: 'motion', titolo: p.present ? 'Movimento recente' : 'Nessun movimento', dettaglio: `negli ultimi ${p.minutes} minuti` };
    case 'device_connected':
      return { icona: 'radio', titolo: dispositivo(s, p.device_id)?.name ?? 'Dispositivo', dettaglio: p.online === false ? 'non risponde' : 'in linea' };
    case 'daylight':
      return { icona: 'sun', titolo: 'Luce del giorno', dettaglio: p.is_day === false ? 'di notte' : 'di giorno' };
    case 'weather':
      return { icona: 'air', titolo: nomiMeteo[p.field] ?? 'Meteo', dettaglio: `${p.op === 'lt' ? 'sotto' : 'sopra'} ${numero(p.value, p.value % 1 ? 1 : 0)}` };
    default:
      return { icona: 'check', titolo: 'Condizione', dettaglio: type };
  }
}

/** Le azioni consecutive sullo stesso dispositivo diventano una voce sola. */
export function vociAzioni(s: State | null, azioni: Block[]): Array<Voce & { indici: number[] }> {
  const out: Array<Voce & { indici: number[] }> = [];
  for (let i = 0; i < azioni.length; i++) {
    const type = azioni[i].type;
    const p: Parametri = azioni[i].params ?? {};
    if (type !== 'device_command') {
      out.push({ ...voceAzione(type, p), indici: [i] });
      continue;
    }
    const indici = [i];
    while (azioni[i + 1]?.type === 'device_command' && azioni[i + 1].params?.device_id === p.device_id) indici.push(++i);
    out.push({ ...voceComandi(s, p.device_id, indici.map((k) => azioni[k].params as Parametri)), indici });
  }
  return out;
}

function voceComandi(s: State | null, id: unknown, comandi: Parametri[]): Voce {
  const d = dispositivo(s, id);
  const valore = (c: string) => comandi.find((x) => x.capability === c)?.value;
  const parti: string[] = [];
  if (valore('effect')) parti.push(descrizione(String(valore('effect')), valore('color') ?? d?.state.color));
  if (valore('switch') !== undefined) parti.push(valore('switch') ? 'Accesa' : 'Spenta');
  if (valore('brightness') !== undefined) parti.push(`${valore('brightness')}%`);
  return { icona: d?.kind === 'light' ? 'light' : 'settings', titolo: d?.name ?? 'Dispositivo', dettaglio: parti.join(', ') };
}

function voceAzione(type: string, p: Parametri): Voce {
  switch (type) {
    case 'music':
      return {
        icona: 'music',
        titolo: 'Musica',
        dettaglio: p.action === 'pause' ? 'Metti in pausa' : p.name ? `Playlist ${p.name}` : 'Riprendi la riproduzione',
      };
    case 'notify':
      return { icona: 'bell', titolo: 'Avviso', dettaglio: p.text };
    case 'telegram':
      return { icona: 'chat', titolo: p.video ? 'Telegram, con video' : p.photo ? 'Telegram, con foto' : 'Telegram', dettaglio: p.text };
    case 'record':
      return { icona: 'camera', titolo: 'Registrazione', dettaglio: `${p.seconds} secondi` };
    case 'wait':
      return { icona: 'clock', titolo: 'Attesa', dettaglio: `${p.seconds} secondi` };
    default:
      return { icona: 'routine', titolo: 'Azione', dettaglio: p.command ?? type };
  }
}
