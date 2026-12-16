<script lang="ts">
  // Il dialogo con Luma Agent: frasi, azioni eseguite e richiesta di conferma.
  // La conferma mostra anche l'operazione dell'API, non solo il riassunto del modello.
  import type { Conversazione } from '../conversazione.svelte';
  import Icon from './Icon.svelte';
  import Pulsante from './Pulsante.svelte';

  let { conversazione }: { conversazione: Conversazione } = $props();
  let radice: HTMLDivElement;

  $effect(() => {
    void [conversazione.voci.length, conversazione.voci.at(-1)?.testo, conversazione.conferma, conversazione.errore];
    // non scrollIntoView: farebbe scorrere anche la pagina che contiene il dialogo
    radice.scrollTop = radice.scrollHeight;
  });
</script>

<div class="dialogo" bind:this={radice} role="log" aria-live="polite" aria-busy={conversazione.occupata}>
  {#each conversazione.voci as v, i (i)}
    {#if v.tipo === 'azione'}
      <p class="azione" class:fallita={v.esito === 'failed'}>
        {#if v.esito === 'done'}<Icon name="check" size={16} />{/if}
        {v.testo}{v.esito === 'failed' ? ': non riuscita' : ''}
      </p>
    {:else}
      <p class="frase {v.tipo}">{v.testo}</p>
    {/if}
  {/each}
  {#if conversazione.occupata && conversazione.voci.at(-1)?.tipo !== 'luma'}
    <p class="attesa">Luma sta lavorando…</p>
  {/if}
  {#if conversazione.conferma}
    {@const c = conversazione.conferma}
    <div class="conferma" role="group" aria-label="Conferma richiesta">
      <strong>{c.summary || c.operation}</strong>
      <span>{c.operation} · {c.path}</span>
      {#if c.body}
        <details>
          <summary>Dettagli</summary>
          <pre>{JSON.stringify(c.body, null, 2)}</pre>
        </details>
      {/if}
      <div class="scelte">
        <Pulsante onclick={() => conversazione.decidi(false)}>Annulla</Pulsante>
        <Pulsante variante="primario" onclick={() => conversazione.decidi(true)}>Conferma</Pulsante>
      </div>
    </div>
  {/if}
  {#if conversazione.errore}<p class="azione fallita" role="alert">{conversazione.errore}</p>{/if}
</div>

<style>
  .dialogo {
    display: flex;
    flex-direction: column;
    gap: 10px;
    max-height: 100%;
    overflow-y: auto;
    scrollbar-width: none;
  }
  .dialogo > :global(*) {
    flex: none;
  }
  p {
    margin: 0;
  }
  .frase {
    max-width: 80%;
    padding: 12px 16px;
    border-radius: 18px;
    font-size: 16px;
    font-weight: 500;
    line-height: 22px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .persona {
    align-self: flex-end;
    background: var(--luma-alpha-accent-18);
  }
  .luma {
    align-self: flex-start;
    background: var(--luma-bg);
  }
  .azione,
  .attesa {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  .fallita {
    color: var(--luma-accent-red);
  }
  .conferma {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 16px;
    border-radius: 18px;
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .conferma span,
  .conferma summary {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
  }
  .conferma summary {
    min-height: 32px;
    line-height: 32px;
  }
  pre {
    margin: 0;
    font-size: 12px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .scelte {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }
</style>
