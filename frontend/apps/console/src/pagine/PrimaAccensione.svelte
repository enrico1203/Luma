<script lang="ts">
  import { untrack } from 'svelte';
  import { ApiError, type S } from '@luma/api-client';
  import { Icon } from '@luma/ui';
  import { api } from '../lib/api.svelte';
  import Rete from '../componenti/Rete.svelte';

  let { iniziale, oncontinua, onesci }: {
    iniziale: S<'SetupOut'>;
    oncontinua: () => void;
    onesci: () => void;
  } = $props();

  const dati = untrack(() => iniziale);
  const titoli = ['Crea il tuo account', 'Casa e rete', 'Posizione', 'Accesso da fuori casa'];
  const descrizioni = [
    'Con questo account potrai amministrare l’hub e aggiungere altre persone.',
    'Il nome compare sul display e nei messaggi.',
    'Il comune serve per il meteo e gli orari di alba e tramonto. La ricerca usa Open-Meteo.',
    'Il tunnel Cloudflare permette di usare LUMA anche fuori casa.',
  ];
  const lingue = [
    { valore: 'it', nome: 'Italiano' },
    { valore: 'en', nome: 'Inglese' },
  ];
  let passo = $state(dati.has_admin ? 1 : 0);
  let username = $state('');
  let password = $state('');
  let casa = $state(dati.home_name ?? '');
  let lingua = $state(dati.language);
  let comune = $state('');
  let risultati = $state<S<'Place'>[] | null>(null);
  let posizione = $state(dati.location);
  let token = $state('');
  let attesa = $state(false);
  let errore = $state('');

  async function esegui(azione: () => Promise<void>) {
    if (attesa) return;
    attesa = true;
    errore = '';
    try {
      await azione();
    } catch (e) {
      errore = e instanceof ApiError ? e.message : 'Connessione interrotta. Riprova.';
    } finally {
      attesa = false;
    }
  }

  async function crea() {
    await api.POST('/api/v1/setup/admin', {
      body: { username: username.trim(), password, use_cookies: true, device_name: 'Console web' },
    });
    password = '';
    oncontinua();
  }

  async function salvaCasa() {
    await api.PUT('/api/v1/setup/general', { body: { language: lingua, home_name: casa.trim() } });
    passo = 2;
  }

  async function cerca() {
    risultati = null;
    const { data } = await api.GET('/api/v1/setup/places', { params: { query: { q: comune.trim() } } });
    risultati = data!.items;
  }

  async function scegli({ name, latitude, longitude }: S<'Place'>) {
    const { data } = await api.PUT('/api/v1/setup/location', { body: { name, latitude, longitude } });
    posizione = data!.location;
    passo = 3;
  }

  let configurato = $state(dati.tunnel_configured);
  async function termina() {
    if (token) {
      await api.PUT('/api/v1/setup/tunnel', { body: { token: token.trim() } });
      token = '';
      configurato = true;
    }
    await api.POST('/api/v1/setup/complete');
    oncontinua();
  }

  function indietro() {
    errore = '';
    passo--;
  }
</script>

