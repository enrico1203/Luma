<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import { Icon, type NomeIcona } from '@luma/ui';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import ModuloSchema, { type Schema } from '../componenti/ModuloSchema.svelte';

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
    refresh_token: 'Accesso al servizio',
    client_secret: 'Chiave segreta del client (per Google è obbligatoria)',
  };
  const icone: Record<string, NomeIcona> = {
    telegram: 'chat',
    spotify: 'music',
    calendar: 'calendar',
    google_calendar: 'calendar',
    microsoft_calendar: 'calendar',
    weather: 'sun',
    waste: 'recycle',
    parcels: 'package',
    news: 'queue',
    speedtest: 'wifi',
  };
  // Spotify rimanda alla console con il codice nell'indirizzo: basta passarlo all'hub
  const ritorno = new URLSearchParams(location.search).has('code') ? location.href : '';
  let indirizzo = $state('');
  let indirizzoRitorno = $state('');
  async function leggiIndirizzo() {
    indirizzoRitorno = `${(await api.GET('/api/v1/system/info')).data!.public_url}/`;
  }
  const stati: Record<string, string> = { ok: 'In funzione', degraded: 'Accesso da completare', error: 'Errore', starting: 'In avvio', disabled: 'Disattivato' };
  const statoDi = (c: S<'ConnectorOut'>) => (c.enabled ? c.status : 'disabled');
  const punti: Record<string, string> = { ok: 'acceso', degraded: 'avviso', error: 'errore' };
  const schema = $derived(catalogo.find((c) => c.type === tipo));
  // lo stato del connettore aperto si legge dall'elenco, che si ricarica dopo ogni operazione
  const aperto = $derived(corrente && (elenco.find((c) => c.id === corrente!.id) ?? corrente));
  // i segreti da mostrare: l'accesso al servizio non si scrive a mano, si può solo cancellare
  const campiSegreti = $derived(
    (schema?.secret_fields ?? []).filter((k) => k !== 'refresh_token' || corrente?.secrets_set.includes(k)),
  );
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
    if (admin && conAccesso.includes(t)) void leggiIndirizzo();
    corrente = c;
    tipo = t;
    nome = c?.name ?? '';
    attivo = c?.enabled ?? true;
    config = c?.config ?? {};
    segreti = {};
    rimuovi = [];
  }
  // apre un connettore dell'elenco; per Telegram legge subito le chat collegate
  async function scegli(c: S<'ConnectorOut'>) {
    if (!admin) return apri(c.type, c);
    const params = { path: { connector_id: c.id } };
    apri(c.type, (await api.GET('/api/v1/connectors/{connector_id}', { params })).data!);
    if (c.type === 'telegram' && c.enabled) await leggiDati(c.id);
  }
  const segnaposto = (k: string) =>
    corrente?.secrets_set.includes(k) ? 'Lascia vuoto per mantenere il valore' : '';
  // le scelte brevi diventano pulsanti, come nelle routine
  const adatta = (_: string, s: Schema): Schema =>
    (s.type === 'array' && s.items?.enum) || (s.enum && s.enum.length <= 6) ? { ...s, pulsanti: true } : s;
  const primaFrase = (testo = '') => (testo ? testo.split('. ')[0].replace(/\.$/, '') + '.' : '');
  const ora = (iso: string) => new Date(iso).toLocaleString('it', { dateStyle: 'short', timeStyle: 'short' });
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
  async function aggiorna(c: S<'ConnectorOut'>) {
    await api.POST('/api/v1/connectors/{connector_id}/refresh', { params: { path: { connector_id: c.id } } });
    await carica();
  }
  async function elimina(c: S<'ConnectorOut'>) {
    await api.DELETE('/api/v1/connectors/{connector_id}', { params: { path: { connector_id: c.id } } });
    apri('');
    await carica();
  }
  async function salva() {
    const secrets = Object.fromEntries(Object.entries(segreti).filter(([k, v]) => v && !rimuovi.includes(k)));
    const body = { name: nome.trim() || schema!.name, enabled: attivo, config };
    let salvato: S<'ConnectorOut'>;
    if (corrente) {
      const params = { path: { connector_id: corrente.id } };
      salvato = (await api.PATCH('/api/v1/connectors/{connector_id}', { params, body })).data!;
      if (Object.keys(secrets).length || rimuovi.length) {
        salvato = (
          await api.PUT('/api/v1/connectors/{connector_id}/secrets', {
            params,
            body: { secrets: { ...secrets, ...Object.fromEntries(rimuovi.map((k) => [k, null])) } },
          })
        ).data!;
      }
    } else salvato = (await api.POST('/api/v1/connectors', { body: { ...body, type: tipo, secrets } })).data!;
    await carica();
    await scegli(salvato);
  }
</script>

