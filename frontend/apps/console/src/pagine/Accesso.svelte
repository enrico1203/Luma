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

<form class="scheda accesso" onsubmit={entra}>
  <span class="marchio">LUMA</span>
  <h1>Accedi</h1>
  <label class="campo">Nome utente<input bind:value={username} autocomplete="username" required /></label>
  <label class="campo">Password<input type="password" bind:value={password} autocomplete="current-password" required /></label>
  {#if errore}<p class="errore">{errore}</p>{/if}
  <button class="primario" disabled={attesa}>Entra</button>
  <p class="nota">Per configurare un nuovo hub, usa il display o apri la console dalla rete di casa.</p>
</form>

<style>
  .accesso {
    max-width: 360px;
    margin: 12vh auto;
    display: flex;
    flex-direction: column;
  }
  .marchio {
    font-family: var(--luma-font-marchio);
    color: var(--luma-accent);
  }
</style>
