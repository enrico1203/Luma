<script lang="ts">
  // Luma Agent: conversazioni a sinistra, dialogo a destra; per gli amministratori anche la configurazione.
  import { readAgentEvents, type S } from '@luma/api-client';
  import { Conversazione, Dialogo, Icon } from '@luma/ui';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import ConfigurazioneAgente from '../componenti/ConfigurazioneAgente.svelte';

  let { admin }: { admin: boolean } = $props();
  let elenco = $state<S<'ConversationSummary'>[]>([]);
  let id = $state('');
  let testo = $state('');
  let configurazione = $state(false);
  let conversazione = $state.raw(nuova());
  const attivo = $derived(!!diretta.valore?.system.agent?.enabled);
  const params = $derived({ path: { conversation_id: id } });
  const titolo = $derived(elenco.find((c) => c.id === id)?.title || (id ? 'Senza titolo' : 'Nuova conversazione'));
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
  // "21 dic, 17:46"
  const quando = (ts: string) =>
    new Date(ts).toLocaleString('it', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

  async function carica() {
    elenco = (await api.GET('/api/v1/agent/conversations')).data!;
  }
  function ricomincia() {
    configurazione = false;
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
  <p class="fascia">
    <Icon name="settings" size={20} />
    <span class="testo">Luma Agent non è attivo. {admin ? 'Imposta provider, chiave e modello nella configurazione.' : 'Può attivarlo un amministratore.'}</span>
    {#if admin && !configurazione}<button class="leggero" onclick={() => (configurazione = true)}>Apri la configurazione</button>{/if}
  </p>
{/if}
<div class="due-colonne">
  <aside class="colonna">
    <button
      class="tratteggio"
      class:scelta={!id && !configurazione}
      disabled={conversazione.occupata}
      onclick={() => {
        ricomincia();
        void mostraDettaglio();
      }}
    >
      <Icon name="plus" size={20} />Nuova conversazione
    </button>
    {#each elenco as c (c.id)}
      <button
        class="voce"
        class:scelta={id === c.id && !configurazione}
        aria-current={id === c.id && !configurazione}
        disabled={conversazione.occupata}
        onclick={async () => {
          if (id === c.id) configurazione = false;
          else await esegui(() => apri(c.id));
          void mostraDettaglio();
        }}
      >
        <strong>{c.title || 'Senza titolo'}</strong>
        <span>{quando(c.updated_at)}</span>
      </button>
    {/each}
    {#if admin}
      <h2>Amministrazione</h2>
      <button
        class="voce"
        class:scelta={configurazione}
        aria-current={configurazione}
        disabled={conversazione.occupata}
        onclick={() => {
          configurazione = true;
          void mostraDettaglio();
        }}
      >
        <strong>Configurazione</strong>
        <span>Provider, chiave, modello e voce</span>
      </button>
    {/if}
  </aside>

  {#if configurazione}
    <ConfigurazioneAgente />
  {:else}
    <section class="scheda chat">
      <div class="testa-scheda">
        <h2>{titolo}</h2>
        {#if id}
          <button
            class="leggero pericolo"
            disabled={conversazione.occupata}
            onclick={() => confirm('Eliminare la conversazione?') && esegui(elimina)}
          >
            Elimina
          </button>
        {/if}
      </div>
      <div class="dialogo">
        {#if conversazione.voci.length || conversazione.conferma || conversazione.errore}
          <Dialogo {conversazione} />
        {:else}
          <div class="vuoto">
            <span class="icona-tonda"><Icon name="chat" size={26} /></span>
            <p>Scrivi cosa vuoi fare: accendere una luce, creare una routine, sapere com’è la casa.</p>
            <p class="nota">Prima di cambiare qualcosa Luma chiede conferma.</p>
          </div>
        {/if}
      </div>
      <form
        class="scrivi"
        onsubmit={(e) => {
          e.preventDefault();
          invia();
        }}
      >
        <input
          aria-label="Messaggio"
          placeholder="Per esempio: crea una routine che spegne la luce alle 23"
          bind:value={testo}
          maxlength="4000"
        />
        <button class="primario" type="submit" disabled={!attivo || !testo.trim() || conversazione.occupata}>Invia</button>
      </form>
    </section>
  {/if}
</div>

<style>
  .chat {
    display: flex;
    flex-direction: column;
    margin: 0;
  }
  .dialogo {
    display: flex;
    flex-direction: column;
    min-height: 280px;
    max-height: 60vh;
  }
  /* il primo messaggio vuoto sta al centro del dialogo */
  .vuoto {
    flex: 1;
    justify-content: center;
  }
  .vuoto p:not(.nota) {
    color: var(--luma-text);
    font-weight: 500;
  }
  .scrivi {
    display: flex;
    gap: 8px;
    margin-top: 16px;
    padding-top: 16px;
    border-top: 1px solid var(--luma-alpha-text-8);
  }
  .scrivi input {
    flex: 1;
    border-radius: 999px;
    padding-inline: 18px;
  }
  .scrivi button {
    border-radius: 999px;
    padding-inline: 22px;
  }
</style>
