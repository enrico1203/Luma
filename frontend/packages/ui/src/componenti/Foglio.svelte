<script lang="ts">
  // Foglio che sale dal basso: coda, dispositivi, scelta di condizioni e azioni.
  // Si chiude toccando fuori o trascinandolo verso il basso. Resta montato.
  import type { Snippet } from 'svelte';
  import { onDestroy, untrack } from 'svelte';
  import { Springs, presets, gesture, rubberband, type DragState } from '@luma/motion';

  interface Props {
    aperto: boolean;
    titolo: string;
    onchiudi: () => void;
    children: Snippet;
    azioni?: Snippet;
    altezza?: number;
  }
  let { aperto, titolo, onchiudi, children, azioni, altezza = 420 }: Props = $props();

  let pannello: HTMLDivElement;
  let velo: HTMLButtonElement;
  let radice: HTMLDivElement;
  let visibile = $state(false);

  const molla = new Springs({ y: untrack(() => altezza + 40) }, (v) => {
    if (pannello) pannello.style.transform = `translate3d(0,${v.y.toFixed(2)}px,0)`;
    if (velo) velo.style.opacity = String(Math.max(0, 1 - v.y / altezza).toFixed(3));
  }, presets.standard);

  $effect(() => {
    if (aperto) {
      visibile = true;
      molla.to({ y: 0 });
    } else if (visibile) {
      molla.to({ y: altezza + 40 }).then(() => {
        if (!aperto) visibile = false;
      });
    }
  });

  function trascina(s: DragState) {
    const y = s.dy < 0 ? rubberband(s.dy, altezza) : s.dy;
    molla.set({ y });
  }

  function rilascia(s: DragState) {
    if (s.dy > altezza * 0.3 || s.vy > 600) {
      molla.to({ y: altezza + 40 }, { velocity: { y: s.vy } });
      onchiudi();
    } else molla.to({ y: 0 }, { velocity: { y: s.vy } });
  }

  onDestroy(() => molla.destroy());
</script>

<div class="foglio-radice" class:visibile bind:this={radice} aria-hidden={!aperto}>
  <button type="button" class="velo" bind:this={velo} aria-label="Chiudi" tabindex="-1" onclick={onchiudi}></button>
  <div
    class="pannello"
    bind:this={pannello}
    style:height="{altezza}px"
    role="dialog"
    aria-modal="true"
    aria-label={titolo}
  >
    <div class="maniglia-area" use:gesture={{ axis: 'y', onDrag: trascina, onDragEnd: rilascia }}>
      <span class="maniglia" aria-hidden="true"></span>
      <div class="testata">
        <h2>{titolo}</h2>
        {#if azioni}<div class="azioni">{@render azioni()}</div>{/if}
      </div>
    </div>
    <div class="corpo">
      {@render children()}
    </div>
  </div>
</div>

<style>
  .foglio-radice {
    position: absolute;
    inset: 0;
    z-index: 40;
    visibility: hidden;
    pointer-events: none;
  }
  .foglio-radice.visibile {
    visibility: visible;
    pointer-events: auto;
  }
  .velo {
    position: absolute;
    inset: 0;
    width: 100%;
    background: var(--luma-alpha-text-40);
    opacity: 0;
    will-change: opacity;
    cursor: default;
  }
  .pannello {
    position: absolute;
    left: 36px;
    right: 36px;
    bottom: 0;
    border-radius: 24px 24px 0 0;
    background: var(--luma-surface);
    transform: translate3d(0, 110%, 0);
    will-change: transform;
    display: flex;
    flex-direction: column;
    box-shadow: 0 -8px 32px var(--luma-alpha-text-14);
  }
  .maniglia-area {
    padding: 10px 24px 8px;
    touch-action: none;
  }
  .maniglia {
    display: block;
    width: 44px;
    height: 5px;
    border-radius: 3px;
    margin: 0 auto 10px;
    background: var(--luma-alpha-text-14);
  }
  .testata {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 44px;
  }
  h2 {
    font-size: 22px;
    font-weight: 700;
    line-height: 28px;
  }
  .azioni {
    display: flex;
    gap: 10px;
  }
  .corpo {
    flex: 1;
    overflow-y: auto;
    padding: 4px 24px 24px;
    overscroll-behavior: contain;
  }
</style>
