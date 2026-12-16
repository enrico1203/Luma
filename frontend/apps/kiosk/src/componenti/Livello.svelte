<script lang="ts">
  // Livello a tutto schermo sopra l'interfaccia (WiFi, prima accensione,
  // sveglia, riposo). Resta montato: entra e esce con opacity e transform.
  import type { Snippet } from 'svelte';

  interface Props {
    aperto: boolean;
    children: Snippet;
    etichetta: string;
    scuro?: boolean;
    z?: number;
  }
  let { aperto, children, etichetta, scuro = false, z = 60 }: Props = $props();
</script>

<div
  class="livello"
  class:aperto
  style="z-index:{z}"
  data-tema={scuro ? 'scuro' : undefined}
  role="dialog"
  aria-modal="true"
  aria-label={etichetta}
  aria-hidden={!aperto}
  inert={!aperto}
>
  {@render children()}
</div>

<style>
  .livello {
    position: absolute;
    inset: 0;
    background: var(--luma-bg);
    color: var(--luma-text);
    opacity: 0;
    transform: scale(1.02);
    visibility: hidden;
    transition:
      opacity 260ms ease-out,
      transform 320ms cubic-bezier(0.2, 0.9, 0.3, 1),
      visibility 0s linear 320ms;
    will-change: opacity, transform;
  }
  .livello.aperto {
    opacity: 1;
    transform: none;
    visibility: visible;
    transition:
      opacity 260ms ease-out,
      transform 320ms cubic-bezier(0.2, 0.9, 0.3, 1),
      visibility 0s;
  }
</style>
