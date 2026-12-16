<script lang="ts">
  // Schede di servizio: raccolta, pacchi, meteo, sveglia, routine, nodi.
  import { Icon, type NomeIcona } from '@luma/ui';
  import type { CardKind, CardSize, NewsData, ParcelsData, WasteData, WeatherData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { giornoRelativo, maiuscola, plurale, gradi } from '../../lib/formato';

  interface Props {
    tipo: CardKind;
    misura: CardSize;
  }
  let { tipo, misura }: Props = $props();

  const nomiRifiuti: Record<string, string> = {
    plastica: 'Plastica',
    carta: 'Carta',
    vetro: 'Vetro',
    umido: 'Umido',
    secco: 'Secco',
    indifferenziata: 'Secco',
    verde: 'Verde',
  };

  const info = $derived.by((): { icona: NomeIcona; etichetta: string; valore: string; nota?: string } => {
    const s = luma.stato;
    const adesso = orologio.adesso;
    const conn = s?.connectors;
    switch (tipo) {
      case 'waste': {
        const d = conn?.waste?.data as WasteData | undefined;
        const n = d?.next?.[0];
        if (conn?.waste?.status === 'error') return { icona: 'recycle', etichetta: 'Raccolta', valore: 'Non disponibile' };
        if (!n) return { icona: 'recycle', etichetta: 'Raccolta', valore: 'Nessuna raccolta' };
        const tipi = n.types.map((t) => nomiRifiuti[t] ?? maiuscola(t)).join(' e ');
        return { icona: 'recycle', etichetta: 'Raccolta', valore: `${tipi}, ${giornoRelativo(adesso, new Date(n.date + 'T12:00:00'))}` };
      }
      case 'parcels': {
        const d = conn?.parcels?.data as ParcelsData | undefined;
        const attivi = (d?.items ?? []).filter((p) => p.status !== 'consegnato');
        if (!attivi.length) return { icona: 'package', etichetta: 'Pacchi', valore: 'Nessun pacco in arrivo' };
        const primo = attivi.find((p) => p.eta) ?? attivi[0];
        const quando = primo.eta ? ` ${giornoRelativo(adesso, new Date(primo.eta + 'T12:00:00'))}` : '';
        return { icona: 'package', etichetta: 'Pacchi', valore: `${attivi.length} in arrivo${attivi.length === 1 ? quando : ''}` };
      }
      case 'weather': {
        const w = conn?.weather?.data as WeatherData | undefined;
        if (!w) return { icona: 'sun', etichetta: 'Meteo', valore: 'Non disponibile' };
        return { icona: 'sun', etichetta: w.place, valore: gradi(w.temperature_c, 0), nota: maiuscola(w.condition) };
      }
      case 'news': {
        const n = (conn?.news?.data as NewsData | undefined)?.items[0];
        return { icona: 'radio', etichetta: n?.source ?? 'Notizie', valore: n?.title ?? 'Nessuna notizia' };
      }
      case 'alarm': {
        const sveglie = Object.values(s?.alarms?.items ?? {}).filter((a) => a.enabled).sort((a, b) => a.time.localeCompare(b.time));
        if (!sveglie.length) return { icona: 'clock', etichetta: 'Sveglia', valore: 'Nessuna sveglia' };
        return { icona: 'clock', etichetta: 'Sveglia', valore: `Alle ${sveglie[0].time}`, nota: sveglie[0].label };
      }
      case 'routines': {
        const n = Object.values(s?.routines ?? {}).filter((r) => r.enabled).length;
        return { icona: 'routine', etichetta: 'Routine', valore: plurale(n, 'attiva', 'attive') };
      }
      case 'nodes': {
        const nodi = Object.values(s?.nodes ?? {});
        const off = nodi.filter((n) => !n.online);
        return {
          icona: 'radio',
          etichetta: 'Nodi',
          valore: off.length ? `${off.length} non ${off.length === 1 ? 'risponde' : 'rispondono'}` : `${nodi.length} in linea`,
          nota: nodi.map((n) => n.name).join(', '),
        };
      }
      default:
        return { icona: 'home', etichetta: 'Scheda', valore: '' };
    }
  });
</script>

<div class="info {misura}">
  <div class="etichetta">
    <span class="ic"><Icon name={info.icona} size={18} /></span>
    <span>{info.etichetta}</span>
  </div>
  <div>
    <div class="valore" class:titolo={tipo === 'news'}>{info.valore}</div>
    {#if info.nota && misura !== 'small'}<div class="nota">{info.nota}</div>{/if}
  </div>
</div>

<style>
  .info {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .etichetta {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
    line-height: 18px;
    color: var(--luma-alpha-text-70);
  }
  .ic {
    color: var(--luma-accent);
  }
  .valore {
    font-size: 18px;
    font-weight: 700;
    line-height: 23px;
  }
  .large .valore,
  .medium .valore {
    font-size: 22px;
    line-height: 28px;
  }
  .valore.titolo {
    font-size: 16px;
    line-height: 21px;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 5;
    line-clamp: 5;
    overflow: hidden;
  }
  .small .titolo {
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }
  .nota {
    margin-top: 4px;
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
</style>
