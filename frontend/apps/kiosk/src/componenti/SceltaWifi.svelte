<script lang="ts">
  // Scelta della rete WiFi con la tastiera a schermo. Usata dalla schermata
  // WiFi e dalla prima accensione. La password va al backend, che la passa a
  // NetworkManager tramite luma-hostd senza salvarla nel database.
  import { Pulsante, Tastiera, Campo, Icon } from '@luma/ui';
  import type { WifiNetwork } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';

  interface Props {
    attivo: boolean;
    oncollegato?: () => void;
  }
  let { attivo, oncollegato }: Props = $props();

  let reti = $state<WifiNetwork[]>([]);
  let cerca = $state(false);
  let scelta = $state<WifiNetwork | null>(null);
  let nascosta = $state(false);
  let ssid = $state('');
  let password = $state('');
  let campo = $state<'ssid' | 'password'>('password');
  let collegamento = $state(false);
  let errore = $state<string | null>(null);
  let mostra = $state(false);

  async function scansiona() {
    cerca = true;
    try {
      const r = (await luma.client.system.wifiNetworks()).result as { networks: WifiNetwork[] };
      reti = r.networks;
      if (errore === 'Ricerca delle reti non riuscita') errore = null;
    } catch {
      errore = 'Ricerca delle reti non riuscita';
    }
    cerca = false;
  }

  $effect(() => {
    if (!attivo) return;
    scansiona();
    const t = setInterval(() => {
      if (!scelta && !nascosta) scansiona();
    }, 10000);
    return () => clearInterval(t);
  });

  function apri(r: WifiNetwork) {
    scelta = r;
    nascosta = false;
    mostra = false;
    password = '';
    errore = null;
    campo = 'password';
    if (!r.secure || r.saved) collega();
  }

  function apriNascosta() {
    scelta = null;
    nascosta = true;
    ssid = '';
    mostra = false;
    password = '';
    campo = 'ssid';
    errore = null;
  }

  function indietro() {
    scelta = null;
    nascosta = false;
    password = '';
    mostra = false;
    errore = null;
  }

  async function collega() {
    const nome = nascosta ? ssid.trim() : scelta?.ssid;
    if (!nome) return;
    collegamento = true;
    errore = null;
    try {
      // luma-hostd risponde quando il collegamento è riuscito o fallito.
      await luma.client.system.wifiConnect({ ssid: nome, password, hidden: nascosta });
      luma.avviso(`Collegato a ${nome}`, 'ok');
      scelta = null;
      nascosta = false;
      mostra = false;
      password = '';
      oncollegato?.();
    } catch (e) {
      if (!inScrittura) scelta = null;
      errore = (e as Error).message || 'Collegamento non riuscito';
    }
    collegamento = false;
  }

  const barre = (s: number) => (s >= 70 ? 3 : s >= 40 ? 2 : 1);
  const inScrittura = $derived(nascosta || (scelta && scelta.secure && !scelta.saved));
  const valida = $derived(nascosta ? ssid.trim().length > 0 && (password.length === 0 || password.length >= 8) : password.length >= 8);
</script>

{#if inScrittura}
  <div class="scrittura">
    <div class="campi">
      {#if nascosta}
        <Campo etichetta="Nome della rete" valore={ssid} attivo={campo === 'ssid'} onclick={() => (campo = 'ssid')} segnaposto="SSID" />
      {/if}
      <Campo
        etichetta={nascosta ? 'Password (vuota se la rete è aperta)' : `Password di ${scelta?.ssid}`}
        valore={password}
        segreto
        bind:mostraSegreto={mostra}
        attivo={campo === 'password'}
        onclick={() => (campo = 'password')}
        errore={errore}
        segnaposto="Almeno 8 caratteri"
      />
    </div>
    {#if campo === 'ssid'}
      <Tastiera bind:valore={ssid} lunghezzaMax={32} invio="Avanti" invioAttivo={!!ssid.trim()} oninvio={() => (campo = 'password')} />
    {:else}
      <Tastiera bind:valore={password} lunghezzaMax={63} invio={collegamento ? 'Collego…' : 'Collega'} invioAttivo={valida && !collegamento} oninvio={collega} />
    {/if}
    <div class="sotto">
      <Pulsante onclick={indietro}>Indietro</Pulsante>
    </div>
  </div>
{:else}
  <div class="elenco">
    {#if errore && !scelta}<p class="errore" role="alert">{errore}</p>{/if}
    <ul>
      {#each reti as r (r.ssid)}
        <li>
          <button type="button" class="rete" class:attiva={r.in_use} onclick={() => apri(r)} disabled={collegamento}>
            <span class="segnale" aria-label="Segnale {barre(r.signal)} su 3">
              {#each [1, 2, 3] as b (b)}<span class:piena={b <= barre(r.signal)} style="height:{6 + b * 5}px"></span>{/each}
            </span>
            <span class="nome">{r.ssid}</span>
            <span class="info">
              {#if r.in_use}Collegata{:else if collegamento && scelta?.ssid === r.ssid}Collego…{:else if r.saved}Salvata{:else if r.secure}Protetta{:else}Aperta{/if}
            </span>
            <Icon name="chevronRight" size={20} />
          </button>
        </li>
      {:else}
        <li class="nota">{cerca ? 'Cerco le reti…' : 'Nessuna rete trovata.'}</li>
      {/each}
    </ul>
    <div class="sotto">
      <Pulsante onclick={apriNascosta} icona="plus">Rete nascosta</Pulsante>
      <Pulsante onclick={scansiona} attesa={cerca}>Cerca di nuovo</Pulsante>
    </div>
  </div>
{/if}

<style>
  .elenco,
  .scrittura {
    display: flex;
    flex-direction: column;
    gap: 14px;
    height: 100%;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex: 1;
    overflow-y: auto;
    scrollbar-width: none;
  }
  .rete {
    width: 100%;
    height: 60px;
    border-radius: 16px;
    background: var(--luma-surface);
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 0 18px;
    text-align: left;
  }
  .rete.attiva {
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .segnale {
    display: flex;
    align-items: flex-end;
    gap: 3px;
    width: 22px;
    height: 22px;
  }
  .segnale span {
    width: 5px;
    border-radius: 2px;
    background: var(--luma-alpha-text-14);
  }
  .segnale span.piena {
    background: var(--luma-accent);
  }
  .nome {
    flex: 1;
    font-size: 17px;
    font-weight: 700;
  }
  .info {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  .campi {
    display: flex;
    gap: 16px;
  }
  .campi > :global(*) {
    flex: 1;
  }
  .sotto {
    display: flex;
    gap: 12px;
  }
  .errore {
    color: var(--luma-accent-red);
    font-weight: 600;
  }
  .nota {
    color: var(--luma-alpha-text-70);
  }
</style>
