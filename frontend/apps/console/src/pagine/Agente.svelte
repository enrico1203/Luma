<script lang="ts">
  // Luma Agent: conversazioni e, per gli amministratori, configurazione.
  import { readAgentEvents, type S } from '@luma/api-client';
  import { Conversazione, Dialogo } from '@luma/ui';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import ConfigurazioneAgente from '../componenti/ConfigurazioneAgente.svelte';

  let { admin }: { admin: boolean } = $props();
  let elenco = $state<S<'ConversationSummary'>[]>([]);
  let id = $state('');
  let testo = $state('');
  let conversazione = $state.raw(nuova());
  const attivo = $derived(!!diretta.valore?.system.agent?.enabled);
  const params = $derived({ path: { conversation_id: id } });
  const { stato, esegui } = operazione(carica);

  function nuova() {
    return new Conversazione({
      invia: async (text) => {
        id ||= (await api.POST('/api/v1/agent/conversations')).data!.id;
        const r = await api.POST('/api/v1/agent/conversations/{conversation_id}/messages', {
          params,
          body: { text },
          parseAs: 'stream',
        });
        return readAgentEvents(r.data!);
      },
      decidi: async (body) => {
        const r = await api.POST('/api/v1/agent/conversations/{conversation_id}/confirm', { params, body, parseAs: 'stream' });
        return readAgentEvents(r.data!);
      },
    });
  }
  async function carica() {
    elenco = (await api.GET('/api/v1/agent/conversations')).data!;
  }
  function ricomincia() {
    id = '';
    conversazione = nuova();
  }
  async function apri(scelta: string) {
    ricomincia();
    id = scelta;
    conversazione.apri((await api.GET('/api/v1/agent/conversations/{conversation_id}', { params })).data!);
  }
  async function elimina() {
    await api.DELETE('/api/v1/agent/conversations/{conversation_id}', { params });
    ricomincia();
    await carica();
  }
  async function invia() {
    const frase = testo.trim();
    testo = '';
    await conversazione.invia(frase);
    await carica();
  }
</script>

<h1>Luma Agent</h1>
<Avviso {stato} />
{#if !attivo}
  <section class="scheda">
    <p>Luma Agent non è attivo.{admin ? ' Imposta provider, chiave e modello qui sotto.' : ' Può attivarlo un amministratore.'}</p>
  </section>
{/if}
<section class="scheda">
  <div class="azioni">
    <button disabled={conversazione.occupata} onclick={ricomincia}>Nuova conversazione</button>
    {#if elenco.length}
      <select
        aria-label="Conversazioni"
        value={id}
        disabled={conversazione.occupata}
        onchange={(e) => esegui(() => apri(e.currentTarget.value))}
      >
        {#if !elenco.some((c) => c.id === id)}<option value={id}>Conversazione nuova</option>{/if}
        {#each elenco as c (c.id)}<option value={c.id}>{c.title || 'Senza titolo'}</option>{/each}
      </select>
    {/if}
    {#if id}
      <button
        class="pericolo"
        disabled={conversazione.occupata}
        onclick={() => confirm('Eliminare la conversazione?') && esegui(elimina)}
      >
        Elimina
      </button>
    {/if}
  </div>
  <div class="dialogo"><Dialogo {conversazione} /></div>
  <form
    class="scrivi"
    onsubmit={(e) => {
      e.preventDefault();
      invia();
    }}
  >
    <input aria-label="Messaggio" placeholder="Per esempio: crea una routine che spegne la luce alle 23" bind:value={testo} maxlength="4000" />
    <button class="primario" type="submit" disabled={!attivo || !testo.trim() || conversazione.occupata}>Invia</button>
  </form>
</section>
{#if admin}<ConfigurazioneAgente />{/if}

<style>
  .dialogo {
    display: flex;
    flex-direction: column;
    max-height: 60vh;
  }
  .scrivi {
    display: flex;
    gap: 8px;
    margin-top: 16px;
  }
  .scrivi input {
    flex: 1;
  }
</style>
