<script lang="ts" module>
  export interface Segmento {
    id: string;
    label: string;
  }
</script>

<script lang="ts">
  // Selettore a segmenti (24 ore / 7 giorni, Da un sensore / Da un obiettivo).
  // La pillola bianca scorre con transform; le misure si leggono una volta sola.
  import { onDestroy } from 'svelte';
  import { Springs, presets } from '@luma/motion';

  interface Props {
    segmenti: Segmento[];
    valore: string;
    onchange: (id: string) => void;
    label: string;
  }
  let { segmenti, valore, onchange, label }: Props = $props();

  let bottoni: HTMLButtonElement[] = $state([]);
  let pillola: HTMLDivElement;
  let misure: Array<{ x: number; w: number }> = [];
  let pronto = false;

  const molla = new Springs({ x: 0, w: 0 }, (v) => {
    if (pillola) pillola.style.transform = `translate3d(${v.x.toFixed(2)}px,0,0) scaleX(${(v.w / 100).toFixed(4)})`;
  }, presets.rapida);

  function misura() {
    misure = bottoni.filter(Boolean).map((b) => ({ x: b.offsetLeft, w: b.offsetWidth }));
  }

  $effect(() => {
    const i = segmenti.findIndex((s) => s.id === valore);
    misura();
    const m = misure[i];
    if (!m) return;
    if (!pronto) {
      molla.set({ x: m.x, w: m.w });
      pronto = true;
    } else molla.to({ x: m.x, w: m.w });
  });

  onDestroy(() => molla.destroy());
</script>

<div class="segmenti" role="radiogroup" aria-label={label}>
  <div class="pillola" bind:this={pillola} aria-hidden="true"></div>
  {#each segmenti as s, i (s.id)}
    <button
      type="button"
      bind:this={bottoni[i]}
      class="segmento"
      class:scelto={s.id === valore}
      role="radio"
      aria-checked={s.id === valore}
      onclick={() => onchange(s.id)}
    >
      {s.label}
    </button>
  {/each}
</div>

<style>
  .segmenti {
    position: relative;
    display: inline-flex;
    gap: 4px;
    padding: 4px;
    border-radius: 24px;
    background: var(--luma-surface-3);
    flex: none;
  }
  .pillola {
    position: absolute;
    left: 0;
    top: 4px;
    width: 100px;
    height: 38px;
    border-radius: 20px;
    background: var(--luma-surface);
    transform-origin: 0 50%;
    will-change: transform;
  }
  /* il raggio scalato in orizzontale si deforma poco: le pillole sono larghe ~90-130 px */
  .segmento {
    position: relative;
    height: 38px;
    padding: 10px 20px;
    border-radius: 20px;
    font-size: 14px;
    font-weight: 600;
    line-height: 18px;
    color: var(--luma-alpha-text-70);
    white-space: nowrap;
    transition: color 150ms ease-out;
  }
  .segmento.scelto {
    color: var(--luma-text);
  }
</style>
