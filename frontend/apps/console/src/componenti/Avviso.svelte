<script lang="ts">
  let { stato }: { stato: { occupato: boolean; errore: string; messaggio: string } } = $props();
</script>

{#if stato.errore}<p role="alert" class="errore">{stato.errore}</p>
{:else if stato.occupato}<p role="status">Attendi…</p>
{:else if stato.messaggio}<p role="status">{stato.messaggio}</p>{/if}

<style>
  p {
    position: sticky;
    top: 8px;
    z-index: 1;
    background: var(--luma-surface);
    padding: 12px;
    border-radius: 12px;
  }
</style>
