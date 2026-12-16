<script lang="ts">
  // Avvisi brevi in basso al centro, per esempio un comando non riuscito.
  import { luma } from '../lib/luma.svelte';
</script>

<div class="avvisi" role="status" aria-live="polite">
  {#each luma.avvisi as a (a.id)}
    <div class="avviso {a.tono}">{a.testo}</div>
  {/each}
</div>

<style>
  .avvisi {
    position: absolute;
    left: 84px;
    right: 0;
    bottom: 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    z-index: 100;
    pointer-events: none;
  }
  .avviso {
    padding: 12px 20px;
    border-radius: 999px;
    background: var(--luma-text);
    color: var(--luma-bg);
    font-size: 14px;
    font-weight: 600;
    box-shadow: 0 8px 24px var(--luma-alpha-text-14);
    animation: entra 220ms cubic-bezier(0.2, 0.9, 0.3, 1.2);
  }
  .avviso.errore {
    background: var(--luma-accent-red);
    color: var(--luma-su-accento);
  }
  .avviso.ok {
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }
  @keyframes entra {
    from {
      opacity: 0;
      transform: translate3d(0, 16px, 0) scale(0.96);
    }
  }
</style>
