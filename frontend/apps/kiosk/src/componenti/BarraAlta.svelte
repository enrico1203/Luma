<script lang="ts">
  // Barra in alto: chip della schermata a sinistra, meteo, rete e ora a destra,
  // con i pulsanti per Luma Agent e per le notifiche.
  import type { Snippet } from 'svelte';
  import { Icon } from '@luma/ui';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { ora } from '../lib/formato';
  import type { WeatherData } from '@luma/api-client';

  interface Props {
    sinistra?: Snippet;
    destra?: Snippet;
    onrete?: () => void;
    onagente?: () => void;
    onnotifiche?: () => void;
  }
  let { sinistra, destra, onrete, onagente, onnotifiche }: Props = $props();

  const meteo = $derived(luma.stato?.connectors?.weather);
  const datiMeteo = $derived(meteo?.status === 'ok' ? (meteo.data as WeatherData | undefined) : undefined);
  const rete = $derived(luma.stato?.system?.network);
  const scollegato = $derived(luma.connessione === 'reconnecting' || luma.connessione === 'connecting');
  const statoRete = $derived.by(() => {
    if (!rete) return { testo: 'Rete', avviso: false };
    if (rete.state === 'no_link') return { testo: 'Nessuna rete', avviso: true };
    if (rete.state === 'no_internet') return { testo: 'Senza internet', avviso: true };
    return { testo: rete.primary === 'ethernet' ? 'Cavo collegato' : `WiFi ${rete.wifi?.ssid ?? ''}`.trim(), avviso: false };
  });
</script>

<header class="barra-alta">
  <div class="sinistra">
    {@render sinistra?.()}
  </div>
  <div class="destra">
    {@render destra?.()}
    {#if scollegato && luma.stato}
      <span class="hub" role="status">Hub non raggiungibile</span>
    {/if}
    {#if datiMeteo}
      <span class="meteo">
        <span class="sole"><Icon name="sun" size={16} /></span>
        <span>{Math.round(datiMeteo.temperature_c)}° {datiMeteo.place}</span>
      </span>
    {/if}
    {#if luma.stato?.system?.agent?.enabled}
      <button type="button" class="icona" aria-label="Luma Agent" onclick={onagente}><Icon name="chat" size={16} /></button>
    {/if}
    <button
      type="button"
      class="icona"
      aria-label={luma.nonLette ? `Notifiche, ${luma.nonLette} da leggere` : 'Notifiche'}
      onclick={onnotifiche}
    >
      <Icon name="bell" size={16} />
      {#if luma.nonLette}<span class="puntino" aria-hidden="true"></span>{/if}
    </button>
    <button
      type="button"
      class="icona"
      class:avviso={statoRete.avviso}
      aria-label={statoRete.testo}
      onclick={onrete}
    >
      <Icon name="wifi" size={16} />
      {#if statoRete.avviso}<span class="puntino" aria-hidden="true"></span>{/if}
    </button>
    <time class="ora" datetime={orologio.adesso.toISOString()}>{ora(orologio.adesso)}</time>
  </div>
</header>

<style>
  .barra-alta {
    position: absolute;
    left: 36px;
    right: 36px;
    top: 24px;
    height: 32px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    z-index: 20;
  }
  .sinistra,
  .destra {
    display: flex;
    align-items: center;
  }
  .sinistra {
    gap: 10px;
  }
  .destra {
    gap: 18px;
  }
  .meteo {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 500;
    line-height: 16px;
    color: var(--luma-alpha-text-70);
  }
  .sole {
    color: var(--luma-accent-yellow);
  }
  .icona {
    position: relative;
    color: var(--luma-text);
    width: 16px;
    height: 16px;
  }
  .icona::after {
    content: '';
    position: absolute;
    inset: -14px -9px;
  }
  .icona.avviso {
    color: var(--luma-alpha-text-40);
  }
  .puntino {
    position: absolute;
    right: -4px;
    top: -3px;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--luma-accent-red);
  }
  .ora {
    font-size: 15px;
    font-weight: 700;
    line-height: 19px;
    font-variant-numeric: tabular-nums;
    min-width: 40px;
    text-align: right;
  }
  .hub {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-accent-red);
  }
</style>
