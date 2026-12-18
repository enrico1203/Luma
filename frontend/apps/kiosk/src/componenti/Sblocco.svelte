<script lang="ts">
  import { CodiceQr, Tastiera } from '@luma/ui';
  import { Springs, presets } from '@luma/motion';
  import { onDestroy } from 'svelte';
  import { luma } from '../lib/luma.svelte';
  import { indirizzoConsole } from '../lib/console';

  const paginaDisplay = $derived(indirizzoConsole(luma.stato?.system.network) + '/#/display');

  let pin = $state('');
  let errore = $state<string | null>(null);
  let verifica = $state(false);
  let puntini = $state<HTMLDivElement>();
  const scossa = new Springs(
    { x: 0 },
    (v) => {
      if (puntini) puntini.style.transform = `translate3d(${v.x.toFixed(2)}px,0,0)`;
    },
    presets.elastica,
  );

  async function controlla() {
    if (pin.length < 4 || verifica) return;
    verifica = true;
    try {
      await luma.sblocca(pin);
      errore = null;
    } catch (e) {
      errore = (e as Error).message || 'PIN errato';
      scossa.set({ x: 0 });
      scossa.to({ x: 0 }, { velocity: { x: 900 } });
    }
    pin = '';
    verifica = false;
  }

  onDestroy(() => scossa.destroy());
</script>

{#if luma.stato?.system.display_pin_set}
  <div class="pin">
    <div class="pin-testo">
      <h1 class="luma-titolo">Impostazioni</h1>
      <p class="luma-sottotitolo">Inserisci il PIN del display</p>
      <div class="puntini" bind:this={puntini} aria-label="{pin.length} cifre inserite">
        {#each Array.from({ length: 8 }, (_, i) => i) as i (i)}
          <span class:pieno={i < pin.length} class:opzionale={i >= 4}></span>
        {/each}
      </div>
      {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
      <p class="aiuto">Il PIN si imposta e si cambia dalla console web.</p>
    </div>
    <Tastiera
      modalita="pin"
      bind:valore={pin}
      lunghezzaMax={8}
      invio="OK"
      invioAttivo={pin.length >= 4 && !verifica}
      oninvio={controlla}
    />
  </div>
{:else}
  <div class="pin">
    <div class="pin-testo">
      <h1 class="luma-titolo">Impostazioni</h1>
      <p class="luma-sottotitolo">Serve un PIN, che ancora non c’è</p>
      <p class="spiega">
        Il PIN protegge le impostazioni del display. Si sceglie dalla console web: pagina <strong>Display</strong>,
        sezione <strong>PIN delle impostazioni</strong>. Poi torna qui e inseriscilo.
      </p>
    </div>
    <div class="qr">
      <CodiceQr testo={paginaDisplay} etichetta="Apri la pagina Display della console" lato={160} />
      <span>{paginaDisplay}</span>
    </div>
  </div>
{/if}

<style>
  .pin {
    height: 100%;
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
    gap: 12px;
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
  .spiega {
    margin-top: 24px;
    max-width: 440px;
    font-size: 16px;
    line-height: 1.5;
  }
  .qr {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    font-size: 13px;
    color: var(--luma-alpha-text-55);
  }
  .aiuto {
    margin-top: 24px;
    font-size: 14px;
    color: var(--luma-alpha-text-55);
  }
</style>
