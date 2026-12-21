<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiError, type WifiNetwork } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { Icon } from '@luma/ui';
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
    <div class="fascia">
      <Icon name="wifi" size={22} />
      <div class="testo">
        <strong>
          {stato.primary === 'ethernet' ? 'Ethernet' : stato.primary === 'wifi' ? 'WiFi' : 'Nessun collegamento'}
          {#if stato.wifi?.ssid} · {stato.wifi.ssid}{/if}
        </strong>
        {#if stato.internet?.reachable === false}<span class="errore">Internet non disponibile</span>{/if}
      </div>
    </div>
  {/if}
  <p class="nota">Il cavo Ethernet ha la precedenza. Se cambi rete, potresti dover riaprire la console.</p>
  <div class="azioni">
    <button onclick={() => esegui(cerca)}><Icon name="wifi" size={18} />Cerca reti WiFi</button>
    <button class="leggero" onclick={() => scegli('', true)}>Rete nascosta</button>
  </div>
  {#if reti}
    <ul class="reti">
      {#each reti as rete (rete.ssid)}
        <li>
          <button
            class="voce"
            class:scelta={!nascosta && ssid === rete.ssid}
            aria-current={!nascosta && ssid === rete.ssid}
            onclick={() => scegli(rete.ssid)}
          >
            <strong>{rete.ssid}</strong>
            <span>Segnale {rete.signal}%{rete.in_use ? ' · in uso' : ''}{rete.secure ? '' : ' · aperta'}</span>
          </button>
          {#if rete.saved}
            <button class="leggero" aria-label="Dimentica {rete.ssid}" onclick={() => dimentica(rete.ssid)}>Dimentica</button>
          {/if}
        </li>
      {:else}<li class="nota">Nessuna rete visibile.</li>{/each}
    </ul>
  {/if}
  {#if ssid || nascosta}
    <form class="blocco" onsubmit={(e) => { e.preventDefault(); esegui(collega); }}>
      <div class="blocco-titolo">
        <Icon name="wifi" size={22} />
        <strong>{nascosta ? 'Rete fuori elenco' : ssid}</strong>
      </div>
      {#if nascosta}
        <label class="campo">Nome della rete<input required maxlength="32" bind:value={ssid} /></label>
      {/if}
      {#if nascosta || reti?.find(r => r.ssid === ssid)?.secure}
        <label class="campo">Password WiFi<input type="password" maxlength="64" autocomplete="off" bind:value={password} /></label>
      {:else}
        <p class="nota">Rete aperta, senza password.</p>
      {/if}
      <div class="azioni">
        <button type="button" onclick={() => scegli('')}>Annulla</button>
        <button class="primario">Collega</button>
      </div>
    </form>
  {/if}
  {#if attesa}<p role="status">Attendi…</p>{/if}
  <Esito {esito} />
</fieldset>

<style>
  fieldset { border: 0; padding: 0; margin: 0; min-width: 0; overflow-wrap: anywhere; }
  .fascia { margin: 0; }
  .fascia + .nota { margin: 10px 0 4px; }
  .reti { list-style: none; margin: 4px 0 12px; padding: 0; display: flex; flex-direction: column; gap: 8px; }
  .reti li { display: flex; align-items: center; gap: 8px; }
  .reti .voce { flex: 1; background: var(--luma-alpha-text-8); }
  .reti .voce.scelta { background: var(--luma-alpha-accent-18); }
  form .azioni { justify-content: end; }
</style>
