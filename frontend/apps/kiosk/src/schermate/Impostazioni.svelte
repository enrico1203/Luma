<script lang="ts">
  // Impostazioni del display, protette da PIN (piano, sezione 6).
  // Il PIN lo verifica il backend; lo sblocco dura fino a expires_at e si
  // perde un minuto dopo essere usciti dalla schermata.
  import { Scheda, SelettoreSegmenti, SelettorePassi, Cursore, Pulsante, Icon } from '@luma/ui';
  import Sblocco from '../componenti/Sblocco.svelte';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { fa } from '../lib/formato';
  import AggiungiNodo from './AggiungiNodo.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  $effect(() => {
    if (!luma.sbloccato) nav.impostazioni = 'menu';
  });

  const sistema = $derived(luma.stato?.system);

  // La luminosità non è un'impostazione salvata: va direttamente a luma-hostd.
  // Se lo schermo non la regola (come il 7" HDMI di sviluppo) il cursore non compare.
  let luminosita = $state(80);
  let regolabile = $state(false);
  $effect(() => {
    if (!attiva || !luma.sbloccato) return;
    luma.client.system
      .readBrightness()
      .then((r) => {
        luminosita = (r.result as { percent: number }).percent;
        regolabile = true;
      })
      .catch(() => (regolabile = false));
  });
  async function cambiaLuminosita(v: number) {
    luminosita = v;
    try {
      await luma.client.system.brightness(v);
    } catch {
      luma.avviso('Questo display non permette di cambiare la luminosità', 'errore');
    }
  }
  const display = $derived(sistema?.display);
  const nodi = $derived(Object.values(luma.stato?.nodes ?? {}));

  async function cambiaDisplay(patch: Partial<NonNullable<typeof display>>) {
    const s = luma.stato;
    if (!s) return;
    const prima = $state.snapshot(s.system.display);
    Object.assign(s.system.display, patch);
    try {
      await luma.client.settings.update({ display: { ...$state.snapshot(s.system.display) } });
    } catch {
      s.system.display = prima;
      luma.avviso('Impostazione non salvata', 'errore');
    }
  }

  let etichettaLuce: HTMLSpanElement | null = $state(null);
  const testoRete = $derived.by(() => {
    const r = sistema?.network;
    if (!r) return '';
    if (r.state === 'no_link') return 'Nessuna rete';
    const via = r.primary === 'ethernet' ? 'Cavo Ethernet' : `WiFi ${r.wifi?.ssid ?? ''}`.trim();
    if (r.state === 'no_internet') return `${via}, senza internet`;
    return via;
  });
  const testoTunnel = $derived(
    !sistema?.tunnel?.configured ? 'Non configurato' : sistema.tunnel.connected ? 'Attivo' : 'Fermo: dall’esterno non si entra',
  );
</script>

