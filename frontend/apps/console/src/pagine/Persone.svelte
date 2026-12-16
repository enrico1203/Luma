<script lang="ts">
  import { CodiceQr } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  let { utente }: { utente: S<'MeOut'> } = $props();
  let profilo = $state(''),
    attuale = $state(''),
    nuova = $state('');
  let persone = $state<S<'UserOut'>[]>([]),
    sessioni = $state<S<'SessionOut'>[]>([]);
  let dispositivi = $state<S<'DeviceOut'>[]>([]),
    chiavi = $state<S<'ApiKeyOut'>[]>([]);
  let id = $state(''),
    nome = $state(''),
    username = $state(''),
    password = $state('');
  let ruolo = $state<NonNullable<S<'UserCreate'>['role']>>('member'),
    attivo = $state(true);
  let permessi = $state<string[]>([]);
  let etichetta = $state(''),
    chiave = $state(''),
    qr = $state(''),
    scadenza = $state('');
  const { stato, esegui } = operazione(carica);

  async function carica() {
    const me = (await api.GET('/api/v1/users/me')).data!;
    profilo = me.display_name ?? me.username;
    sessioni = (await api.GET('/api/v1/sessions')).data!.items;
    chiavi = (await api.GET('/api/v1/api-keys')).data!.items;
    if (utente.role === 'admin') {
      persone = (await api.GET('/api/v1/users')).data!.items;
      dispositivi = (await api.GET('/api/v1/devices')).data!.items;
    }
  }
  function apri(p?: S<'UserOut'>) {
    id = p?.id ?? '';
    nome = p?.display_name ?? '';
    username = p?.username ?? '';
    password = '';
    ruolo = p && p.role !== 'display' ? p.role : 'member';
    attivo = p?.active ?? true;
    permessi = p?.allowed_device_ids ?? [];
  }
  async function salva() {
    const body = {
      display_name: nome.trim() || username,
      role: ruolo,
      allowed_device_ids: ruolo === 'guest' ? permessi : [],
    };
    if (id)
      await api.PATCH('/api/v1/users/{user_id}', {
        params: { path: { user_id: id } },
        body: { ...body, active: attivo, password: password || undefined },
      });
    else await api.POST('/api/v1/users', { body: { ...body, username, password } });
    apri();
    await carica();
  }
  async function abbina() {
    const p = (await api.POST('/api/v1/auth/pairing', { body: {} })).data!;
    qr = p.qr_payload;
    scadenza = p.expires_at;
  }
  $effect(() => {
    if (!qr) return;
    const timer = setTimeout(() => (qr = ''), Math.max(0, Date.parse(scadenza) - Date.now()));
    return () => clearTimeout(timer);
  });
  async function creaChiave() {
    chiave = (await api.POST('/api/v1/api-keys', { body: { name: etichetta.trim() } })).data!.key;
    etichetta = '';
    await carica();
  }
</script>

