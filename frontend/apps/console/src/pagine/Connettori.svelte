<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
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
  let dati = $state<Record<string, Record<string, unknown>>>({});
  const nomiSegreti: Record<string, string> = {
    bot_token: 'Token del bot (da @BotFather)',
    ical_urls: 'Indirizzi iCal privati, uno per riga',
    track17_key: 'Chiave 17TRACK (facoltativa)',
    refresh_token: 'Accesso al servizio (si ottiene con il pulsante di accesso)',
    client_secret: 'Chiave segreta del client (per Google è obbligatoria)',
  };
  // Spotify rimanda alla console con il codice nell'indirizzo: basta passarlo all'hub
  const ritorno = new URLSearchParams(location.search).has('code') ? location.href : '';
  let indirizzo = $state('');
  let indirizzoRitorno = $state('');
  async function leggiIndirizzo() {
    indirizzoRitorno = `${(await api.GET('/api/v1/system/info')).data!.public_url}/`;
  }
  const stati: Record<string, string> = { ok: 'Attivo', degraded: 'Accesso da completare', error: 'Errore', starting: 'In avvio', disabled: 'Disattivato' };
  const schema = $derived(catalogo.find((c) => c.type === tipo));
  const { stato, esegui } = operazione(async () => {
    if (ritorno) {
      history.replaceState(null, '', location.pathname + location.hash);
      await collega(destinatario(ritorno), ritorno);
    }
    await carica();
  });

  async function carica() {
    catalogo = (await api.GET('/api/v1/connectors/catalog')).data!;
    elenco = (await api.GET('/api/v1/connectors')).data!.items;
  }
  // Google e Microsoft mettono l'id del connettore prima del punto nel parametro state; Spotify no
  const destinatario = (url: string) => {
    const s = new URL(url).searchParams.get('state') ?? '';
    return s.includes('.') ? s.split('.')[0] : 'spotify';
  };
  const collega = (id: string, url: string) =>
    api.POST('/api/v1/connectors/{connector_id}/actions/{action}', {
      params: { path: { connector_id: id, action: 'connect' } },
      body: { params: { url } },
    });
  const conAccesso = ['spotify', 'google_calendar', 'microsoft_calendar'];
  const nomiAccesso: Record<string, string> = { spotify: 'Spotify', google_calendar: 'Google', microsoft_calendar: 'Microsoft' };
  function apri(t: string, c: S<'ConnectorOut'> | null = null) {
    if (conAccesso.includes(t)) void leggiIndirizzo();
    corrente = c;
    tipo = t;
    nome = c?.name ?? '';
    attivo = c?.enabled ?? true;
    config = c?.config ?? {};
    segreti = {};
    rimuovi = [];
  }
  const segnaposto = (k: string) =>
    corrente?.secrets_set.includes(k) ? 'Lascia vuoto per mantenere il valore' : '';
  async function leggiDati(id: string) {
    dati[id] = (await api.GET('/api/v1/connectors/{connector_id}/data', { params: { path: { connector_id: id } } })).data!;
  }
  async function aziona(c: S<'ConnectorOut'>, action: string, params: Record<string, unknown>) {
    await api.POST('/api/v1/connectors/{connector_id}/actions/{action}', {
      params: { path: { connector_id: c.id, action } },
      body: { params },
    });
    await leggiDati(c.id);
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
      <p>{c.enabled ? (stati[c.status] ?? c.status) : 'Disattivato'} {c.last_error ?? ''}</p>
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
          <button onclick={() => esegui(() => leggiDati(c.id))}>Mostra i dati</button>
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
        {#if c.type === 'telegram' && dati[c.id]}
          {@const t = dati[c.id] as { bot: string; pair_code: string; chats: Array<{ id: number; name: string }> }}
          <p>
            Per collegare una chat scrivi <strong>{t.pair_code}</strong> a @{t.bot}. In un gruppo scrivi
            <strong>/abbina {t.pair_code}</strong>; in un canale, dove il bot deve essere amministratore, pubblica il codice.
          </p>
          <form
            class="azioni"
            onsubmit={(e) => {
              e.preventDefault();
              const campo = e.currentTarget.elements.namedItem('chat') as HTMLInputElement;
              void esegui(async () => {
                await aziona(c, 'add_chat', { chat: campo.value.trim() });
                campo.value = '';
              }, 'Chat collegata.');
            }}
          >
            <label class="campo">
              Oppure indica l’ID della chat (gruppi e canali iniziano con -100) o il @nome di un canale pubblico
              <input name="chat" required pattern={'-?\\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}'} placeholder="-1001234567890" />
            </label>
            <button type="submit">Collega la chat</button>
          </form>
          {#each t.chats as chat (chat.id)}
            <div class="azioni">
              <span>{chat.name} <small>{chat.id}</small></span>
              <button onclick={() => esegui(() => aziona(c, 'send_message', { text: 'Prova da LUMA', chat_id: chat.id }), 'Messaggio inviato.')}>
                Prova
              </button>
              <button onclick={() => esegui(() => aziona(c, 'forget_chat', { chat_id: chat.id }))}>Scollega</button>
            </div>
          {/each}
          {#if t.chats.length}
            <div class="azioni">
              <button onclick={() => esegui(() => aziona(c, 'send_message', { text: 'Prova da LUMA' }), 'Messaggio inviato.')}>
                Manda un messaggio di prova a tutte
              </button>
              <button onclick={() => esegui(() => aziona(c, 'send_photo', { text: 'Prova da LUMA' }), 'Foto inviata.')}>
                Manda una foto di prova a tutte
              </button>
            </div>
          {/if}
        {:else if conAccesso.includes(c.type) && diretta.valore?.connectors[c.id]?.data}
          {@const s = diretta.valore.connectors[c.id].data as { login_url: string | null; redirect_uri: string; events?: unknown[] }}
          {#if s.login_url}
            <p>
              Nell’app del servizio l’indirizzo di ritorno deve essere <strong>{s.redirect_uri}</strong>. Poi
              <a href={s.login_url}>accedi a {nomiAccesso[c.type]}</a>.
            </p>
            <form
              class="azioni"
              onsubmit={(e) => {
                e.preventDefault();
                void esegui(async () => {
                  await collega(c.id, indirizzo);
                  await carica();
                }, `${nomiAccesso[c.type]} collegato.`);
              }}
            >
              <label class="campo">
                Se dopo l’accesso la pagina non si apre, incolla qui il suo indirizzo<input bind:value={indirizzo} required />
              </label>
              <button type="submit">Completa l’accesso</button>
            </form>
          {:else if s.events}
            <p>Collegato: {s.events.length} eventi letti. Si vedono e si modificano nella pagina <a href="#/calendario">Calendario</a>.</p>
          {/if}
        {:else if dati[c.id]}
          <pre>{JSON.stringify(dati[c.id], null, 2)}</pre>
        {/if}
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
          {#if conAccesso.includes(tipo)}<p>Indirizzo di ritorno: <strong>{indirizzoRitorno}</strong></p>{/if}
          <label class="campo">Nome<input bind:value={nome} placeholder={schema.name} /></label>
          <label><input type="checkbox" bind:checked={attivo} /> Attivo</label>
          <ModuloSchema
            schema={schema.config_schema}
            valore={config}
            onchange={(v) => (config = v as Record<string, unknown>)}
          />
          {#each schema.secret_fields as k}
            {#if k !== 'refresh_token'}<label class="campo">
              {nomiSegreti[k] ?? k}
              {#if k === 'ical_urls'}
                <textarea disabled={rimuovi.includes(k)} bind:value={segreti[k]} placeholder={segnaposto(k)}></textarea>
              {:else}
                <input
                  type="password"
                  autocomplete="new-password"
                  disabled={rimuovi.includes(k)}
                  bind:value={segreti[k]}
                  placeholder={segnaposto(k)}
                />
              {/if}
            </label>{/if}
            {#if corrente?.secrets_set.includes(k)}<label>
                <input type="checkbox" value={k} bind:group={rimuovi} /> Cancella “{nomiSegreti[k] ?? k}”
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