<div class="impostazioni">
  {#if nav.impostazioni === 'aggiungi-nodo' && luma.sbloccato}
    <AggiungiNodo {attiva} />
  {:else if !luma.sbloccato}
    {#if attiva && !nav.wifiManuale}<Sblocco />{/if}
  {:else}
    <div class="testata">
      <div>
        <h1 class="luma-titolo">Impostazioni</h1>
        <p class="luma-sottotitolo">Versione {sistema?.version ?? ''}</p>
      </div>
      <Pulsante onclick={()=>luma.blocca()}>Blocca</Pulsante>
    </div>
    <div class="griglia">
      <Scheda style="grid-row:span 2;display:flex;flex-direction:column;gap:18px">
        <h2>Display</h2>
        <div class="campo">
          <span class="luma-etichetta">Tema</span>
          <SelettoreSegmenti
            label="Tema"
            segmenti={[
              { id: 'auto', label: 'Automatico' },
              { id: 'light', label: 'Chiaro' },
              { id: 'dark', label: 'Scuro' },
            ]}
            valore={display?.theme ?? 'auto'}
            onchange={(v) => cambiaDisplay({ theme: v as 'auto' | 'light' | 'dark' })}
          />
          <span class="nota">
            {luma.stato?.devices?.hub ? 'In automatico diventa scuro quando la stanza è buia.' : 'In automatico diventa scuro dopo il tramonto.'}
          </span>
        </div>
        {#if regolabile}
          <div class="campo">
            <div class="riga-et">
              <span class="luma-etichetta">Luminosità</span>
              <span class="valore" bind:this={etichettaLuce}>{luminosita}%</span>
            </div>
            <Cursore
              value={luminosita}
              min={5}
              label="Luminosità del display"
              etichetta={etichettaLuce}
              onchange={cambiaLuminosita}
            />
          </div>
        {:else}
          <span class="nota">La luminosità di questo schermo si regola con i suoi tasti.</span>
        {/if}
        <div class="campo">
          <span class="luma-etichetta">Schermo a riposo dopo</span>
          <SelettorePassi
            label="Minuti prima del riposo"
            valore={Math.round((display?.idle_s ?? 120) / 60)}
            min={0}
            max={60}
            formato={(v) => (v === 0 ? 'Mai' : v === 1 ? '1 minuto' : `${v} minuti`)}
            onchange={(v) => cambiaDisplay({ idle_s: v * 60 })}
          />
        </div>
      </Scheda>

      <Scheda style="display:flex;flex-direction:column;gap:12px">
        <h2>Rete</h2>
        <div class="stato-riga"><Icon name="wifi" size={20} /><span>{testoRete}</span></div>
        <div class="stato-riga" class:avviso={sistema?.tunnel?.configured && !sistema.tunnel.connected}><Icon name="radio" size={20} /><span>Accesso da fuori casa: {testoTunnel}</span></div>
        <div class="spinta"><Pulsante onclick={() => (nav.wifiManuale = true)}>Configura il WiFi</Pulsante></div>
      </Scheda>

      <Scheda style="display:flex;flex-direction:column;gap:10px">
        <div class="riga-et">
          <h2>Nodi</h2>
          <Pulsante variante="primario" icona="plus" onclick={() => (nav.impostazioni = 'aggiungi-nodo')}>Aggiungi un nodo</Pulsante>
        </div>
        <ul class="nodi">
          {#each nodi as n (n.id)}
            <li>
              <span class="pallino" class:spento={!n.online} aria-hidden="true"></span>
              <strong>{n.name}</strong>
              <span>{n.uplink === 'lora' ? 'LoRa' : 'WiFi'} · {n.online ? `visto ${fa(orologio.adesso, n.last_seen)}` : 'non risponde'}{n.desired_rev && n.applied_rev !== n.desired_rev ? ' · configurazione in attesa' : ''}</span>
            </li>
          {:else}
            <li class="nota">Nessun nodo.</li>
          {/each}
        </ul>
      </Scheda>
    </div>
  {/if}
</div>

<style>
  .impostazioni {
    position: absolute;
    inset: 0;
  }
  .testata {
    position: absolute;
    left: 36px;
    right: 36px;
    top: 20px;
    height: 64px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .testata p {
    margin-top: 2px;
  }
  .griglia {
    position: absolute;
    left: 36px;
    right: 36px;
    top: 100px;
    height: 396px;
    display: grid;
    grid-template-columns: 426px 426px;
    grid-template-rows: 1fr 1fr;
    gap: 16px;
  }
  h2 {
    font-size: 20px;
    font-weight: 700;
    line-height: 25px;
  }
  .campo {
    display: flex;
    flex-direction: column;
    gap: 10px;
    align-items: flex-start;
  }
  .campo :global(.cursore) {
    width: 100%;
  }
  .riga-et {
    width: 100%;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .valore {
    font-size: 15px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  .nota {
    font-size: 13px;
    color: var(--luma-alpha-text-55);
  }
  .stato-riga {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 15px;
    font-weight: 500;
  }
  .stato-riga :global(svg) {
    color: var(--luma-accent);
  }
  .stato-riga.avviso {
    color: var(--luma-accent-red);
  }
  .spinta {
    margin-top: auto;
  }
  .nodi {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
    overflow-y: auto;
  }
  .nodi li {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 14px;
  }
  .nodi strong {
    font-weight: 700;
  }
  .nodi li span:last-child {
    color: var(--luma-alpha-text-70);
  }
  .pallino {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--luma-accent);
    flex: none;
  }
  .pallino.spento {
    background: var(--luma-alpha-text-40);
  }
</style>
