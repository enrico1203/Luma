<script lang="ts">
  // Striscia LED: anteprima animata, interruttore, animazioni, colore,
  // luminosità e "segui il suono". Nel tema scuro l'anteprima è la fila di LED
  // della schermata striscia-led-scura.
  import { Interruttore, Cursore } from '@luma/ui';
  import type { Rgb } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { coloriLed, descrizione, effetti, effettoPerId, rgbCss, stessoColore } from '../lib/effetti';
  import LuceParete from '../componenti/LuceParete.svelte';
  import StrisciaPunti from '../componenti/StrisciaPunti.svelte';
  import AnteprimaLed from '../componenti/AnteprimaLed.svelte';

  interface Props {
    attiva: boolean;
    tema: 'chiaro' | 'scuro';
  }
  let { attiva, tema }: Props = $props();

  const led = $derived.by(() => {
    const dev = Object.values(luma.stato?.devices ?? {});
    const scelto = nav.riferimento?.id ? luma.stato?.devices?.[nav.riferimento.id] : undefined;
    return scelto?.kind === 'light' ? scelto : dev.find((d) => d.kind === 'light');
  });
  const st = $derived(led?.state ?? {});
  const acceso = $derived(!!st.on);
  const effetto = $derived(effettoPerId(st.effect));
  const colore = $derived((st.color as Rgb | undefined) ?? coloriLed[0].rgb);
  const luminosita = $derived(Number(st.brightness ?? 100));
  const suono = $derived(!!st.sound_reactive);
  const testo = $derived(!led?.online ? 'Non raggiungibile' : acceso ? descrizione(st.effect, colore, tema === 'scuro' && suono) : 'Spenta');
  const scuro = $derived(tema === 'scuro');

  let etichettaLuminosita: HTMLSpanElement | null = $state(null);

  function interruttore(v: boolean) {
    if (led) luma.dispositivo(led.id, 'switch', v, { on: v });
  }
  function scegliEffetto(id: string) {
    if (!led) return;
    luma.dispositivo(led.id, 'effect', id, { effect: id, on: true });
  }
  function scegliColore(c: Rgb) {
    if (!led) return;
    luma.dispositivo(led.id, 'color', c, { color: c, on: true });
  }
  function scegliLuminosita(v: number) {
    if (!led) return;
    luma.dispositivo(led.id, 'brightness', v, { brightness: v, on: true });
  }
  function scegliSuono(v: boolean) {
    if (led) luma.dispositivo(led.id, 'sound_reactive', v, { sound_reactive: v });
  }

  const bande = [8, 14, 22, 17, 26, 30, 20, 24, 13, 18, 10, 6];
</script>

