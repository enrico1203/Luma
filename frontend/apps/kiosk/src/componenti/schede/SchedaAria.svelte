<script lang="ts">
  // Aria fuori: indice UV, umidità, vento e pollini, dal connettore meteo.
  import type { CardSize, WeatherData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { maiuscola, numero } from '../../lib/formato';
  import { livelloPolline, livelloUv } from '../../lib/widget';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const w = $derived(luma.stato?.connectors?.weather?.data as WeatherData | undefined);
  const uv = $derived(w?.uv_index ?? null);
  const polline = $derived([...(w?.pollen ?? [])].sort((a, b) => b.grains_m3 - a.grains_m3)[0]);
  // l'anello dell'UV si riempie fino a 11 (estremo)
  const riempito = $derived(Math.min(1, (uv ?? 0) / 11));
  const C = 2 * Math.PI * 34;
</script>

<div class="aria {misura}">
  <Etichetta icona="air" testo="Aria fuori" />
  {#if !w}
    <p class="vuoto">Serve il meteo</p>
  {:else}
    <div class="corpo">
      {#if uv !== null}
        <div class="uv">
          <svg width="80" height="80" viewBox="0 0 80 80" aria-hidden="true">
            <circle cx="40" cy="40" r="34" class="fondo" />
            <circle cx="40" cy="40" r="34" class="pieno" stroke-dasharray="{riempito * C} {C}" />
          </svg>
          <div class="uv-valore">
            <span class="n">{numero(uv)}</span>
            <span class="l">UV</span>
          </div>
        </div>
      {/if}
      {#if misura !== 'small'}
        <ul>
          {#if uv !== null}<li><span>Sole</span><b>{maiuscola(livelloUv(uv))}</b></li>{/if}
          {#if w.humidity !== undefined}<li><span>Umidità</span><b>{numero(w.humidity)}%</b></li>{/if}
          {#if w.wind_kmh !== undefined}<li><span>Vento</span><b>{numero(w.wind_kmh)} km/h</b></li>{/if}
          {#if misura === 'large'}
            <li>
              <span>Pollini</span>
              <b>{polline ? `${maiuscola(polline.name)}, ${livelloPolline(polline.grains_m3)}` : 'Pochi'}</b>
            </li>
          {/if}
        </ul>
      {:else if uv !== null}
        <div class="breve">Sole {livelloUv(uv)}</div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .aria {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .small {
    padding: 12px 20px;
  }
  .small :global(.etichetta) {
    display: none;
  }
  .corpo {
    display: flex;
    align-items: center;
    gap: 20px;
  }
  .medium .corpo {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }
  .medium .uv {
    position: absolute;
    right: 16px;
    top: 14px;
    transform: scale(0.8);
    transform-origin: 100% 0;
  }
  .small .uv {
    transform: scale(0.95);
  }
  .uv {
    position: relative;
    width: 80px;
    height: 80px;
    flex: none;
  }
  svg {
    transform: rotate(-90deg);
  }
  .fondo {
    fill: none;
    stroke: var(--luma-alpha-text-10);
    stroke-width: 8;
  }
  .pieno {
    fill: none;
    stroke: var(--luma-accent);
    stroke-width: 8;
    stroke-linecap: round;
  }
  .uv-valore {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    line-height: 1;
  }
  .n {
    font-size: 24px;
    font-weight: 800;
  }
  .l {
    font-size: 11px;
    font-weight: 700;
    color: var(--luma-alpha-text-60);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex: 1;
  }
  li {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 14px;
  }
  li span {
    color: var(--luma-alpha-text-70);
    font-weight: 500;
  }
  li b {
    font-weight: 700;
    text-align: right;
  }
  .breve {
    font-size: 16px;
    font-weight: 700;
  }
  .vuoto {
    font-size: 16px;
    color: var(--luma-alpha-text-70);
  }
</style>
