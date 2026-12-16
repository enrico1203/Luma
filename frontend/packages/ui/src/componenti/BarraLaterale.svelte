<script lang="ts" module>
  import type { NomeIcona } from './Icon.svelte';
  export interface VoceBarra {
    id: string;
    icona: NomeIcona;
    label: string;
    /** voce in fondo alla barra (impostazioni) */
    inFondo?: boolean;
  }
</script>

<script lang="ts">
  // Barra laterale da 84 px con voci da 52×52. La voce attiva ha sfondo
  // alpha/accent-18 e icona accent; lo sfondo scorre con una molla.
  import { onDestroy, untrack } from 'svelte';
  import { Springs, presets } from '@luma/motion';
  import Icon from './Icon.svelte';

  interface Props {
    voci: VoceBarra[];
    attiva: string | null;
    onselect: (id: string) => void;
  }
  let { voci, attiva, onselect }: Props = $props();

  const alto = $derived(voci.filter((v) => !v.inFondo));
  const basso = $derived(voci.filter((v) => v.inFondo));
  const PRIMA = 79;
  const PASSO = 62;
  const FONDO = 526;

  function yDi(id: string | null): number | null {
    const i = alto.findIndex((v) => v.id === id);
    if (i >= 0) return PRIMA + i * PASSO;
    const j = basso.findIndex((v) => v.id === id);
    if (j >= 0) return FONDO - (basso.length - 1 - j) * PASSO;
    return null;
  }

  let evidenza: HTMLDivElement;
  let visibile = false;
  const molla = new Springs({ y: untrack(() => yDi(attiva) ?? PRIMA) }, (v) => {
    if (evidenza) evidenza.style.transform = `translate3d(0,${v.y.toFixed(2)}px,0)`;
  }, presets.standard);

  $effect(() => {
    const y = yDi(attiva);
    if (y === null) {
      visibile = false;
      if (evidenza) evidenza.style.opacity = '0';
      return;
    }
    if (!visibile) {
      molla.set({ y });
      visibile = true;
      if (evidenza) evidenza.style.opacity = '1';
    } else molla.to({ y });
  });

  onDestroy(() => molla.destroy());
</script>

<nav class="barra" aria-label="Sezioni">
  <div class="marchio" aria-label="LUMA">LUMA</div>
  <div class="evidenza" bind:this={evidenza} aria-hidden="true"></div>
  {#each alto as v, i (v.id)}
    <button
      type="button"
      class="voce"
      class:attiva={v.id === attiva}
      style="top:{PRIMA + i * PASSO}px"
      aria-label={v.label}
      aria-current={v.id === attiva ? 'page' : undefined}
      onclick={() => onselect(v.id)}
    >
      <Icon name={v.icona} />
    </button>
  {/each}
  {#each basso as v, j (v.id)}
    <button
      type="button"
      class="voce"
      class:attiva={v.id === attiva}
      style="top:{FONDO - (basso.length - 1 - j) * PASSO}px"
      aria-label={v.label}
      aria-current={v.id === attiva ? 'page' : undefined}
      onclick={() => onselect(v.id)}
    >
      <Icon name={v.icona} />
    </button>
  {/each}
</nav>

<style>
  .barra {
    position: relative;
    width: 84px;
    height: 100%;
    flex: none;
    background: var(--luma-alpha-surface-70);
  }
  .marchio {
    position: absolute;
    top: 22px;
    left: 0;
    right: 0;
    text-align: center;
    font-family: var(--luma-font-marchio);
    font-size: 16px;
    line-height: 19px;
    letter-spacing: 0.06em;
    color: var(--luma-accent);
  }
  .evidenza {
    position: absolute;
    left: 16px;
    top: 0;
    width: 52px;
    height: 52px;
    border-radius: 16px;
    background: var(--luma-alpha-accent-18);
    will-change: transform;
    transition: opacity 150ms ease-out;
  }
  .voce {
    position: absolute;
    left: 16px;
    width: 52px;
    height: 52px;
    border-radius: 16px;
    display: grid;
    place-items: center;
    color: var(--luma-alpha-text-70);
    transition: color 150ms ease-out;
  }
  .voce.attiva {
    color: var(--luma-accent);
  }
  .voce:active {
    transform: scale(0.94);
  }
</style>
