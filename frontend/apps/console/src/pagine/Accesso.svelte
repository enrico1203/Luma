<script lang="ts">
  import { api } from '../lib/api.svelte';

  interface Props {
    onentrato: () => void;
  }
  let { onentrato }: Props = $props();

  let username = $state('');
  let password = $state('');
  let errore = $state<string | null>(null);
  let attesa = $state(false);

  async function entra(e: SubmitEvent) {
    e.preventDefault();
    attesa = true;
    errore = null;
    try {
      await api.POST('/api/v1/auth/login', {
        body: { username, password, use_cookies: true, device_name: 'Console web' },
      });
      onentrato();
    } catch (err) {
      errore = (err as Error).message;
    }
    attesa = false;
  }
</script>

<main class="accesso">
  <span class="marchio">LUMA</span>
  <form class="scheda" onsubmit={entra}>
    <h1>Accedi</h1>
    <p class="nota sotto">Entra con il tuo account di casa.</p>
    <label class="campo">Nome utente<input bind:value={username} autocomplete="username" required /></label>
    <label class="campo">
      Password<input type="password" bind:value={password} autocomplete="current-password" required />
    </label>
    {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
    <button class="primario" disabled={attesa}>Entra</button>
  </form>
  <p class="nota">Per configurare un nuovo hub, usa il display o apri la console dalla rete di casa.</p>
</main>

<style>
  .accesso {
    box-sizing: border-box;
    min-height: 100vh;
    max-width: 400px;
    margin: 0 auto;
    padding: 24px 16px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: stretch;
    gap: 20px;
    text-align: center;
  }
  .marchio {
    font: 40px var(--luma-font-marchio);
    color: var(--luma-accent);
  }
  form {
    display: flex;
    flex-direction: column;
    margin: 0;
    text-align: left;
  }
  h1 {
    margin: 0;
  }
  .sotto {
    margin: 4px 0 20px;
  }
  .primario {
    margin-top: 8px;
  }
  .errore {
    margin: 0 0 8px;
  }
  main > .nota {
    margin: 0;
  }
</style>
