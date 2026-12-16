<script lang="ts">
  // Riga con l'esito dell'ultima operazione della pagina.
  interface Props {
    esito: { ok: boolean; testo: string } | null;
  }
  let { esito }: Props = $props();
</script>

{#if esito}
  <p class={esito.ok ? 'ok' : 'errore'} role="status">{esito.testo}</p>
{/if}
