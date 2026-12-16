<script lang="ts">
  // Vista a pieno schermo per le schede che non hanno una schermata propria:
  // calendario, raccolta, pacchi, meteo, sveglie e nodi. Mostra un elenco.
  import type { CalendarData, ParcelsData, WasteData, WeatherData } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  interface Riga {
    titolo: string;
    dettaglio: string;
  }

  const giorno = (iso: string) =>
    new Date(iso).toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' });
  const ora = (iso: string) => new Date(iso).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });

  const statoPacco = {
    in_transito: 'In viaggio',
    in_consegna: 'In consegna oggi',
    consegnato: 'Consegnato',
    problema: 'Problema con la consegna',
  };

  function dati<T>(id: string): T | undefined {
    return luma.stato?.connectors?.[id]?.data as T | undefined;
  }

  const vista = $derived.by((): { titolo: string; righe: Riga[] } => {
    switch (nav.riferimento?.tipo) {
      case 'calendar':
        return {
          titolo: 'Calendario',
          righe: (dati<CalendarData>('calendar')?.events ?? []).map((e) => ({
            titolo: e.title,
            dettaglio: `${giorno(e.start)}, ${ora(e.start)}`,
          })),
        };
      case 'waste':
        return {
          titolo: 'Raccolta differenziata',
          righe: (dati<WasteData>('waste')?.next ?? []).map((r) => ({
            titolo: r.types.join(', '),
            dettaglio: giorno(r.date),
          })),
        };
      case 'parcels':
        return {
          titolo: 'Pacchi',
          righe: (dati<ParcelsData>('parcels')?.items ?? []).map((p) => ({
            titolo: p.label ?? p.carrier ?? 'Pacco',
            dettaglio: statoPacco[p.status],
          })),
        };
      case 'weather': {
        const m = dati<WeatherData>('weather');
        return {
          titolo: 'Meteo',
          righe: m ? [{ titolo: `${Math.round(m.temperature_c)}° · ${m.condition}`, dettaglio: m.place }] : [],
        };
      }
      case 'alarm':
        return {
          titolo: 'Sveglie',
          righe: Object.values(luma.stato?.alarms?.items ?? {}).map((a) => ({
            titolo: a.time,
            dettaglio: `${a.label || 'Sveglia'}${a.enabled ? '' : ' · disattivata'}`,
          })),
        };
      case 'nodes':
        return {
          titolo: 'Nodi',
          righe: Object.values(luma.stato?.nodes ?? {}).map((n) => ({
            titolo: n.name,
            dettaglio: n.online ? (n.uplink === 'lora' ? 'In linea, via LoRa' : 'In linea') : 'Non raggiungibile',
          })),
        };
      default:
        return { titolo: 'Dettaglio', righe: [] };
    }
  });
</script>

<section class="dettaglio" aria-hidden={!attiva} inert={!attiva}>
  <h1 class="luma-titolo">{vista.titolo}</h1>
  {#if vista.righe.length === 0}
    <p class="vuoto">Niente da mostrare.</p>
  {:else}
    <ul>
      {#each vista.righe as riga, i (i)}
        <li>
          <strong>{riga.titolo}</strong>
          <span>{riga.dettaglio}</span>
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .dettaglio {
    position: absolute;
    inset: 0;
    padding: 24px 32px;
    overflow-y: auto;
  }
  ul {
    list-style: none;
    margin: 20px 0 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  li {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    min-height: 64px;
    padding: 0 var(--luma-pad-scheda);
    border-radius: var(--luma-raggio-scheda);
    background: var(--luma-surface);
  }
  strong {
    font-size: 18px;
    font-weight: 700;
  }
  span,
  .vuoto {
    font-size: 15px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  span::first-letter {
    text-transform: uppercase;
  }
</style>
