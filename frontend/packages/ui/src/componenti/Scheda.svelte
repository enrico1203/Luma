<script lang="ts">
  // Scheda: raggio 24, margine interno 20, nessun bordo nel tema chiaro.
  import type { Snippet } from 'svelte';
  import type { HTMLAttributes } from 'svelte/elements';

  interface Props extends HTMLAttributes<HTMLDivElement> {
    children?: Snippet;
    /** 'superficie' (bianca), 'foto' (immagine di sfondo, testo chiaro), 'vuota' */
    variante?: 'superficie' | 'foto' | 'vuota';
    pad?: number;
    raggio?: number;
    el?: HTMLDivElement;
  }
  let { children, variante = 'superficie', pad = 20, raggio = 24, el = $bindable(), class: classe = '', style = '', ...resto }: Props = $props();
</script>

<div
  bind:this={el}
  class={['scheda', variante, classe]}
  style="--pad:{pad}px;--raggio:{raggio}px;{style}"
  {...resto}
>
  {@render children?.()}
</div>

<style>
  .scheda {
    position: relative;
    border-radius: var(--raggio);
    padding: var(--pad);
    overflow: hidden;
    contain: layout paint;
  }
  .superficie {
    background: var(--luma-surface);
  }
  :global([data-tema='scuro']) .superficie {
    box-shadow: inset 0 0 0 1px var(--luma-alpha-text-8);
  }
  .foto {
    background: var(--luma-surface-3);
    color: var(--luma-su-foto);
  }
</style>
