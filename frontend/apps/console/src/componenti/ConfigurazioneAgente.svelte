<script lang="ts">
  // Provider, modello, chiave e limite di Luma Agent.
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from './Avviso.svelte';

  let config = $state<S<'AgentConfigOut'>>();
  let chiave = $state('');
  let modelli = $state<string[]>([]);
  let persone = $state<S<'UserOut'>[]>([]);
  const { stato, esegui } = operazione(carica);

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

<Avviso {stato} />
{#if config}
  <form
    class="scheda"
    onsubmit={(e) => {
      e.preventDefault();
      esegui(salva, 'Configurazione salvata.');
    }}
  >
    <h2>Configurazione</h2>
    <p class="nota">
      Le frasi e i dati della casa che servono alla risposta vanno al provider scelto. Password, chiavi e immagini restano
      sull’hub.
    </p>
    <fieldset class="moduli" disabled={stato.occupato}>
      <label class="azioni"><input type="checkbox" bind:checked={config.enabled} /> Luma Agent attivo</label>
      <label class="campo">Indirizzo del provider (API compatibile con OpenAI)<input type="url" bind:value={config.base_url} /></label>
      <label class="campo">
        Chiave API<input
          type="password"
          autocomplete="new-password"
          bind:value={chiave}
          placeholder={config.key_set ? 'Lascia vuoto per mantenere la chiave' : ''}
        />
      </label>
      <label class="campo">Modello<input list="modelli" bind:value={config.model} /></label>
      <datalist id="modelli">{#each modelli as m}<option value={m}></option>{/each}</datalist>
      <label class="campo">
        Richieste al modello in un giorno<input type="number" min="1" max="10000" bind:value={config.daily_limit} />
        <span class="nota">Oggi: {config.requests_today}</span>
      </label>
      <label class="campo">
        Account usato dalla voce<select bind:value={config.voice_user_id}>
          <option value={null}>Display</option>
          {#each persone as p (p.id)}<option value={p.id}>{p.username}</option>{/each}
        </select>
      </label>
      <div class="azioni">
        <button class="primario" type="submit">Salva configurazione</button>
        <button type="button" onclick={() => esegui(leggiModelli, 'Collegamento riuscito. Scegli il modello e salva.')}>
          Salva e prova il collegamento
        </button>
        {#if config.key_set}
          <button
            type="button"
            class="pericolo"
            onclick={() => confirm('Cancellare la chiave?') && esegui(cancellaChiave, 'Chiave cancellata.')}
          >
            Cancella la chiave
          </button>
        {/if}
      </div>
    </fieldset>
  </form>
{/if}
