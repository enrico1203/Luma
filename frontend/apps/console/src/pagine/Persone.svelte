<script lang="ts">
  import { CodiceQr, Icon } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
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

  const ruoli: Record<S<'UserOut'>['role'], string> = {
    admin: 'Amministratore',
    member: 'Persona di casa',
    guest: 'Ospite',
    display: 'Display',
  };
  const scelteRuolo = ['member', 'guest', 'admin'] as const;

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
  async function elimina() {
    await api.DELETE('/api/v1/users/{user_id}', { params: { path: { user_id: id } } });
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
  const quando = (iso: string) =>
    new Date(iso).toLocaleString('it', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
</script>

<h1>Persone</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <div class="testa-scheda">
      <h2>Il mio profilo</h2>
      <span class="etichetta accesa">{ruoli[utente.role]}</span>
    </div>
    <div class="profilo">
      <div>
        <h2 class="sezione">Nome</h2>
        <p class="nota">Compare sul display e nei messaggi.</p>
        <label class="campo">Nome visualizzato<input bind:value={profilo} /></label>
        <button
          disabled={!profilo.trim()}
          onclick={() =>
            esegui(() => api.PATCH('/api/v1/users/me', { body: { display_name: profilo.trim() } }), 'Nome aggiornato.')}
        >
          Salva nome
        </button>
      </div>
      <div>
        <h2 class="sezione">Password</h2>
        <p class="nota">La nuova password deve avere almeno 8 caratteri.</p>
        <div class="griglia-campi">
          <label class="campo">
            Password attuale<input type="password" autocomplete="current-password" bind:value={attuale} />
          </label>
          <label class="campo">
            Nuova password<input type="password" autocomplete="new-password" bind:value={nuova} />
          </label>
        </div>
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
    </div>
  </section>

  {#if utente.role === 'admin'}
    <h2 class="parte">Account della casa</h2>
    <p class="nota">Chi può usare LUMA e con quale ruolo. Gli ospiti comandano solo i dispositivi scelti.</p>
    <div class="due-colonne">
      <div class="colonna">
        {#each persone as p (p.id)}
          {@const riga = p.username + ' · ' + (p.active ? ruoli[p.role] : 'Disattivato')}
          {#if p.role !== 'display' && p.id !== utente.user?.id}
            <button
              class="voce"
              class:scelta={id === p.id}
              aria-current={id === p.id}
              onclick={async () => {
                await esegui(async () =>
                  apri((await api.GET('/api/v1/users/{user_id}', { params: { path: { user_id: p.id } } })).data!),
                );
                void mostraDettaglio();
              }}
            >
              <strong>{p.display_name || p.username}</strong>
              <span>{riga}</span>
            </button>
          {:else}
            <div class="voce fissa">
              <strong>{p.display_name || p.username}</strong>
              <span>{p.id === utente.user?.id ? riga + ' · Tu' : riga}</span>
            </div>
          {/if}
        {/each}
        <button
          class="tratteggio"
          class:scelta={!id}
          onclick={() => {
            apri();
            void mostraDettaglio();
          }}
        >
          <Icon name="plus" size={20} />Aggiungi una persona
        </button>
      </div>

      <section class="scheda">
        <div class="testa-scheda">
          <h2>{id ? 'Modifica account' : 'Aggiungi una persona'}</h2>
          {#if id}<label class="spunta"><input type="checkbox" bind:checked={attivo} />Attivo</label>{/if}
        </div>
        <div class="griglia-campi">
          <label class="campo">Nome utente<input disabled={!!id} autocomplete="off" bind:value={username} /></label>
          <label class="campo">Nome della persona<input bind:value={nome} /></label>
          <label class="campo">
            Password {id ? '(lascia vuoto per mantenerla)' : '(almeno 8 caratteri)'}<input
              type="password"
              autocomplete="new-password"
              bind:value={password}
            />
          </label>
        </div>
        <fieldset class="scelte">
          <legend>Ruolo</legend>
          {#each scelteRuolo as r (r)}
            <button aria-pressed={ruolo === r} onclick={() => (ruolo = r)}>{ruoli[r]}</button>
          {/each}
        </fieldset>
        {#if ruolo === 'guest'}
          <h2 class="sezione">Dispositivi consentiti</h2>
          <p class="nota">L’ospite vede e comanda solo questi.</p>
          <div class="permessi">
            {#each dispositivi as d (d.id)}
              <label class="pillola"><input type="checkbox" value={d.id} bind:group={permessi} />{d.name}</label>
            {:else}
              <p class="nota">Nessun dispositivo collegato.</p>
            {/each}
          </div>
        {/if}
        <div class="azioni piede">
          {#if id}
            <button
              class="pericolo"
              onclick={() => confirm('Eliminare l’account di ' + username + '?') && esegui(elimina)}
            >
              Elimina account
            </button>
            <button onclick={() => apri()}>Annulla</button>
          {/if}
          <button
            class="primario"
            disabled={username.trim().length < 2 || ((!id || !!password) && password.length < 8)}
            onclick={() => esegui(salva, 'Account salvato.')}
          >
            <Icon name="check" size={18} />Salva account
          </button>
        </div>
      </section>
    </div>
  {/if}

  <div class="affiancate">
    <section class="scheda">
      <h2>Dispositivi collegati</h2>
      <p class="nota">Browser e iPhone con cui hai fatto l’accesso.</p>
      <ul class="righe">
        {#each sessioni.filter((s) => !s.revoked) as s (s.id)}
          <li class="riga">
            <div class="testo">
              <strong>{s.device_name}</strong>
              <span class="nota">{s.current ? 'Questa sessione' : 'Ultimo uso ' + quando(s.last_used_at)}</span>
            </div>
            {#if !s.current}
              <button
                class="leggero"
                onclick={() =>
                  confirm('Scollegare il dispositivo?') &&
                  esegui(async () => {
                    await api.DELETE('/api/v1/sessions/{session_id}', { params: { path: { session_id: s.id } } });
                    await carica();
                  })}
              >
                Scollega
              </button>
            {/if}
          </li>
        {/each}
      </ul>
      {#if utente.permissions.includes('pairing.create')}
        {#if qr}
          <div class="blocco qr">
            <CodiceQr testo={qr} etichetta="Codice monouso per l’iPhone" lato={220} />
            <p class="nota">Inquadralo con l’app LUMA entro le {new Date(scadenza).toLocaleTimeString('it')}.</p>
            <button class="leggero" onclick={() => (qr = '')}>Nascondi</button>
          </div>
        {:else}
          <button class="tratteggio" onclick={() => esegui(abbina)}><Icon name="plus" size={20} />Collega iPhone</button>
        {/if}
      {/if}
    </section>

    <section class="scheda">
      <h2>Chiavi API</h2>
      <p class="nota">Per i programmi che usano LUMA al posto tuo.</p>
      {#if chiavi.length}
        <ul class="righe">
          {#each chiavi as c (c.id)}
            <li class="riga">
              <div class="testo">
                <strong>{c.name}</strong>
                <code class="nota">{c.prefix}…</code>
              </div>
              <button
                class="leggero"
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
            </li>
          {/each}
        </ul>
      {/if}
      {#if chiave}
        <div class="blocco">
          <div class="blocco-titolo"><Icon name="check" size={20} /><strong>Copia ora la chiave</strong></div>
          <code class="chiave">{chiave}</code>
          <p class="nota">Non potrai più visualizzarla.</p>
          <button onclick={() => (chiave = '')}>Nascondi</button>
        </div>
      {:else}
        <div class="nuova-chiave">
          <label class="campo">Nome chiave<input placeholder="Per esempio Home Assistant" bind:value={etichetta} /></label>
          <button disabled={!etichetta.trim()} onclick={() => esegui(creaChiave)}>Crea chiave</button>
        </div>
      {/if}
    </section>
  </div>
</fieldset>

<style>
  /* nome e password affiancati, uno sotto l'altro su telefono */
  .profilo {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr));
    gap: 8px 32px;
  }
  .profilo > div > h2.sezione {
    margin-top: 6px;
  }
  h2.parte {
    margin: 28px 0 2px;
  }
  h2.parte + .nota {
    margin: 0 0 14px;
  }
  .voce.fissa {
    background: none;
    box-shadow: inset 0 0 0 1px var(--luma-alpha-text-14);
  }
  .permessi {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .affiancate h2 + .nota {
    margin: -8px 0 12px;
  }
  .qr {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    gap: 6px;
  }
  .chiave {
    display: block;
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--luma-surface);
    font-size: 13px;
  }
  .nuova-chiave {
    display: flex;
    align-items: end;
    gap: 10px;
  }
  .nuova-chiave .campo {
    flex: 1;
  }
  .nuova-chiave button {
    margin-bottom: 12px;
  }
</style>
