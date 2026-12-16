<script lang="ts">
  // Effetto della striscia LED sulla foto della parete (tema chiaro).
  // Strati trasparenti sopra la parete spenta, mossi solo con transform e
  // opacity tramite animazioni CSS: girano sul compositore, senza JavaScript.
  //
  // Colori diversi dall'arancio: gli strati originali sono arancioni, quindi
  // per Tinta unita, Onda, Respiro e Scia si usa un livello a tinta unita
  // (il colore scelto) ritagliato da una maschera neutra ricavata in fase di
  // build dal PNG originale (mask-image), più un secondo livello chiaro per il
  // nucleo caldo della luce. Colore e maschera sono fermi rispetto al livello;
  // a muoversi è il livello intero, con lo stesso transform degli strati arancioni.
  import type { Rgb } from '@luma/api-client';
  import { baseStriscia, strati, type Strato } from '../lib/immagini';
  import { eArancio, rgbCss, effettoPerId, type IdEffetto } from '../lib/effetti';

  interface Props {
    effetto: string | undefined;
    colore: Rgb | undefined;
    acceso: boolean;
    luminosita: number;
    attivo: boolean;
  }
  let { effetto, colore, acceso, luminosita, attivo }: Props = $props();

  const e = $derived(effettoPerId(effetto));
  const colorato = $derived(e.usaColore && !eArancio(colore));
  const livello = $derived(0.3 + 0.7 * Math.max(0, Math.min(100, luminosita)) / 100);

  function stratiDi(id: IdEffetto): { lista: Strato[]; anim: string } {
    switch (id) {
      case 'tinta':
        return { lista: [strati.tinta], anim: 'fermo' };
      case 'respiro':
        return { lista: [strati.tinta], anim: 'respiro' };
      case 'onda':
        return { lista: [strati.onda], anim: 'onda' };
      case 'arcobaleno':
        return { lista: [strati.arcobaleno], anim: 'arcobaleno' };
      case 'scia':
        return { lista: [strati.scia], anim: 'scia' };
      case 'tramonto':
        return { lista: [strati.tramonto], anim: 'tramonto' };
      case 'fuoco':
        return { lista: strati.fuoco, anim: 'fuoco' };
      case 'scintille':
        return { lista: strati.scintille, anim: 'scintille' };
    }
  }
  const s = $derived(stratiDi(e.id));
</script>

<div class="parete" class:pausa={!attivo}>
  <img class="base" src={baseStriscia} alt="" width="868" height="175" />
  <div class="luce" style="opacity:{acceso ? livello : 0}">
    {#key e.id + (colorato ? '-c' : '')}
      {#each s.lista as strato, i (i)}
        <div
          class="strato {s.anim}"
          style="width:{strato.w}px;--i:{i};--n:{s.lista.length}"
        >
          {#if colorato && strato.alone}
            <div class="tinta" style="background:{rgbCss(colore!)};mask-image:url({strato.alone});-webkit-mask-image:url({strato.alone})"></div>
            <div class="tinta nucleo" style="background:color-mix(in srgb, {rgbCss(colore!)} 35%, var(--luma-knob));mask-image:url({strato.nucleo});-webkit-mask-image:url({strato.nucleo})"></div>
          {:else}
            <img src={strato.src} alt="" width={strato.w} height="175" draggable="false" />
          {/if}
        </div>
      {/each}
    {/key}
  </div>
</div>

<style>
  .parete {
    position: absolute;
    inset: 0;
    overflow: hidden;
    border-radius: inherit;
    contain: strict;
  }
  .base {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .luce {
    position: absolute;
    inset: 0;
    transition: opacity 320ms ease-out;
  }
  .strato {
    position: absolute;
    left: 0;
    top: 0;
    height: 175px;
    will-change: transform, opacity;
  }
  .strato img {
    display: block;
    width: 100%;
    height: 100%;
  }
  .tinta {
    position: absolute;
    inset: 0;
    mask-size: 100% 100%;
    -webkit-mask-size: 100% 100%;
    mask-repeat: no-repeat;
    -webkit-mask-repeat: no-repeat;
  }
  .pausa .strato {
    animation-play-state: paused !important;
  }

  .strato.fermo {
    transform: translate3d(-6px, 0, 0);
  }
  .strato.respiro {
    transform: translate3d(-6px, 0, 0);
    animation: respiro 1.7s ease-in-out infinite alternate;
  }
  .strato.onda {
    animation: onda 2.4s linear infinite;
  }
  .strato.arcobaleno {
    animation: arcobaleno 6s linear infinite;
  }
  .strato.scia {
    animation: scia 2.8s linear infinite;
  }
  .strato.tramonto {
    animation: tramonto 5s ease-in-out infinite alternate;
  }
  .strato.fuoco {
    transform: translate3d(-6px, 0, 0);
    animation: dissolvenza3 0.96s linear infinite;
    animation-delay: calc(var(--i) * -0.32s);
  }
  .strato.scintille {
    transform: translate3d(-6px, 0, 0);
    animation: dissolvenza4 2.4s linear infinite;
    animation-delay: calc(var(--i) * -0.6s);
  }

  @keyframes onda {
    from {
      transform: translate3d(-304px, 0, 0);
    }
    to {
      transform: translate3d(0, 0, 0);
    }
  }
  @keyframes arcobaleno {
    from {
      transform: translate3d(-880px, 0, 0);
    }
    to {
      transform: translate3d(0, 0, 0);
    }
  }
  @keyframes scia {
    from {
      transform: translate3d(-960px, 0, 0);
    }
    to {
      transform: translate3d(868px, 0, 0);
    }
  }
  @keyframes tramonto {
    from {
      transform: translate3d(0, 0, 0);
    }
    to {
      transform: translate3d(-412px, 0, 0);
    }
  }
  @keyframes respiro {
    from {
      opacity: 1;
    }
    to {
      opacity: 0.1;
    }
  }
  @keyframes dissolvenza3 {
    0%,
    100% {
      opacity: 1;
    }
    33.33%,
    66.67% {
      opacity: 0;
    }
  }
  @keyframes dissolvenza4 {
    0%,
    100% {
      opacity: 1;
    }
    25%,
    75% {
      opacity: 0;
    }
  }
</style>