<h1>Persone</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <h2>Il mio profilo</h2>
    <label class="campo">Nome visualizzato<input bind:value={profilo} /></label>
    <button
      disabled={!profilo.trim()}
      onclick={() =>
        esegui(() => api.PATCH('/api/v1/users/me', { body: { display_name: profilo.trim() } }), 'Nome aggiornato.')}
    >
      Salva nome
    </button>
    <div class="azioni">
      <input
        aria-label="Password attuale"
        type="password"
        placeholder="Password attuale"
        autocomplete="current-password"
        bind:value={attuale}
      />
      <input
        aria-label="Nuova password"
        type="password"
        placeholder="Nuova password"
        autocomplete="new-password"
        bind:value={nuova}
      />
      <button
        disabled={!attuale || nuova.length < 8}
        onclick={() =>
          esegui(async () => {
            await api.POST('/api/v1/users/me/password', { body: { current_password: attuale, new_password: nuova } });
            attuale = nuova = '';
          }, 'Password aggiornata.')}
      >
        Cambia password
      </button>
    </div>
  </section>
  {#if utente.role === 'admin'}
    <section class="scheda">
      <h2>Account della casa</h2>
      {#each persone as p}
        {@const params = { path: { user_id: p.id } }}
        <div class="azioni">
          <strong>{p.username}</strong>
          {p.active ? '' : 'Disattivato'}
          {#if p.role !== 'display' && p.id !== utente.user?.id}
            <button
              onclick={() => esegui(async () => apri((await api.GET('/api/v1/users/{user_id}', { params })).data!))}
            >
              Modifica
            </button>
            <button
              class="pericolo"
              onclick={() =>
                confirm('Eliminare l’account di ' + p.username + '?') &&
                esegui(async () => {
                  await api.DELETE('/api/v1/users/{user_id}', { params });
                  apri();
                  await carica();
                })}
            >
              Elimina
            </button>
          {/if}
        </div>
      {/each}
      <h3>{id ? 'Modifica account' : 'Aggiungi una persona'}</h3>
      <label class="campo">Nome utente<input disabled={!!id} bind:value={username} /></label>
      <label class="campo">Nome della persona<input bind:value={nome} /></label>
      <label class="campo">
        Password {id ? '(lascia vuoto per mantenerla)' : '(almeno 8 caratteri)'}<input
          type="password"
          autocomplete="new-password"
          bind:value={password}
        />
      </label>
      <label class="campo">
        Ruolo<select bind:value={ruolo}>
          <option value="member">Persona di casa</option><option value="guest">Ospite</option><option value="admin">
            Amministratore
          </option>
        </select>
      </label>
      {#if ruolo === 'guest'}
        <p>Dispositivi consentiti</p>
        <div class="azioni">
          {#each dispositivi as d}<label>
              <input type="checkbox" value={d.id} bind:group={permessi} />{d.name}
            </label>{/each}
        </div>
      {/if}
      <div class="azioni">
        {#if id}<label><input type="checkbox" bind:checked={attivo} />Attivo</label><button onclick={() => apri()}>
            Annulla
          </button>{/if}
        <button
          class="primario"
          disabled={username.trim().length < 2 || ((!id || !!password) && password.length < 8)}
          onclick={() => esegui(salva, 'Account salvato.')}
        >
          Salva account
        </button>
      </div>
    </section>
  {/if}
  <section class="scheda">
    <h2>Dispositivi collegati</h2>
    {#each sessioni.filter((s) => !s.revoked) as s}
      <div class="azioni">
        {s.device_name}
        {#if s.current}
          · Questa sessione
        {:else}<button
            onclick={() =>
              confirm('Scollegare il dispositivo?') &&
              esegui(async () => {
                await api.DELETE('/api/v1/sessions/{session_id}', { params: { path: { session_id: s.id } } });
                await carica();
              })}
          >
            Scollega
          </button>{/if}
      </div>
    {/each}
    {#if utente.permissions.includes('pairing.create')}
      {#if qr}<p>Inquadra il codice entro le {new Date(scadenza).toLocaleTimeString('it')}.</p>
        <CodiceQr testo={qr} etichetta="Codice monouso per l’iPhone" lato={246} />
        <button onclick={() => (qr = '')}>Nascondi</button>
      {:else}<button onclick={() => esegui(abbina)}>Collega iPhone</button>{/if}
    {/if}
  </section>
  <section class="scheda">
    <h2>Chiavi API</h2>
    {#each chiavi as c}
      <div class="azioni">
        {c.name} · {c.prefix}
        <button
          onclick={() =>
            confirm('Revocare questa chiave?') &&
            esegui(async () => {
              await api.DELETE('/api/v1/api-keys/{key_id}', { params: { path: { key_id: c.id } } });
              chiave = '';
              await carica();
            })}
        >
          Revoca
        </button>
      </div>
    {/each}
    {#if chiave}
      <p>Copia ora la chiave. Non potrai più visualizzarla.</p>
      <code>{chiave}</code>
      <button onclick={() => (chiave = '')}>Nascondi</button>
    {:else}
      <div class="azioni">
        <input aria-label="Nome chiave" placeholder="Nome chiave" bind:value={etichetta} /><button
          disabled={!etichetta.trim()}
          onclick={() => esegui(creaChiave)}
        >
          Crea chiave
        </button>
      </div>
    {/if}
  </section>
</fieldset>