<h1>Connettori</h1>
<Avviso {stato} />
<fieldset class="moduli due-colonne" disabled={stato.occupato}>
  <aside class="colonna">
    {#each elenco as c (c.id)}
      <button
        class="voce"
        class:scelta={corrente?.id === c.id}
        aria-current={corrente?.id === c.id}
        onclick={async () => {
          await esegui(() => scegli(c));
          void mostraDettaglio();
        }}
      >
        <span class="riga-voce">
          <Icon name={icone[c.type] ?? 'settings'} size={20} />
          <strong>{c.name}</strong>
        </span>
        <span class="stato"><span class="punto {punti[statoDi(c)] ?? ''}"></span>{stati[statoDi(c)] ?? c.status}</span>
      </button>
    {/each}
    {#if admin}
      <button
        class="tratteggio"
        class:scelta={!corrente}
        onclick={() => {
          apri('');
          void mostraDettaglio();
        }}
      >
        <Icon name="plus" size={20} />Aggiungi connettore
      </button>
    {/if}
  </aside>

  <section class="scheda">
    {#if !tipo}
      <h2>Catalogo</h2>
      <p class="nota">
        {admin ? 'Scegli il servizio da collegare.' : 'Solo un amministratore può aggiungere connettori.'}
      </p>
      {#if !catalogo.length}<p>Non ci sono connettori disponibili.</p>{/if}
      <div class="catalogo">
        {#each catalogo as c (c.type)}
          {@const presente = !c.multiple && elenco.some((e) => e.type === c.type)}
          <button class="voce" disabled={!admin || presente} onclick={() => apri(c.type)}>
            <span class="riga-voce">
              <Icon name={icone[c.type] ?? 'settings'} size={20} />
              <strong>{c.name}</strong>
            </span>
            <span>{presente ? 'Già aggiunto.' : primaFrase(c.description)}</span>
          </button>
        {/each}
      </div>
    {:else}
      <div class="testa-scheda">
        <span class="icona-tonda"><Icon name={icone[tipo] ?? 'settings'} size={24} /></span>
        {#if admin}
          <input
            class="nome"
            form="impostazioni"
            aria-label="Nome connettore"
            placeholder={schema?.name ?? ''}
            bind:value={nome}
          />
          <label class="spunta"><input type="checkbox" form="impostazioni" bind:checked={attivo} />Attivo</label>
        {:else}
          <h2>{corrente?.name}</h2>
        {/if}
      </div>

      {#if aperto}
        <div class="stato-riga">
          <span class="stato"><span class="punto {punti[statoDi(aperto)] ?? ''}"></span>{stati[statoDi(aperto)] ?? aperto.status}</span>
          {#if aperto.last_refresh_at}<span class="nota">Ultimo aggiornamento {ora(aperto.last_refresh_at)}</span>{/if}
          {#if admin}
            <button class="leggero" onclick={() => esegui(() => aggiorna(aperto!), 'Connettore aggiornato.')}>
              Aggiorna ora
            </button>
          {/if}
        </div>
        {#if aperto.last_error}
          <div class="blocco guasto">
            <p class="errore">{aperto.last_error}</p>
            {#if aperto.next_retry_at}<p class="nota">Nuovo tentativo il {ora(aperto.next_retry_at)}.</p>{/if}
          </div>
        {/if}
      {/if}

      {#if admin && aperto}
        {@const c = aperto}
        {#if c.type === 'telegram' && dati[c.id]}
          {@const t = dati[c.id] as { bot: string; pair_code: string; chats: Array<{ id: number; name: string }> }}
          <h2 class="sezione">Chat collegate</h2>
          <p class="nota">
            Per collegare una chat scrivi <strong>{t.pair_code}</strong> a @{t.bot}. In un gruppo scrivi
            <strong>/abbina {t.pair_code}</strong>; in un canale, dove il bot deve essere amministratore, pubblica il codice.
          </p>
          {#each t.chats as chat (chat.id)}
            <div class="blocco chat">
              <Icon name="chat" size={20} />
              <span><strong>{chat.name}</strong> <small>{chat.id}</small></span>
              <button
                class="leggero"
                aria-label="Manda una prova a {chat.name}"
                onclick={() => esegui(() => aziona(c, 'send_message', { text: 'Prova da LUMA', chat_id: chat.id }), 'Messaggio inviato.')}
              >
                Prova
              </button>
              <button
                class="leggero pericolo"
                aria-label="Scollega {chat.name}"
                onclick={() => esegui(() => aziona(c, 'forget_chat', { chat_id: chat.id }))}
              >
                Scollega
              </button>
            </div>
          {:else}
            <p class="nota">Nessuna chat collegata.</p>
          {/each}
          <form
            class="aggiungi-chat"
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
            <button type="submit"><Icon name="plus" size={18} />Collega la chat</button>
          </form>
          {#if t.chats.length}
            <div class="azioni">
              <button onclick={() => esegui(() => aziona(c, 'send_message', { text: 'Prova da LUMA' }), 'Messaggio inviato.')}>
                Manda un messaggio di prova a tutte
              </button>
              <button onclick={() => esegui(() => aziona(c, 'send_photo', { text: 'Prova da LUMA' }), 'Foto inviata.')}>
                <Icon name="camera" size={18} />Manda una foto di prova a tutte
              </button>
            </div>
          {/if}
        {:else if conAccesso.includes(c.type) && diretta.valore?.connectors[c.id]?.data}
          {@const s = diretta.valore.connectors[c.id].data as { login_url: string | null; redirect_uri: string; events?: unknown[] }}
          {#if s.login_url}
            <h2 class="sezione">Accesso</h2>
            <p class="nota">Nell’app del servizio l’indirizzo di ritorno deve essere <strong>{s.redirect_uri}</strong>.</p>
            <a class="pulsante primario" href={s.login_url}>Accedi a {nomiAccesso[c.type]}</a>
            <form
              class="aggiungi-chat"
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
            <h2 class="sezione">Accesso</h2>
            <p>Collegato: {s.events.length} eventi letti. Si vedono e si modificano nella pagina <a href="#/calendario">Calendario</a>.</p>
          {/if}
        {:else if c.type !== 'telegram'}
          <div class="titolo-sezione">
            <h2 class="sezione">Dati letti</h2>
            <button class="leggero" onclick={() => esegui(() => leggiDati(c.id))}>Mostra i dati</button>
          </div>
          {#if dati[c.id]}<pre class="blocco">{JSON.stringify(dati[c.id], null, 2)}</pre>{/if}
        {/if}
      {/if}

      {#if admin && schema}
        {#key corrente?.id ?? tipo}
          <form
            id="impostazioni"
            onsubmit={(e) => {
              e.preventDefault();
              esegui(salva, 'Connettore salvato.');
            }}
          >
            <h2 class="sezione">Impostazioni</h2>
            <p class="nota">{schema.description}</p>
            {#if conAccesso.includes(tipo) && !corrente}
              <p class="nota ritorno">Indirizzo di ritorno: <strong>{indirizzoRitorno}</strong></p>
            {/if}
            <div class="modulo-piatto">
              <ModuloSchema
                schema={schema.config_schema}
                valore={config}
                {adatta}
                onchange={(v) => (config = v as Record<string, unknown>)}
              />
            </div>
            {#if campiSegreti.length}
              <h2 class="sezione">Credenziali</h2>
              <p class="nota">Non si possono rileggere dopo il salvataggio.</p>
              {#each campiSegreti as k (k)}
                {#if k !== 'refresh_token'}
                  <label class="campo">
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
                  </label>
                {/if}
                {#if corrente?.secrets_set.includes(k)}
                  <label class="spunta"><input type="checkbox" value={k} bind:group={rimuovi} />Cancella “{nomiSegreti[k] ?? k}”</label>
                {/if}
              {/each}
            {/if}
            <div class="azioni piede">
              {#if corrente}
                <button
                  type="button"
                  class="pericolo"
                  onclick={() => confirm('Eliminare il connettore?') && esegui(() => elimina(corrente!))}
                >
                  Elimina connettore
                </button>
              {:else}
                <button type="button" onclick={() => apri('')}>Annulla</button>
              {/if}
              <button class="primario" type="submit"><Icon name="check" size={18} />Salva connettore</button>
            </div>
          </form>
        {/key}
      {/if}
    {/if}
  </section>
</fieldset>

<style>
  .riga-voce {
    display: flex;
    align-items: center;
    gap: 10px;
    color: var(--luma-accent-light);
  }
  .riga-voce > strong {
    color: var(--luma-text);
  }
  .colonna .stato {
    padding-left: 30px;
  }
  .catalogo {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));
    gap: 10px;
    margin-top: 12px;
  }
  .catalogo .voce {
    justify-content: start;
    background: var(--luma-alpha-text-8);
  }
  .catalogo .voce > span:last-child {
    padding-left: 30px;
  }
  .stato-riga {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 14px;
    font-weight: 600;
  }
  .stato-riga > button {
    margin-left: auto;
  }
  #impostazioni {
    margin-top: 22px;
  }
  .guasto {
    margin-top: 10px;
  }
  .guasto p {
    margin: 0;
  }
  .titolo-sezione {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-top: 22px;
  }
  .titolo-sezione > h2.sezione {
    margin: 0;
  }
  .chat {
    display: flex;
    align-items: center;
    gap: 10px;
    padding-block: 6px;
    color: var(--luma-accent-light);
  }
  .chat > span {
    flex: 1;
    min-width: 0;
    color: var(--luma-text);
  }
  .chat > button {
    padding-inline: 8px;
  }
  .chat small {
    display: block;
    color: var(--luma-alpha-text-60);
  }
  .ritorno {
    margin: 0 0 12px;
  }
  @media (max-width: 500px) {
    .icona-tonda,
    .chat > :global(.icona) {
      display: none;
    }
  }
  .aggiungi-chat {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: 0 10px;
    margin-top: 12px;
  }
  .aggiungi-chat > label {
    flex: 1 1 280px;
  }
  .aggiungi-chat > button {
    margin-bottom: 12px;
  }
  pre.blocco {
    max-height: 320px;
    overflow: auto;
  }
</style>
