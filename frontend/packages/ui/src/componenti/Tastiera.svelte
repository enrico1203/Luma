<script lang="ts">
  // Tastiera a schermo italiana per WiFi, PIN e ricerche.
  // Chromium a schermo intero non ne offre una: questa scrive in `valore`.
  interface Props {
    valore: string;
    /** 'testo' completo, 'pin' solo cifre in griglia */
    modalita?: 'testo' | 'pin';
    lunghezzaMax?: number;
    invio?: string;
    invioAttivo?: boolean;
    oninvio?: () => void;
    onchange?: (v: string) => void;
  }
  let { valore = $bindable(''), modalita = 'testo', lunghezzaMax = 128, invio = 'Invio', invioAttivo = true, oninvio, onchange }: Props = $props();

  let maiuscole = $state(false);
  let bloccoMaiuscole = $state(false);
  let simboli = $state(false);
  let ultimoShift = 0;

  const lettere = [
    ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p', 'è'],
    ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l', 'ò', 'à'],
    ['z', 'x', 'c', 'v', 'b', 'n', 'm', 'ù', 'ì', 'é'],
  ];
  const numeri = [
    ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'],
    ['@', '#', '€', '&', '_', '-', '+', '(', ')', '/', '*'],
    ['.', ',', '?', '!', "'", '"', ':', ';', '%', '='],
  ];
  const righe = $derived(simboli ? numeri : lettere);

  function scrivi(t: string) {
    if (valore.length >= lunghezzaMax) return;
    valore = valore + t;
    onchange?.(valore);
    if (maiuscole && !bloccoMaiuscole) maiuscole = false;
  }

  function cancella() {
    if (!valore) return;
    valore = Array.from(valore).slice(0, -1).join('');
    onchange?.(valore);
  }

  function shift() {
    const ora = performance.now();
    if (maiuscole && ora - ultimoShift < 350) {
      bloccoMaiuscole = true;
    } else {
      bloccoMaiuscole = false;
      maiuscole = !maiuscole;
    }
    ultimoShift = ora;
  }

  // pointerdown al posto di click: risponde subito e non sposta il fuoco.
  function premi(e: PointerEvent, azione: () => void) {
    e.preventDefault();
    e.stopPropagation();
    azione();
  }

  let ripeti: ReturnType<typeof setTimeout> | null = null;
  function inizioCancella(e: PointerEvent) {
    premi(e, cancella);
    let d = 450;
    const giro = () => {
      cancella();
      d = Math.max(50, d * 0.75);
      ripeti = setTimeout(giro, d);
    };
    ripeti = setTimeout(giro, d);
  }
  function fineCancella() {
    if (ripeti) clearTimeout(ripeti);
    ripeti = null;
  }

  function tastoFisico(e: KeyboardEvent) {
    if (e.key === 'Backspace') cancella();
    else if (e.key === 'Enter') {
      if (invioAttivo) oninvio?.();
    } else if (e.key.length === 1) {
      if (modalita === 'pin' && !/\d/.test(e.key)) return;
      scrivi(e.key);
    } else return;
    e.preventDefault();
  }
</script>

<svelte:window onkeydown={tastoFisico} />

{#if modalita === 'pin'}
  <div class="pin" role="group" aria-label="Tastierino numerico">
    {#each ['1', '2', '3', '4', '5', '6', '7', '8', '9'] as c (c)}
      <button type="button" class="tasto cifra" onpointerdown={(e) => premi(e, () => scrivi(c))}>{c}</button>
    {/each}
    <button type="button" class="tasto cifra servizio" aria-label="Cancella" onpointerdown={inizioCancella} onpointerup={fineCancella} onpointerleave={fineCancella}>
      <span class="freccia" aria-hidden="true">⌫</span>
    </button>
    <button type="button" class="tasto cifra" onpointerdown={(e) => premi(e, () => scrivi('0'))}>0</button>
    <button type="button" class="tasto cifra invio" disabled={!invioAttivo} onpointerdown={(e) => premi(e, () => invioAttivo && oninvio?.())}>{invio}</button>
  </div>
{:else}
  <div class="tastiera" role="group" aria-label="Tastiera">
    {#each righe as riga, r (r)}
      <div class="riga">
        {#if r === 2}
          <button
            type="button"
            class="tasto servizio largo"
            class:attivo={maiuscole}
            aria-label={bloccoMaiuscole ? 'Maiuscole bloccate' : 'Maiuscole'}
            aria-pressed={maiuscole}
            onpointerdown={(e) => premi(e, shift)}
          >
            {bloccoMaiuscole ? '⇪' : '⇧'}
          </button>
        {/if}
        {#each riga as c (c)}
          {@const t = maiuscole && !simboli ? c.toUpperCase() : c}
          <button type="button" class="tasto" onpointerdown={(e) => premi(e, () => scrivi(t))}>{t}</button>
        {/each}
        {#if r === 2}
          <button
            type="button"
            class="tasto servizio largo"
            aria-label="Cancella"
            onpointerdown={inizioCancella}
            onpointerup={fineCancella}
            onpointerleave={fineCancella}
          >
            ⌫
          </button>
        {/if}
      </div>
    {/each}
    <div class="riga">
      <button type="button" class="tasto servizio largo" onpointerdown={(e) => premi(e, () => (simboli = !simboli))}>
        {simboli ? 'ABC' : '?123'}
      </button>
      <button type="button" class="tasto servizio" onpointerdown={(e) => premi(e, () => scrivi('@'))}>@</button>
      <button type="button" class="tasto spazio" aria-label="Spazio" onpointerdown={(e) => premi(e, () => scrivi(' '))}>spazio</button>
      <button type="button" class="tasto servizio" onpointerdown={(e) => premi(e, () => scrivi('.'))}>.</button>
      <button type="button" class="tasto invio largo" disabled={!invioAttivo} onpointerdown={(e) => premi(e, () => invioAttivo && oninvio?.())}>
        {invio}
      </button>
    </div>
  </div>
{/if}

<style>
  .tastiera {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px;
    border-radius: 24px;
    background: var(--luma-surface-3);
  }
  .riga {
    display: flex;
    gap: 6px;
    justify-content: center;
  }
  .tasto {
    flex: 1 1 0;
    min-width: 0;
    max-width: 72px;
    height: 46px;
    border-radius: 12px;
    background: var(--luma-surface);
    color: var(--luma-text);
    font-size: 19px;
    font-weight: 600;
    display: grid;
    place-items: center;
    transition: transform 80ms ease-out;
  }
  .tasto:active {
    transform: scale(0.92);
  }
  .servizio {
    background: var(--luma-alpha-text-10);
    font-size: 16px;
  }
  .servizio.attivo {
    background: var(--luma-alpha-accent-18);
    color: var(--luma-accent-light);
  }
  .largo {
    flex: 1.6 1 0;
    max-width: 120px;
  }
  .spazio {
    flex: 5 1 0;
    max-width: 360px;
    font-size: 14px;
    color: var(--luma-alpha-text-55);
  }
  .invio {
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    font-size: 15px;
    font-weight: 700;
  }
  .invio:disabled {
    opacity: 0.45;
  }

  .pin {
    display: grid;
    grid-template-columns: repeat(3, 96px);
    gap: 12px;
    justify-content: center;
  }
  .cifra {
    max-width: none;
    height: 64px;
    border-radius: 20px;
    font-size: 26px;
    font-weight: 700;
  }
  .cifra.invio {
    font-size: 16px;
  }
  .freccia {
    font-size: 22px;
  }
</style>
