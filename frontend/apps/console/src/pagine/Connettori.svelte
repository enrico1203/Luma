<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import ModuloSchema from '../componenti/ModuloSchema.svelte';

  let { admin }: { admin: boolean } = $props();
  let catalogo = $state<S<'ConnectorTypeOut'>[]>([]);
  let elenco = $state<S<'ConnectorOut'>[]>([]);
  let tipo = $state(''),
    nome = $state(''),
    attivo = $state(true);
  let corrente = $state<S<'ConnectorOut'> | null>(null);
  let config = $state<Record<string, unknown>>({});
  let segreti = $state<Record<string, string>>({});
  let rimuovi = $state<string[]>([]);
  const schema = $derived(catalogo.find((c) => c.type === tipo));
  const { stato, esegui } = operazione(carica);

  async function carica() {
    catalogo = (await api.GET('/api/v1/connectors/catalog')).data!;
    elenco = (await api.GET('/api/v1/connectors')).data!.items;
  }
  function apri(t: string, c: S<'ConnectorOut'> | null = null) {
    corrente = c;
    tipo = t;
    nome = c?.name ?? '';
    attivo = c?.enabled ?? true;
    config = c?.config ?? {};
    segreti = {};
    rimuovi = [];
  }
  async function salva() {
    const secrets = Object.fromEntries(Object.entries(segreti).filter(([k, v]) => v && !rimuovi.includes(k)));
    const body = { name: nome.trim() || schema!.name, enabled: attivo, config };
    if (corrente) {
      const params = { path: { connector_id: corrente.id } };
      await api.PATCH('/api/v1/connectors/{connector_id}', { params, body });
      if (Object.keys(secrets).length || rimuovi.length) {
        await api.PUT('/api/v1/connectors/{connector_id}/secrets', {
          params,
          body: { secrets: { ...secrets, ...Object.fromEntries(rimuovi.map((k) => [k, null])) } },
        });
      }
    } else await api.POST('/api/v1/connectors', { body: { ...body, type: tipo, secrets } });
    apri('');
    await carica();
  }
</script>

<h1>Connettori</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  {#each elenco as c}
    {@const params = { path: { connector_id: c.id } }}
    <section class="scheda">
      <h2>{c.name}</h2>
      <p>{c.enabled ? c.status : 'Disattivato'} {c.last_error ?? ''}</p>
      {#if c.next_retry_at}<p>Nuovo tentativo il {new Date(c.next_retry_at).toLocaleString('it')}</p>{/if}
      {#if admin}
        <div class="azioni">
          <button
            onclick={() =>
              esegui(async () => apri(c.type, (await api.GET('/api/v1/connectors/{connector_id}', { params })).data!))}
          >
            Configura
          </button>
          <button
            onclick={() =>
              esegui(async () => {
                await api.POST('/api/v1/connectors/{connector_id}/refresh', { params });
                await carica();
              })}
          >
            Aggiorna ora
          </button>
          <button
            class="pericolo"
            onclick={() =>
              confirm('Eliminare il connettore?') &&
              esegui(async () => {
                await api.DELETE('/api/v1/connectors/{connector_id}', { params });
                if (corrente?.id === c.id) apri('');
                await carica();
              })}
          >
            Elimina
          </button>
        </div>
      {/if}
    </section>
  {/each}
  <section class="scheda">
    <h2>{corrente?.name ?? 'Catalogo'}</h2>
    {#if !catalogo.length}<p>Non ci sono connettori disponibili.</p>{/if}
    {#if !corrente}
      <div class="azioni">
        {#each catalogo as c}
          <button
            class:primario={c.type === tipo}
            disabled={!admin || (!c.multiple && elenco.some((e) => e.type === c.type))}
            onclick={() => apri(c.type)}
          >
            {c.name}
          </button>
        {/each}
      </div>
    {/if}
    {#if schema}
      {#key corrente?.id ?? tipo}
        <form
          onsubmit={(e) => {
            e.preventDefault();
            esegui(salva, 'Connettore salvato.');
          }}
        >
          <p>{schema.description}</p>
          <label class="campo">Nome<input bind:value={nome} placeholder={schema.name} /></label>
          <label><input type="checkbox" bind:checked={attivo} /> Attivo</label>
          <ModuloSchema
            schema={schema.config_schema}
            valore={config}
            onchange={(v) => (config = v as Record<string, unknown>)}
          />
          {#each schema.secret_fields as k}
            <label class="campo">
              {k}<input
                type="password"
                autocomplete="new-password"
                disabled={rimuovi.includes(k)}
                bind:value={segreti[k]}
                placeholder={corrente?.secrets_set.includes(k) ? 'Lascia vuoto per mantenere il valore' : ''}
              />
            </label>
            {#if corrente?.secrets_set.includes(k)}<label>
                <input type="checkbox" value={k} bind:group={rimuovi} /> Cancella {k}
              </label>{/if}
          {/each}
          <div class="azioni">
            <button class="primario" type="submit">Salva connettore</button>
          </div>
        </form>
      {/key}
    {/if}
    {#if tipo}<button onclick={() => apri('')}>Annulla</button>{/if}
  </section>
</fieldset>
