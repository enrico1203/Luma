<script lang="ts">
  // Provider, modello, chiave e limite di Luma Agent.
  import type { S } from '@luma/api-client';
  import { Icon } from '@luma/ui';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from './Avviso.svelte';

  let config = $state<S<'AgentConfigOut'>>();
  let chiave = $state('');
  let modelli = $state<string[]>([]);
  let persone = $state<S<'UserOut'>[]>([]);
  const { stato, esegui } = operazione(carica);

  const voce = $derived.by(() => {
    const v = diretta.valore?.system.voice;
    if (v?.status === 'ok') return 'Microfono in ascolto.';
    if (v?.status === 'starting') return 'Sto avviando l’ascolto…';
    return v?.detail;
  });

  async function carica() {
    config = (await api.GET('/api/v1/agent/config')).data!;
    persone = (await api.GET('/api/v1/users')).data!.items;
  }
  async function salva() {
    const { key_set: _, requests_today: __, ...body } = $state.snapshot(config!);
    // prima l'indirizzo, poi la chiave: cambiando indirizzo la chiave vecchia si cancella
    await api.PUT('/api/v1/agent/config', { body });
    if (chiave) await api.PUT('/api/v1/agent/key', { body: { key: chiave } });
    chiave = '';
    await carica();
  }
  async function cancellaChiave() {
    await api.PUT('/api/v1/agent/key', { body: { key: null } });
    await carica();
  }
  async function leggiModelli() {
    await salva();
    modelli = (await api.GET('/api/v1/agent/models')).data!.models;
    config!.model ||= modelli[0] ?? '';
  }
</script>

<form
  class="scheda"
  onsubmit={(e) => {
    e.preventDefault();
    esegui(salva, 'Configurazione salvata.');
  }}
>
  <div class="testa-scheda">
    <h2>Configurazione</h2>
    {#if config}
      <label class="spunta"><input type="checkbox" bind:checked={config.enabled} disabled={stato.occupato} />Attivo</label>
    {/if}
  </div>
  <Avviso {stato} />
  {#if config}
    <fieldset class="moduli" disabled={stato.occupato}>
      <p class="nota">
        Le frasi e i dati della casa che servono alla risposta vanno al provider scelto. Password, chiavi e immagini restano
        sull’hub.
      </p>
      <h2 class="sezione">Provider</h2>
      <p class="nota">Serve un’API compatibile con OpenAI.</p>
      <label class="campo">Indirizzo<input type="url" bind:value={config.base_url} /></label>
      <div class="griglia-campi">
        <label class="campo">
          Chiave API<input
            type="password"
            autocomplete="new-password"
            bind:value={chiave}
            placeholder={config.key_set ? 'Lascia vuoto per mantenerla' : ''}
          />
        </label>
        <label class="campo">Modello<input list="modelli" bind:value={config.model} /></label>
      </div>
      <datalist id="modelli">{#each modelli as m}<option value={m}></option>{/each}</datalist>
      <p class="chiave nota">
        {#if config.key_set}<Icon name="check" size={16} />{/if}
        <span>
          {config.key_set ? 'Chiave salvata.' : 'Nessuna chiave salvata.'}
          “Salva e prova il collegamento” legge i modelli disponibili.
        </span>
      </p>

      <h2 class="sezione">Limite</h2>
      <p class="nota">Oggi Luma ha fatto {config.requests_today} richieste al modello.</p>
      <label class="campo corto">
        Richieste al modello in un giorno<input type="number" min="1" max="10000" bind:value={config.daily_limit} />
      </label>

      <h2 class="sezione">Display</h2>
      <p class="nota">Chi parla o scrive a Luma dal display agisce con i permessi di questo account, senza PIN.</p>
      <div class="scelte" role="group" aria-label="Account usato sul display">
        <button type="button" aria-pressed={config.display_user_id === null} onclick={() => (config!.display_user_id = null)}>
          Display
        </button>
        {#each persone as p (p.id)}
          <button type="button" aria-pressed={config.display_user_id === p.id} onclick={() => (config!.display_user_id = p.id)}>
            {p.username}
          </button>
        {/each}
      </div>

      <h2 class="sezione">Voce</h2>
      <p class="nota">
        L’audio resta sull’hub. Le frasi che non cominciano con “Hey Luma” si scartano, le altre vanno al provider come testo.
      </p>
      <label class="spunta"><input type="checkbox" bind:checked={config.voice_enabled} />Ascolta “Hey Luma” dal microfono dell’hub</label>
      {#if voce}<p class="nota">{voce}</p>{/if}

      <div class="azioni piede">
        {#if config.key_set}
          <button
            type="button"
            class="pericolo"
            onclick={() => confirm('Cancellare la chiave?') && esegui(cancellaChiave, 'Chiave cancellata.')}
          >
            Cancella la chiave
          </button>
        {/if}
        <button type="button" onclick={() => esegui(leggiModelli, 'Collegamento riuscito. Scegli il modello e salva.')}>
          Salva e prova il collegamento
        </button>
        <button class="primario" type="submit"><Icon name="check" size={18} />Salva configurazione</button>
      </div>
    </fieldset>
  {/if}
</form>

<style>
  form {
    margin: 0;
  }
  .chiave {
    display: flex;
    align-items: start;
    gap: 6px;
    margin-top: -4px;
  }
  .chiave > :global(.icona) {
    color: var(--luma-accent-light);
  }
  .corto {
    max-width: 260px;
  }
</style>
