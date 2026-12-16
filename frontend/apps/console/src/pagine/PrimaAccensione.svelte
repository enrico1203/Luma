<script lang="ts">
  import { untrack } from 'svelte';
  import { ApiError, type S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import Rete from '../componenti/Rete.svelte';

  let { iniziale, oncontinua, onesci }: {
    iniziale: S<'SetupOut'>;
    oncontinua: () => void;
    onesci: () => void;
  } = $props();

  const dati = untrack(() => iniziale);
  const titoli = ['Crea il tuo account', 'Casa e rete', 'Posizione', 'Accesso da fuori casa'];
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
</script>

<main>
  <header><span>LUMA</span>
    {#if dati.has_admin}<button disabled={attesa} onclick={onesci}>Esci</button>{/if}
  </header>
  <p class="nota">Prima accensione · Passo {passo + 1} di {titoli.length}</p>
  <h1>{titoli[passo]}</h1>
  <div class="passi" aria-hidden="true">
    {#each titoli as titolo, i}<div class:attivo={i <= passo}></div>{/each}
  </div>
  {#if passo === 1}
    <details class="scheda"><summary>Configura il WiFi dell’hub</summary><Rete /></details>
  {/if}
  <form class="scheda" onsubmit={(e) => {
    e.preventDefault();
    esegui([crea, salvaCasa, cerca, termina][passo]);
  }}>
    <fieldset disabled={attesa}>
      {#if passo === 0}
        <p>Con questo account potrai amministrare l’hub e aggiungere altre persone.</p>
        <label class="campo">Nome utente<input required minlength="2" maxlength="32" autocomplete="username" bind:value={username} /></label>
        <label class="campo">Password (almeno 8 caratteri)<input required type="password" minlength="8" maxlength="256" autocomplete="new-password" bind:value={password} /></label>
        <button class="primario">Crea account</button>
        <button type="button" onclick={oncontinua}>Ho già un account</button>
      {:else if passo === 1}
        <label class="campo">Nome della casa<input maxlength="64" bind:value={casa} /></label>
        <label class="campo">Lingua dell’hub<select bind:value={lingua}><option value="it">Italiano</option><option value="en">Inglese</option></select></label>
        <button class="primario">Continua</button>
      {:else if passo === 2}
        <p>Il comune serve per il meteo e gli orari di alba e tramonto. La ricerca usa Open-Meteo.</p>
        {#if posizione}<p>Posizione salvata · {posizione.name ?? [posizione.latitude, posizione.longitude].join(', ')}</p>{/if}
        <label class="campo">Comune<input required maxlength="64" minlength="2" bind:value={comune} oninput={() => risultati = null} /></label>
        <button class="primario">Cerca</button>
        {#if risultati}
          {#each risultati as luogo}
            <button type="button" class="luogo" onclick={() => esegui(() => scegli(luogo))}>
              {luogo.name}{luogo.region ? ' · ' + luogo.region : ''} ({luogo.latitude}, {luogo.longitude})
            </button>
          {:else}<p role="status">Nessun comune trovato.</p>{/each}
        {/if}
        <button type="button" onclick={() => { errore = ''; passo = 3; }}>{posizione ? 'Mantieni la posizione' : 'Salta per ora'}</button>
      {:else}
        {#if configurato}
          <p>Il tunnel Cloudflare è già configurato.</p>
        {:else}
          <p>Per usare LUMA fuori casa, inserisci il token del tunnel Cloudflare. Puoi lasciarlo vuoto e configurarlo in seguito.</p>
          <label class="campo">Token del tunnel<input type="password" minlength="50" maxlength="4096" autocomplete="off" bind:value={token} /></label>
        {/if}
        <button class="primario">Concludi la configurazione</button>
      {/if}
      {#if passo > 1}
        <button type="button" onclick={() => { errore = ''; passo--; }}>Indietro</button>
      {/if}
    </fieldset>
    {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
  </form>
</main>

<style>
  main { max-width: 560px; margin: 6vh auto; padding: 16px; }
  header { display: flex; justify-content: space-between; align-items: center; }
  header span { font: 22px var(--luma-font-marchio); color: var(--luma-accent); }
  .passi { display: flex; gap: 6px; margin: 20px 0; }
  .passi div { flex: 1; height: 5px; background: var(--luma-alpha-text-14); border-radius: 6px; }
  .passi .attivo { background: var(--luma-accent); }
  fieldset { border: none; padding: 0; margin: 0; min-width: 0; }
  fieldset p:first-child { margin-top: 0; }
  button { margin: 4px 0; }
  .luogo { display: block; width: 100%; text-align: left; }
  summary { cursor: pointer; font-weight: 700; }
</style>
