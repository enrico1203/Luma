<script lang="ts">
  // Schermo a riposo: ora grande e temperatura, su fondo scuro. Un tocco
  // qualsiasi riporta all'interfaccia. Entra e esce solo con opacity.
  import Livello from '../componenti/Livello.svelte';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import type { WeatherData } from '@luma/api-client';

  interface Props {
    aperto: boolean;
    onsveglia: () => void;
  }
  let { aperto, onsveglia }: Props = $props();

  const ora = $derived(orologio.adesso.toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' }));
  const data = $derived(orologio.adesso.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' }));
  const meteo = $derived(luma.stato?.connectors?.weather?.data as WeatherData | undefined);
</script>

<Livello {aperto} etichetta="Schermo a riposo" scuro z={80}>
  <button class="riposo" onpointerdown={onsveglia} aria-label="Riattiva lo schermo">
    <span class="ora">{ora}</span>
    <span class="data">{data}</span>
    {#if meteo}
      <span class="meteo">{Math.round(meteo.temperature_c)}° · {meteo.condition}</span>
    {/if}
  </button>
</Livello>

<style>
  .riposo {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    background: var(--luma-bg);
    color: var(--luma-text);
    border: 0;
    font: inherit;
  }
  .ora {
    font-size: 132px;
    font-weight: 800;
    letter-spacing: -0.03em;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
  .data {
    font-size: 22px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
    text-transform: capitalize;
  }
  .meteo {
    margin-top: 12px;
    font-size: 18px;
    font-weight: 500;
    color: var(--luma-alpha-text-55);
  }
</style>
