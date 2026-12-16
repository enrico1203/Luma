<script lang="ts">
  // Console web: accesso, barra laterale con le sezioni, pagina scelta.
  import { onMount } from 'svelte';
  import { Icon, type NomeIcona } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api, stato } from './lib/api';
  import { pagine, rotta } from './lib/rotte.svelte';
  import Accesso from './pagine/Accesso.svelte';
  import Casa from './pagine/Casa.svelte';
  import Nodi from './pagine/Nodi.svelte';
  import Routine from './pagine/Routine.svelte';
  import Connettori from './pagine/Connettori.svelte';
  import Personali from './pagine/Personali.svelte';
  import Persone from './pagine/Persone.svelte';
  import Display from './pagine/Display.svelte';
  import Sistema from './pagine/Sistema.svelte';

  let utente = $state<S<'MeOut'> | null>(null);
  let pronto = $state(false);

  async function controllaAccesso() {
    try {
      const { data } = await api.GET('/api/v1/auth/me');
      utente = data!;
      stato.collega();
    } catch {
      utente = null;
    }
    pronto = true;
  }

  async function esci() {
    await api.POST('/api/v1/auth/logout').catch(() => {});
    stato.scollega();
    utente = null;
  }

  onMount(controllaAccesso);
</script>

{#if !pronto}
  <p class="nota" style="padding:24px">Collegamento all'hub…</p>
{:else if !utente}
  <Accesso onentrato={controllaAccesso} />
{:else}
  <div class="guscio">
    <nav>
      <span class="marchio">LUMA</span>
      {#each pagine as p (p.id)}
        <a href="#/{p.id}" class:attiva={rotta.attuale === p.id}>
          <Icon name={p.icona as NomeIcona} size={20} />{p.titolo}
        </a>
      {/each}
      <div class="utente">
        <span>{utente.user?.username ?? utente.role}</span>
        <button onclick={esci}>Esci</button>
      </div>
    </nav>
    <main>
      {#if rotta.attuale === 'casa'}<Casa />
      {:else if rotta.attuale === 'nodi'}<Nodi />
      {:else if rotta.attuale === 'routine'}<Routine />
      {:else if rotta.attuale === 'connettori'}<Connettori />
      {:else if rotta.attuale === 'personali'}<Personali />
      {:else if rotta.attuale === 'persone'}<Persone />
      {:else if rotta.attuale === 'display'}<Display />
      {:else if rotta.attuale === 'sistema'}<Sistema />
      {/if}
    </main>
  </div>
{/if}

<style>
  .guscio {
    display: flex;
    min-height: 100vh;
  }
  nav {
    width: 220px;
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 20px 12px;
    background: var(--luma-alpha-surface-70);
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
  @media (max-width: 760px) {
    .guscio {
      flex-direction: column;
    }
    nav {
      width: auto;
      flex-direction: row;
      overflow-x: auto;
      padding: 10px;
    }
    .marchio,
    .utente {
      display: none;
    }
    main {
      padding: 16px;
    }
  }
</style>
