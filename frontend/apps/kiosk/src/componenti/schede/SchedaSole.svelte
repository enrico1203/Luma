<script lang="ts">
  // Arco del sole tra alba e tramonto di oggi, con il sole dove si trova adesso.
  import type { CardSize, WeatherData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { ora } from '../../lib/formato';
  import { arcoSole, durata } from '../../lib/widget';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const w = $derived(luma.stato?.connectors?.weather?.data as WeatherData | undefined);
  const alba = $derived(w?.sunrise ? new Date(w.sunrise) : null);
  const tramonto = $derived(w?.sunset ? new Date(w.sunset) : null);
  const t = $derived(alba && tramonto ? arcoSole(orologio.adesso, alba, tramonto) : null);
  const giorno = $derived(t !== null && t >= 0 && t <= 1);

  // arco: semiellisse larga L e alta H, il sole segue lo stesso percorso
  const L = $derived(misura === 'large' ? 220 : 170);
  const H = $derived(misura === 'large' ? 110 : 80);
  const sole = $derived.by(() => {
    const p = Math.min(1, Math.max(0, t ?? 0));
    const a = Math.PI * (1 - p);
    return { x: L / 2 + (Math.cos(a) * L) / 2, y: H - Math.sin(a) * H };
  });

  const frase = $derived.by(() => {
    if (!alba || !tramonto || t === null) return '';
    if (t < 0) return `Alba tra ${durata(alba.getTime() - orologio.adesso.getTime())}`;
    if (t > 1) return `Tramontato alle ${ora(tramonto)}`;
    return `Ancora ${durata(tramonto.getTime() - orologio.adesso.getTime())} di luce`;
  });
</script>

<div class="sole {misura}">
  <Etichetta icona="sun" testo="Sole" />
  {#if !alba || !tramonto}
    <p class="vuoto">Serve il meteo</p>
  {:else if misura === 'small'}
    <div class="frase">{frase}</div>
    <div class="orari">{ora(alba)} – {ora(tramonto)}</div>
  {:else}
    <div class="arco" style="width:{L}px;height:{H + 12}px">
      <svg width={L} height={H + 2} viewBox="-2 -2 {L + 4} {H + 4}" aria-hidden="true">
        <path d="M 0 {H} A {L / 2} {H} 0 0 1 {L} {H}" class="percorso" />
        <line x1="-2" y1={H} x2={L + 2} y2={H} class="orizzonte" />
      </svg>
      <span class="astro" class:notte={!giorno} style="transform:translate({sole.x - 11}px,{sole.y - 11}px)"></span>
    </div>
    <div class="piede">
      <div><span class="et">Alba</span>{ora(alba)}</div>
      <div class="frase">{frase}</div>
      <div class="dx"><span class="et">Tramonto</span>{ora(tramonto)}</div>
    </div>
  {/if}
</div>

<style>
  .sole {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .arco {
    position: relative;
    align-self: center;
  }
  svg {
    display: block;
    overflow: visible;
  }
  .percorso {
    fill: none;
    stroke: var(--luma-alpha-text-14);
    stroke-width: 3;
    stroke-dasharray: 2 7;
    stroke-linecap: round;
  }
  .orizzonte {
    stroke: var(--luma-alpha-text-14);
    stroke-width: 2;
  }
  .astro {
    position: absolute;
    left: 0;
    top: 0;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: var(--luma-accent-yellow);
    box-shadow: 0 0 0 6px var(--luma-alpha-accent-yellow-10);
  }
  .astro.notte {
    opacity: 0.35;
  }
  .piede {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 8px;
    font-size: 16px;
    font-weight: 700;
  }
  .piede .frase {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
    text-align: center;
  }
  .medium .piede .frase {
    display: none;
  }
  .et {
    display: block;
    font-size: 12px;
    font-weight: 600;
    color: var(--luma-alpha-text-60);
  }
  .dx {
    text-align: right;
  }
  .small .frase {
    font-size: 17px;
    font-weight: 700;
  }
  .orari {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-alpha-text-60);
  }
  .vuoto {
    font-size: 16px;
    color: var(--luma-alpha-text-70);
  }
</style>
