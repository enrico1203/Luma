<script lang="ts">
  // Indicatore dei passi di una procedura (Aggiungi un nodo, prima accensione).
  interface Props {
    totale: number;
    corrente: number;
    label?: string;
  }
  let { totale, corrente, label = 'Avanzamento' }: Props = $props();
</script>

<div class="passi" role="progressbar" aria-label={label} aria-valuemin={1} aria-valuemax={totale} aria-valuenow={corrente}>
  {#each Array.from({ length: totale }, (_, i) => i + 1) as n (n)}
    <span class="tacca" class:fatta={n < corrente} class:ora={n === corrente}></span>
  {/each}
</div>

<style>
  .passi {
    display: inline-flex;
    gap: 6px;
    align-items: center;
  }
  .tacca {
    width: 8px;
    height: 8px;
    border-radius: 4px;
    background: var(--luma-alpha-text-14);
  }
  .fatta {
    background: var(--luma-accent);
    opacity: 0.5;
  }
  .ora {
    width: 24px;
    background: var(--luma-accent);
  }
</style>
