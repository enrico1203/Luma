<script lang="ts">
  // Console web: accesso, barra laterale con le sezioni, pagina scelta.
  import { onMount } from 'svelte';
  import { Icon, type NomeIcona } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api, stato } from './lib/api.svelte';
  import { pagine, rotta } from './lib/rotte.svelte';
  import { avvio } from './lib/avvio';
  import PrimaAccensione from './pagine/PrimaAccensione.svelte';
  import Accesso from './pagine/Accesso.svelte';
  import Casa from './pagine/Casa.svelte';
  import Agente from './pagine/Agente.svelte';
  import Avvisi from './pagine/Avvisi.svelte';
  import Telecamera from './pagine/Telecamera.svelte';
  import Musica from './pagine/Musica.svelte';
  import Nodi from './pagine/Nodi.svelte';
  import Routine from './pagine/Routine.svelte';
  import Connettori from './pagine/Connettori.svelte';
  import Personali from './pagine/Personali.svelte';
  import Calendario from './pagine/Calendario.svelte';
  import Persone from './pagine/Persone.svelte';
  import Display from './pagine/Display.svelte';
  import Sistema from './pagine/Sistema.svelte';

  let utente = $state<S<'MeOut'> | null>(null);
  let pronto = $state(false);

  let setup = $state<S<'SetupOut'> | null>(null);
  let errore = $state('');

  async function controllaAccesso() {
    pronto = false;
    errore = '';
    try {
      const risultato = await avvio(api);
      utente = risultato.utente;
      setup = risultato.setup;
      if (utente && !setup) stato.collega(() => (utente = null));
    } catch (e) {
      errore = e instanceof TypeError ? 'L’hub non risponde.' : (e as Error).message;
    } finally {
      pronto = true;
    }
  }

  async function esci() {
    try {
      await api.POST('/api/v1/auth/logout');
      stato.scollega();
      utente = null;
      setup = null;
    } catch {
      errore = 'Uscita non riuscita. Verifica la connessione e riprova.';
    }
  }

  const visibili = $derived(
    pagine.filter(({ id }) => {
      if (utente?.role === 'admin') return true;
      if (id === 'casa' || id === 'persone') return true;
      return utente?.role === 'member' && !['display', 'sistema'].includes(id);
    }),
  );
  const pagina = $derived(visibili.some((p) => p.id === rotta.attuale) ? rotta.attuale : 'casa');
  onMount(controllaAccesso);
</script>

{#if !pronto}
  <p class="nota" style="padding:24px">Collegamento all'hub…</p>
{:else if errore}
  <section class="scheda">
    <p role="alert">{errore}</p>
    <button onclick={controllaAccesso}>Riprova</button>
  </section>
{:else if setup}
  <PrimaAccensione iniziale={setup} oncontinua={controllaAccesso} onesci={esci} />
{:else if !utente}
  <Accesso onentrato={controllaAccesso} />
{:else}
  <div class="guscio">
    <nav>
      <span class="marchio">LUMA</span>
      {#each visibili as p (p.id)}
        <a href="#/{p.id}" class:attiva={pagina === p.id}>
          <Icon name={p.icona as NomeIcona} size={20} />{p.titolo}
        </a>
      {/each}
      <div class="utente">
        <span>{utente.user?.username ?? utente.role}</span>
        <button onclick={esci}>Esci</button>
      </div>
    </nav>
    <main>
      <a class="modo-hub" href="/hub/" target="_blank" rel="noopener">
        <Icon name="home" size={18} />Modalità hub
      </a>
      {#if pagina === 'casa'}<Casa ruolo={utente.role} />
      {:else if pagina === 'agente'}<Agente admin={utente.role === 'admin'} />
      {:else if pagina === 'avvisi'}<Avvisi />
      {:else if pagina === 'telecamera'}<Telecamera admin={utente.role === 'admin'} />
      {:else if pagina === 'musica'}<Musica />
      {:else if pagina === 'nodi'}<Nodi admin={utente.role === 'admin'} />
      {:else if pagina === 'routine'}<Routine />
      {:else if pagina === 'connettori'}<Connettori admin={utente.role === 'admin'} />
      {:else if pagina === 'calendario'}<Calendario />
      {:else if pagina === 'personali'}<Personali />
      {:else if pagina === 'persone'}<Persone {utente} />
      {:else if pagina === 'display'}<Display />
      {:else if pagina === 'sistema'}<Sistema />
      {/if}
    </main>
  </div>
{/if}

<style>
  .guscio {
    display: flex;
    min-height: 100vh;
    position: relative;
  }
  nav {
    width: 220px;
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 20px 12px;
    background: var(--luma-alpha-surface-70);
    /* resta ferma mentre la pagina scorre, così Esci è sempre visibile */
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
  }
  .marchio {
    font-family: var(--luma-font-marchio);
    color: var(--luma-accent);
    font-size: 18px;
    padding: 0 10px 16px;
  }
  nav a {
    display: flex;
    gap: 10px;
    align-items: center;
    padding: 10px;
    border-radius: 12px;
    color: inherit;
    text-decoration: none;
    font-weight: 600;
  }
  nav a.attiva {
    background: var(--luma-alpha-accent-18);
    color: var(--luma-accent);
  }
  .utente {
    margin-top: auto;
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 10px;
    font-size: 13px;
  }
  main {
    flex: 1;
    min-width: 0;
    padding: 28px 32px;
    max-width: 1100px;
  }
  .modo-hub {
    position: absolute;
    top: 24px;
    right: 32px;
    display: flex;
    gap: 8px;
    align-items: center;
    padding: 8px 14px;
    border-radius: 20px;
    background: var(--luma-alpha-accent-18);
    color: var(--luma-accent);
    font-weight: 600;
    text-decoration: none;
  }
  @media (max-width: 760px) {
    .guscio {
      flex-direction: column;
    }
    nav {
      width: auto;
      height: auto;
      flex-direction: row;
      overflow-x: auto;
      padding: 10px;
    }
    .marchio {
      display: none;
    }
    nav a,
    .utente {
      flex: none;
      white-space: nowrap;
      gap: 8px;
    }
    main {
      padding: 16px;
    }
    .modo-hub {
      position: static;
      width: fit-content;
      margin-bottom: 12px;
    }
  }
</style>