<div class="luci" class:scuro>
  {#if scuro}
    <div class="aloni" aria-hidden="true">
      <span class="alone a1"></span>
      <span class="alone a2"></span>
      <span class="alone a3"></span>
    </div>
  {/if}

  {#if !led}
    <div class="vuoto">
      <h1 class="luma-titolo">Luci</h1>
      <p class="luma-sottotitolo">Nessuna striscia LED collegata. Si aggiunge dalla console.</p>
    </div>
  {:else}
    {#if scuro}
      <div class="testata-scura">
        <div>
          <h1 class="luma-titolo">{led.name}</h1>
          <p class="luma-sottotitolo">{testo}</p>
        </div>
        <Interruttore checked={acceso} label="Accendi {led.name}" onchange={interruttore} disabled={!led.online} />
      </div>
      <div class="striscia-scura">
        <StrisciaPunti effetto={st.effect} {colore} {acceso} {luminosita} attivo={attiva} />
      </div>
    {:else}
      <div class="anteprima">
        <LuceParete effetto={st.effect} {colore} {acceso} {luminosita} attivo={attiva} />
        <div class="testata">
          <div>
            <h1 class="luma-titolo titolo-parete">{led.name}</h1>
            <p class="desc-parete">{testo}</p>
          </div>
          <Interruttore checked={acceso} label="Accendi {led.name}" onchange={interruttore} disabled={!led.online} />
        </div>
      </div>
    {/if}

    <div class="pannelli">
      <section class="animazioni" aria-label="Animazioni">
        <h2 class="luma-sezione">Animazioni</h2>
        <div class="griglia">
          {#each effetti as e (e.id)}
            <button
              type="button"
              class="tessera"
              class:attiva={acceso && effetto.id === e.id}
              aria-pressed={acceso && effetto.id === e.id}
              onclick={() => scegliEffetto(e.id)}
            >
              <AnteprimaLed effetto={e} {colore} {scuro} />
              <span class="nome">{e.nome}</span>
            </button>
          {/each}
        </div>
      </section>

      <section class="regolazioni">
        <div class="gruppo">
          <h2 class="luma-sezione">Colore</h2>
          <div class="campioni" role="radiogroup" aria-label="Colore">
            {#each coloriLed as c (c.id)}
              {@const scelto = stessoColore(colore, c.rgb)}
              <button
                type="button"
                class="campione"
                class:scelto={scelto && effetto.usaColore}
                role="radio"
                aria-checked={scelto}
                aria-label={c.nome}
                onclick={() => scegliColore(c.rgb)}
              >
                <span class="disco" style="background:{rgbCss(c.rgb)}"></span>
              </button>
            {/each}
          </div>
        </div>

        <div class="gruppo">
          <div class="riga-etichetta">
            <h2 class="luma-sezione">Luminosità</h2>
            <span class="percento" bind:this={etichettaLuminosita}>{Math.round(luminosita)}%</span>
          </div>
          <Cursore value={luminosita} label="Luminosità" onchange={scegliLuminosita} etichetta={etichettaLuminosita} min={1} />
        </div>

        <div class="suono" class:spento={!suono}>
          <div class="suono-testo">
            <span class="luma-sezione">Segui il suono</span>
            <div class="bande" class:anima={suono && acceso && attiva} aria-hidden="true">
              {#each bande as h, i (i)}
                <span style="height:{h}px;--i:{i}"></span>
              {/each}
            </div>
          </div>
          <Interruttore checked={suono} label="Segui il suono" onchange={scegliSuono} disabled={!led.online} />
        </div>
      </section>
    </div>
  {/if}
</div>

<style>
  .luci {
    position: absolute;
    inset: 0;
    padding: 20px 36px 0;
  }
  .aloni {
    position: absolute;
    left: -84px;
    top: -56px;
    width: 1024px;
    height: 600px;
    pointer-events: none;
    overflow: hidden;
  }
  .alone {
    position: absolute;
    border-radius: 50%;
  }
  /* aloni sfocati delle schermate scure, resi con sfumature radiali ferme */
  .a1 {
    left: 50px;
    top: -80px;
    width: 920px;
    height: 520px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-40), transparent);
  }
  .a2 {
    left: 490px;
    top: -60px;
    width: 600px;
    height: 500px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-red-25), transparent);
  }
  .a3 {
    left: 570px;
    top: -270px;
    width: 620px;
    height: 620px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-yellow-10), transparent);
  }
  .vuoto {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .anteprima {
    position: relative;
    height: 175px;
    border-radius: 24px;
    overflow: hidden;
  }
  .testata {
    position: absolute;
    left: 24px;
    right: 24px;
    top: 20px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  /* testo sopra la foto della parete chiara: sempre scuro */
  .titolo-parete {
    color: var(--luma-su-accento);
  }
  .desc-parete {
    margin-top: 2px;
    font-size: 15px;
    font-weight: 500;
    line-height: 19px;
    color: var(--luma-su-accento);
    opacity: 0.74;
  }
  .testata-scura {
    position: relative;
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 64px;
  }
  .testata-scura p {
    margin-top: 2px;
  }
  .striscia-scura {
    position: relative;
    margin-top: 20px;
  }
  .pannelli {
    position: relative;
    display: flex;
    gap: 32px;
    margin-top: 20px;
  }
  .animazioni {
    width: 524px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .griglia {
    display: grid;
    grid-template-columns: repeat(4, 122px);
    gap: 12px;
  }
  .tessera {
    height: 121px;
    border-radius: 20px;
    padding: 16px 14px;
    background: var(--luma-surface-2);
    box-shadow: inset 0 0 0 2px var(--luma-alpha-text-10);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    align-items: flex-start;
    text-align: left;
    transition: transform 120ms ease-out;
  }
  .scuro .tessera {
    height: 138px;
  }
  .tessera:active {
    transform: scale(0.97);
  }
  .tessera.attiva {
    background: var(--luma-alpha-accent-18);
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .nome {
    font-size: 14px;
    font-weight: 600;
    line-height: 18px;
  }
  .regolazioni {
    width: 312px;
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .gruppo {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .campioni {
    display: flex;
    justify-content: space-between;
  }
  .campione {
    position: relative;
    width: 44px;
    height: 44px;
    border-radius: 50%;
    display: grid;
    place-items: center;
  }
  .disco {
    width: 40px;
    height: 40px;
    border-radius: 50%;
    transition: transform 160ms ease-out;
  }
  .campione.scelto {
    box-shadow: inset 0 0 0 2.5px var(--luma-text);
  }
  .campione.scelto .disco {
    transform: scale(0.8);
  }
  .riga-etichetta {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
  }
  .percento {
    font-size: 15px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
    font-variant-numeric: tabular-nums;
  }
  .suono {
    height: 95px;
    border-radius: 20px;
    padding: 18px;
    background: var(--luma-surface-2);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .scuro .suono {
    height: 128px;
  }
  .suono-testo {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .bande {
    display: flex;
    align-items: flex-end;
    gap: 4px;
    height: 30px;
  }
  .bande span {
    width: 6px;
    border-radius: 3px;
    background: var(--luma-accent-light);
    transform-origin: 50% 100%;
  }
  .spento .bande span {
    opacity: 0.35;
  }
  .bande.anima span {
    animation: banda calc(0.42s + mod(var(--i) * 7, 5) * 0.07s) ease-in-out infinite alternate;
    animation-delay: calc(mod(var(--i) * 3, 7) * -0.09s);
    will-change: transform;
  }
  @keyframes banda {
    from {
      transform: scaleY(1);
    }
    to {
      transform: scaleY(0.35);
    }
  }
</style>