<main>
  <header>
    <span class="marchio">LUMA</span>
    {#if dati.has_admin}<button class="leggero" disabled={attesa} onclick={onesci}>Esci</button>{/if}
  </header>

  <form
    class="scheda"
    onsubmit={(e) => {
      e.preventDefault();
      esegui([crea, salvaCasa, cerca, termina][passo]);
    }}
  >
    <div class="testa">
      <span class="nota">Prima accensione · Passo {passo + 1} di {titoli.length}</span>
      <div class="passi" aria-hidden="true">
        {#each titoli as titolo, i (titolo)}<div class:fatto={i < passo} class:attivo={i === passo}></div>{/each}
      </div>
    </div>
    <h1>{titoli[passo]}</h1>
    <p class="nota descrizione">{descrizioni[passo]}</p>

    <fieldset disabled={attesa}>
      {#if passo === 0}
        <label class="campo">
          Nome utente<input required minlength="2" maxlength="32" autocomplete="username" bind:value={username} />
        </label>
        <label class="campo">
          Password (almeno 8 caratteri)<input
            required
            type="password"
            minlength="8"
            maxlength="256"
            autocomplete="new-password"
            bind:value={password}
          />
        </label>
        <div class="azioni piede">
          <button type="button" class="indietro" onclick={oncontinua}>Ho già un account</button>
          <button class="primario">Crea account</button>
        </div>
      {:else if passo === 1}
        <label class="campo">Nome della casa<input maxlength="64" bind:value={casa} /></label>
        <fieldset class="scelte">
          <legend>Lingua dell’hub</legend>
          {#each lingue as l (l.valore)}
            <button type="button" aria-pressed={lingua === l.valore} onclick={() => (lingua = l.valore)}>{l.nome}</button>
          {/each}
        </fieldset>
        <div class="azioni piede">
          <button class="primario">Continua<Icon name="chevronRight" size={18} /></button>
        </div>
      {:else if passo === 2}
        {#if posizione}
          <div class="blocco salvata">
            <Icon name="check" size={20} />
            <span>Posizione salvata · {posizione.name ?? [posizione.latitude, posizione.longitude].join(', ')}</span>
          </div>
        {/if}
        <div class="cerca">
          <label class="campo">
            Comune<input required maxlength="64" minlength="2" bind:value={comune} oninput={() => (risultati = null)} />
          </label>
          <button class="primario">Cerca</button>
        </div>
        {#if risultati}
          <div class="luoghi">
            {#each risultati as luogo, i (i)}
              <button type="button" class="voce" onclick={() => esegui(() => scegli(luogo))}>
                <strong>{luogo.name}</strong>
                <span>{luogo.region ? luogo.region + ' · ' : ''}{luogo.latitude}, {luogo.longitude}</span>
              </button>
            {:else}<p class="nota" role="status">Nessun comune trovato.</p>{/each}
          </div>
        {/if}
        <div class="azioni piede">
          <button type="button" class="indietro" onclick={indietro}>Indietro</button>
          <button
            type="button"
            onclick={() => {
              errore = '';
              passo = 3;
            }}
          >
            {posizione ? 'Mantieni la posizione' : 'Salta per ora'}
          </button>
        </div>
      {:else}
        {#if configurato}
          <div class="blocco salvata">
            <Icon name="check" size={20} /><span>Il tunnel Cloudflare è già configurato.</span>
          </div>
        {:else}
          <label class="campo">
            Token del tunnel<input type="password" minlength="50" maxlength="4096" autocomplete="off" bind:value={token} />
          </label>
          <p class="nota">Puoi lasciarlo vuoto e configurarlo in seguito.</p>
        {/if}
        <div class="azioni piede">
          <button type="button" class="indietro" onclick={indietro}>Indietro</button>
          <button class="primario"><Icon name="check" size={18} />Concludi la configurazione</button>
        </div>
      {/if}
    </fieldset>
    {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
  </form>

  {#if passo === 1}
    <details class="scheda wifi">
      <summary>
        <Icon name="wifi" size={20} /><span class="testo">Configura il WiFi dell’hub</span>
        <Icon name="chevronRight" size={18} class="freccia" />
      </summary>
      <p class="nota">Facoltativo se l’hub è collegato con il cavo.</p>
      <Rete />
    </details>
  {/if}
</main>

<style>
  main {
    box-sizing: border-box;
    max-width: 560px;
    margin: 0 auto;
    padding: 6vh 16px 24px;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    min-height: var(--luma-tocco);
    margin-bottom: 16px;
  }
  .marchio {
    font: 32px var(--luma-font-marchio);
    color: var(--luma-accent);
  }
  .testa {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 14px;
  }
  .passi {
    display: flex;
    gap: 6px;
  }
  .passi div {
    width: 28px;
    height: 6px;
    border-radius: 3px;
    background: var(--luma-alpha-text-14);
  }
  .passi .fatto,
  .passi .attivo {
    background: var(--luma-accent);
  }
  .passi .attivo {
    width: 44px;
  }
  h1 {
    margin: 0;
  }
  .descrizione {
    margin: 4px 0 20px;
  }
  fieldset {
    border: none;
    padding: 0;
    margin: 0;
    min-width: 0;
  }
  .piede > .indietro {
    margin-right: auto;
    background: none;
  }
  .salvata {
    display: flex;
    align-items: center;
    gap: 10px;
    color: var(--luma-accent-light);
  }
  .salvata span {
    color: var(--luma-text);
    font-weight: 600;
  }
  .cerca {
    display: flex;
    align-items: end;
    gap: 10px;
  }
  .cerca .campo {
    flex: 1;
  }
  .cerca button {
    margin-bottom: 12px;
  }
  .luoghi {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .luoghi .voce {
    background: var(--luma-alpha-text-8);
  }
  .wifi summary {
    display: flex;
    align-items: center;
    gap: 10px;
    list-style: none;
  }
  .wifi summary::-webkit-details-marker {
    display: none;
  }
  .wifi summary :global(.icona) {
    color: var(--luma-accent-light);
  }
  .wifi summary > .testo {
    flex: 1;
  }
  /* il chevron gira quando il riquadro è aperto, come nel registro di Sistema */
  .wifi summary > :global(.freccia) {
    color: var(--luma-alpha-text-60);
    transition: transform 150ms ease-out;
  }
  .wifi[open] summary > :global(.freccia) {
    transform: rotate(90deg);
  }
  .wifi > .nota {
    margin: 8px 0 12px;
  }
</style>
