<script lang="ts">
  // Configurazione WiFi: compare da sola quando l'hub è senza collegamento da
  // almeno 30 secondi (stato no_link), oppure a mano dall'icona della rete.
  import { Pulsante } from '@luma/ui';
  import Sblocco from '../componenti/Sblocco.svelte';
  import Livello from '../componenti/Livello.svelte';
  import SceltaWifi from '../componenti/SceltaWifi.svelte';
  import { luma } from '../lib/luma.svelte';

  interface Props {
    aperto: boolean;
    obbligatorio: boolean;
    onchiudi: () => void;
  }
  let { aperto, obbligatorio, onchiudi }: Props = $props();
  const rete = $derived(luma.stato?.system.network);
</script>

<Livello {aperto} etichetta="Configurazione WiFi">
  <div class="wifi">
    <div class="lato">
      <span class="marchio">LUMA</span>
      <h1 class="luma-titolo">{obbligatorio ? 'Nessuna rete' : 'WiFi'}</h1>
      <p class="luma-sottotitolo">
        {#if obbligatorio}
          L’hub non è collegato. Scegli una rete WiFi oppure collega il cavo Ethernet: con il cavo la rete torna da sola.
        {:else if rete?.state === 'no_internet'}
          Collegato, ma senza internet. Puoi scegliere un’altra rete.
        {:else}
          Scegli la rete a cui collegare l’hub.
        {/if}
      </p>
      {#if rete?.wifi?.ssid && !obbligatorio}
        <p class="attuale">Rete attuale: <strong>{rete.wifi.ssid}</strong></p>
      {/if}
      <p class="nota">La password va a NetworkManager sull’hub e non viene salvata altrove.</p>
      {#if !obbligatorio}
        <div class="chiudi"><Pulsante onclick={onchiudi}>Chiudi</Pulsante></div>
      {/if}
    </div>
    <div class="contenuto">
      {#if aperto && luma.sbloccato}
        <SceltaWifi attivo={aperto} oncollegato={onchiudi} />
      {:else if aperto}
        <Sblocco />
      {/if}
    </div>
  </div>
</Livello>

<style>
  .wifi {
    position: absolute;
    inset: 0;
    display: flex;
    gap: 32px;
    padding: 24px 36px;
  }
  .lato {
    width: 300px;
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .marchio {
    font-family: var(--luma-font-marchio);
    color: var(--luma-accent);
    font-size: 16px;
    letter-spacing: 0.06em;
    margin-bottom: 24px;
  }
  .luma-sottotitolo {
    line-height: 22px;
  }
  .attuale {
    font-size: 15px;
  }
  .nota {
    margin-top: auto;
    font-size: 13px;
    color: var(--luma-alpha-text-55);
  }
  .chiudi {
    margin-top: 12px;
  }
  .contenuto {
    flex: 1;
    min-width: 0;
  }
</style>
