<script lang="ts">
  // Meteo di adesso con il cielo animato. Di notte, se è sereno, compare la luna.
  import type { CardSize, WeatherData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { gradi, maiuscola } from '../../lib/formato';
  import { cielo, eNotte } from '../../lib/widget';
  import ScenaMeteo from '../widget/ScenaMeteo.svelte';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
    attiva: boolean;
  }
  let { misura, attiva }: Props = $props();

  const conn = $derived(luma.stato?.connectors?.weather);
  const w = $derived(conn?.data as WeatherData | undefined);
  const oggi = $derived(w?.days?.[0]);
  const scena = $derived(w ? cielo(w.condition, eNotte(orologio.adesso, w.sunrise, w.sunset)) : 'nuvoloso');
  const lato = $derived(misura === 'large' ? 170 : misura === 'medium' ? 104 : 72);
</script>

<div class="meteo {misura}">
  {#if !w}
    <Etichetta icona="sun" testo="Meteo" />
    <p class="vuoto">{conn?.status === 'error' ? 'Non disponibile' : 'In arrivo'}</p>
  {:else}
    <div class="scena"><ScenaMeteo cielo={scena} {lato} animato={attiva} /></div>
    {#if misura !== 'small'}<Etichetta icona="sun" testo={w.place || 'Meteo'} />{/if}
    <div class="dati">
      <div class="temp">{gradi(w.temperature_c, 0)}</div>
      <div class="cond">{maiuscola(w.condition)}</div>
      {#if oggi && misura !== 'small'}
        <div class="nota">
          Min {gradi(oggi.min_c, 0)} · Max {gradi(oggi.max_c, 0)}{#if misura === 'large' && oggi.rain_percent !== null}
            · Pioggia {oggi.rain_percent}%{/if}
        </div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .meteo {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .scena {
    position: absolute;
    right: 14px;
    top: 14px;
  }
  .large .scena {
    right: 24px;
    top: 30px;
  }
  .small .scena {
    right: 10px;
    top: 18px;
  }
  .small {
    justify-content: center;
  }
  .dati {
    position: relative;
  }
  .temp {
    font-size: 56px;
    font-weight: 800;
    line-height: 60px;
    letter-spacing: -1px;
  }
  .large .temp {
    font-size: 72px;
    line-height: 76px;
  }
  .small .temp {
    font-size: 34px;
    line-height: 38px;
  }
  .cond {
    font-size: 16px;
    font-weight: 600;
  }
  .small .cond {
    font-size: 14px;
    max-width: 120px;
  }
  .nota {
    margin-top: 2px;
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
  .vuoto {
    font-size: 16px;
    color: var(--luma-alpha-text-70);
  }
</style>
