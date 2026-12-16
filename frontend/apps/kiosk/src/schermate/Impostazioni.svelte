<script lang="ts">
  // Impostazioni del display, protette da PIN (piano, sezione 6).
  // Il PIN lo verifica il backend; lo sblocco dura fino a expires_at e si
  // perde un minuto dopo essere usciti dalla schermata.
  import { Scheda, Tastiera, SelettoreSegmenti, SelettorePassi, Cursore, Pulsante, Icon } from '@luma/ui';
  import { Springs, presets } from '@luma/motion';
  import { onDestroy } from 'svelte';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { fa } from '../lib/formato';
  import AggiungiNodo from './AggiungiNodo.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  let sbloccato = $state(false);
  let scadenza = 0;
  let pin = $state('');
  let errore = $state<string | null>(null);
  let verifica = $state(false);
  const pinImpostato = $derived(luma.stato?.system.display_pin_set ?? true);

  // si blocca di nuovo un minuto dopo essere usciti, o alla scadenza
  $effect(() => {
    if (attiva) return;
    const t = setTimeout(() => {
      sbloccato = false;
      pin = '';
      nav.impostazioni = 'menu';
    }, 60000);
    return () => clearTimeout(t);
  });
  $effect(() => {
    if (!sbloccato || !scadenza) return;
    const t = setTimeout(() => (sbloccato = false), Math.max(0, scadenza - Date.now()));
    return () => clearTimeout(t);
  });

  let puntini: HTMLDivElement;
  const scossa = new Springs({ x: 0 }, (v) => {
    if (puntini) puntini.style.transform = `translate3d(${v.x.toFixed(2)}px,0,0)`;
  }, presets.elastica);

  async function controlla() {
    if (pin.length < 4 || verifica) return;
    verifica = true;
    try {
      const r = await luma.client.auth.unlockKiosk(pin);
      scadenza = Date.now() + r.expires_in * 1000;
      sbloccato = true;
      errore = null;
    } catch (e) {
      errore = (e as Error).message || 'PIN errato';
      scossa.set({ x: 0 });
      scossa.to({ x: 0 }, { velocity: { x: 900 } });
    }
    pin = '';
    verifica = false;
  }

  $effect(() => {
    if (pin.length === 6) controlla();
  });

  onDestroy(() => scossa.destroy());

  const sistema = $derived(luma.stato?.system);

  // La luminosità non è un'impostazione salvata: va direttamente a luma-hostd.
  let luminosita = $state(80);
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
  {#if nav.impostazioni === 'aggiungi-nodo' && (sbloccato || !pinImpostato)}
    <AggiungiNodo {attiva} />
  {:else if !sbloccato && pinImpostato}
    <div class="pin">
      <div class="pin-testo">
        <h1 class="luma-titolo">Impostazioni</h1>
        <p class="luma-sottotitolo">Inserisci il PIN del display</p>
        <div class="puntini" bind:this={puntini} aria-label="{pin.length} cifre inserite">
          {#each Array.from({ length: 6 }, (_, i) => i) as i (i)}
            <span class:pieno={i < pin.length} class:opzionale={i >= 4}></span>
          {/each}
        </div>
        {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
        <p class="aiuto">Il PIN si imposta e si cambia dalla console web.</p>
      </div>
      <Tastiera modalita="pin" bind:valore={pin} lunghezzaMax={6} invio="OK" invioAttivo={pin.length >= 4 && !verifica} oninvio={controlla} />
    </div>
  {:else}
    <div class="testata">
      <div>
        <h1 class="luma-titolo">Impostazioni</h1>
        <p class="luma-sottotitolo">Versione {sistema?.version ?? ''}</p>
      </div>
      {#if pinImpostato}
        <Pulsante onclick={() => ((sbloccato = false), (pin = ''))}>Blocca</Pulsante>
      {/if}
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
          <span class="nota">In automatico diventa scuro dopo il tramonto.</span>
        </div>
        <div class="campo">
          <div class="riga-et">
            <span class="luma-etichetta">Luminosità</span>
            <span class="valore" bind:this={etichettaLuce}>{luminosita}%</span>
          </div>
          <Cursore value={luminosita} min={5} label="Luminosità del display" etichetta={etichettaLuce} onchange={cambiaLuminosita} />
        </div>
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
              <span>{n.uplink === 'lora' ? 'LoRa' : 'WiFi'} · {n.online ? `visto ${fa(orologio.adesso, n.last_seen)}` : 'non risponde'}{n.desired_rev && n.rev !== n.desired_rev ? ' · configurazione in attesa' : ''}</span>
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
  .pin {
    position: absolute;
    inset: 0;
    padding: 20px 36px 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .pin-testo {
    display: flex;
    flex-direction: column;
    gap: 6px;
    align-self: flex-start;
  }
  .puntini {
    margin-top: 40px;
    display: flex;
    gap: 16px;
    will-change: transform;
  }
  .puntini span {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    box-shadow: inset 0 0 0 2px var(--luma-alpha-text-40);
    transition: transform 120ms ease-out;
  }
  .puntini span.opzionale {
    box-shadow: inset 0 0 0 2px var(--luma-alpha-text-14);
  }
  .puntini span.pieno {
    background: var(--luma-accent);
    box-shadow: none;
    transform: scale(1.1);
  }
  .errore {
    margin-top: 12px;
    font-size: 15px;
    font-weight: 600;
    color: var(--luma-accent-red);
  }
  .aiuto {
    margin-top: 24px;
    font-size: 14px;
    color: var(--luma-alpha-text-55);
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
