<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiError, type WifiNetwork } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import Esito from './Esito.svelte';

  type StatoRete = { primary?: string; wifi?: { ssid?: string }; internet?: { reachable?: boolean } };
  let stato = $state<StatoRete>();
  let reti = $state<WifiNetwork[] | null>(null);
  let ssid = $state('');
  let nascosta = $state(false);
  let password = $state('');
  let attesa = $state(false);
  let esito = $state<{ ok: boolean; testo: string } | null>(null);

  async function aggiorna() {
    stato = (await api.GET('/api/v1/system/network')).data!.result as StatoRete;
  }

  async function esegui(azione: () => Promise<void>) {
    if (attesa) return;
    attesa = true;
    esito = null;
    try {
      await azione();
    } catch (e) {
      esito = { ok: false, testo: e instanceof ApiError ? e.message : 'L’hub non risponde. Controlla la rete e riprova.' };
    } finally {
      attesa = false;
    }
  }

  async function cerca() {
    await aggiorna();
    const { data } = await api.GET('/api/v1/system/network/wifi');
    reti = (data!.result as { networks: WifiNetwork[] }).networks;
  }

  function scegli(nome: string, manuale = false) {
    password = '';
    ssid = nome;
    nascosta = manuale;
    esito = null;
  }

  async function collega() {
    try {
      await api.POST('/api/v1/system/network/wifi/connect', { body: { ssid, password, hidden: nascosta } });
    } finally {
      password = '';
    }
    reti = null;
    scegli('');
    esito = { ok: true, testo: 'WiFi collegato.' };
    await aggiorna();
  }

  function dimentica(nome: string) {
    if (!confirm('Dimenticare la rete ' + nome + '? Potresti perdere il collegamento con l’hub.')) return;
    esegui(async () => {
      await api.POST('/api/v1/system/network/wifi/forget', { body: { ssid: nome } });
      scegli('');
      reti = null;
      await aggiorna();
      esito = { ok: true, testo: 'Rete dimenticata.' };
    });
  }

  onMount(() => { esegui(aggiorna); });
</script>

<fieldset disabled={attesa}>
  {#if stato}
    <p>{stato.primary === 'ethernet' ? 'Ethernet' : stato.primary === 'wifi' ? 'WiFi' : 'Nessun collegamento'}
      {#if stato.wifi?.ssid} · {stato.wifi.ssid}{/if}
      {#if stato.internet?.reachable === false} · Internet non disponibile{/if}
    </p>
  {/if}
  <p class="nota">Il cavo Ethernet ha la precedenza. Se cambi rete, potresti dover riaprire la console.</p>
  <div class="azioni">
    <button onclick={() => esegui(cerca)}>Cerca reti WiFi</button>
    <button onclick={() => scegli('', true)}>Rete nascosta</button>
  </div>
  {#if reti}
    {#each reti as rete}
      <div class="azioni">
        <button onclick={() => scegli(rete.ssid)}>
          {rete.ssid} · {rete.signal}%{rete.in_use ? ' · in uso' : ''}{rete.secure ? '' : ' · aperta'}
        </button>
        {#if rete.saved}<button onclick={() => dimentica(rete.ssid)}>Dimentica</button>{/if}
      </div>
    {:else}<p>Nessuna rete visibile.</p>{/each}
  {/if}
  {#if ssid || nascosta}
    <form onsubmit={(e) => { e.preventDefault(); esegui(collega); }}>
      {#if nascosta}
        <label class="campo">Nome della rete<input required maxlength="32" bind:value={ssid} /></label>
      {:else}<p>Rete scelta · {ssid}</p>{/if}
      {#if nascosta || reti?.find(r => r.ssid === ssid)?.secure}
        <label class="campo">Password WiFi<input type="password" maxlength="64" autocomplete="off" bind:value={password} /></label>
      {/if}
      <button class="primario">Collega</button>
      <button type="button" onclick={() => scegli('')}>Annulla</button>
    </form>
  {/if}
  {#if attesa}<p role="status">Attendi…</p>{/if}
  <Esito {esito} />
</fieldset>

<style>
  fieldset { border: 0; padding: 0; margin: 0; min-width: 0; overflow-wrap: anywhere; }
  .azioni { margin-bottom: 10px; }
</style>
