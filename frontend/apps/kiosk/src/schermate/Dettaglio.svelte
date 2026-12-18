<script lang="ts">
  // Vista a pieno schermo per le schede che non hanno una schermata propria:
  // calendario, raccolta, pacchi, meteo, notizie, notifiche, sveglie e nodi.
  // Mostra un elenco.
  import { Pulsante } from '@luma/ui';
  import type { NewsData, ParcelsData, S, WasteData, WeatherData } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { gradi, maiuscola, ora, quando } from '../lib/formato';
  import { impegni } from '../lib/impegni';
  import { orologio } from '../lib/orologio.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  interface Riga {
    titolo: string;
    dettaglio: string;
  }

  const giorno = (d: string | Date) =>
    new Date(d).toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' });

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
          righe: impegni(luma.stato).map((e) => ({
            titolo: e.titolo,
            dettaglio: e.tuttoIlGiorno ? giorno(e.inizio) : `${giorno(e.inizio)}, ${ora(e.inizio)}`,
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
            titolo: p.label || p.carrier || 'Pacco',
            dettaglio: p.eta ? `${statoPacco[p.status]}, previsto ${giorno(p.eta)}` : statoPacco[p.status],
          })),
        };
      case 'weather': {
        const m = dati<WeatherData>('weather');
        if (!m) return { titolo: 'Meteo', righe: [] };
        return {
          titolo: `Meteo, ${m.place}`,
          righe: [
            { titolo: `Adesso ${gradi(m.temperature_c)}`, dettaglio: m.condition },
            ...(m.days ?? []).map((g) => ({
              titolo: maiuscola(giorno(g.date)),
              dettaglio: `${g.condition}, da ${gradi(g.min_c, 0)} a ${gradi(g.max_c, 0)}, pioggia ${g.rain_percent ?? 0}%`,
            })),
          ],
        };
      }
      case 'news':
        return {
          titolo: 'Notizie',
          righe: (dati<NewsData>('news')?.items ?? []).map((n) => ({
            titolo: n.title,
            dettaglio: n.published_at ? `${n.source}, ${quando(orologio.adesso, new Date(n.published_at))}` : n.source,
          })),
        };
      case 'notifications':
        return {
          titolo: 'Notifiche',
          righe: notifiche.map((n) => ({
            titolo: n.title ? `${n.title}: ${n.text}` : n.text,
            dettaglio: quando(orologio.adesso, new Date(n.ts)),
          })),
        };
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

  // Elenco vuoto: dice se manca il collegamento o se semplicemente non c'è niente.
  const connettori: Record<string, string> = {
    weather: 'Meteo',
    news: 'Notizie',
    waste: 'Raccolta differenziata',
    parcels: 'Pacchi',
  };
  const vuoto = $derived.by(() => {
    const tipo = nav.riferimento?.tipo ?? '';
    const nome = connettori[tipo];
    if (nome && !luma.stato?.connectors?.[tipo]) {
      return `${nome} non è collegato. Si aggiunge dalla console, in Connettori.`;
    }
    return 'Niente da mostrare.';
  });

  // Le notifiche si leggono dall'API: nello stato passa solo l'avviso di quelle nuove.
  let notifiche = $state<S<'NotificationOut'>[]>([]);
  const sonoNotifiche = $derived(nav.riferimento?.tipo === 'notifications');
  $effect(() => {
    void luma.nonLette;
    if (attiva && sonoNotifiche) void leggiNotifiche();
  });
  async function leggiNotifiche() {
    try {
      notifiche = (await luma.client.notifications.list()).items;
      if (notifiche.some((n) => !n.read)) await luma.client.notifications.markRead();
    } catch {
      luma.avviso('Notifiche non disponibili', 'errore');
    }
  }
  async function cancellaNotifiche() {
    try {
      await luma.client.notifications.clear();
      notifiche = [];
    } catch {
      luma.avviso('Notifiche non cancellate', 'errore');
    }
  }
</script>

<section class="dettaglio" aria-hidden={!attiva} inert={!attiva}>
  <div class="testata">
    <h1 class="luma-titolo">{vista.titolo}</h1>
    {#if sonoNotifiche && notifiche.length}<Pulsante onclick={cancellaNotifiche}>Cancella tutte</Pulsante>{/if}
  </div>
  {#if vista.righe.length === 0}
    <p class="vuoto">{vuoto}</p>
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
  .testata {
    display: flex;
    justify-content: space-between;
    align-items: center;
    min-height: 48px;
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
    padding: 12px var(--luma-pad-scheda);
    border-radius: var(--luma-raggio-scheda);
    background: var(--luma-surface);
  }
  strong {
    font-size: 18px;
    font-weight: 700;
  }
  li span {
    text-align: right;
    flex: none;
    max-width: 50%;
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
