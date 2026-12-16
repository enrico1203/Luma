<script lang="ts">
  // Anteprima della striscia nel tema scuro: 28 LED in fila, come nella
  // schermata striscia-led-scura. Ogni LED ha un'animazione CSS di sola
  // opacità, sfasata in base alla posizione: onda, scia e respiro si vedono
  // senza cambiare colori o dimensioni.
  import type { Rgb } from '@luma/api-client';
  import { effettoPerId, rgbCss } from '../lib/effetti';

  interface Props {
    effetto: string | undefined;
    colore: Rgb | undefined;
    acceso: boolean;
    luminosita: number;
    attivo: boolean;
  }
  let { effetto, colore, acceso, luminosita, attivo }: Props = $props();

  const N = 28;
  const e = $derived(effettoPerId(effetto));

  function hsl(h: number): Rgb {
    const f = (n: number) => {
      const k = (n + h / 30) % 12;
      return Math.round(255 * (0.5 - 0.5 * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
    };
    return [f(0), f(8), f(4)];
  }

  function mescola(a: Rgb, b: Rgb, t: number): Rgb {
    return [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t)) as Rgb;
  }

  const punti = $derived.by(() => {
    const base = colore ?? [255, 122, 0];
    return Array.from({ length: N }, (_, i) => {
      if (e.usaColore) return base;
      if (e.id === 'arcobaleno') return hsl((i * 360) / N);
      if (e.id === 'tramonto') {
        const p = e.punti.map((x) => x[0]!) as Rgb[];
        const t = (i / (N - 1)) * (p.length - 1);
        const k = Math.min(p.length - 2, Math.floor(t));
        return mescola(p[k], p[k + 1], t - k);
      }
      const lista = (e.puntiScuro ?? e.punti).map((x) => x[0] ?? base);
      return lista[i % lista.length];
    });
  });
  const livello = $derived(0.35 + 0.65 * Math.max(0, Math.min(100, luminosita)) / 100);
</script>

<div class="striscia" class:pausa={!attivo}>
  <div class="punti {e.id}" style="opacity:{acceso ? livello : 0.25}">
    {#each punti as c, i (i)}
      <span class="led" style="--c:{rgbCss(c)};--i:{i};--n:{N}"></span>
    {/each}
  </div>
</div>

<style>
  .striscia {
    position: relative;
    height: 54px;
    border-radius: 999px;
    background: var(--luma-alpha-surface-70);
    box-shadow: inset 0 0 0 1px var(--luma-alpha-text-10);
    padding: 0 22px;
    display: flex;
    align-items: center;
  }
  .punti {
    flex: 1;
    display: flex;
    justify-content: space-between;
    transition: opacity 320ms ease-out;
  }
  .led {
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: var(--c);
    box-shadow: 0 0 16px 2px color-mix(in srgb, var(--c) 70%, transparent);
    opacity: 0.9;
    will-change: opacity;
  }
  .pausa .led {
    animation-play-state: paused !important;
  }
  .onda .led {
    animation: onda 2.4s ease-in-out infinite;
    animation-delay: calc(var(--i) * -2.4s / 14);
  }
  .respiro .led {
    animation: respiro 1.7s ease-in-out infinite alternate;
  }
  .scia .led {
    animation: scia 2.8s linear infinite;
    animation-delay: calc((var(--i) / var(--n)) * 2.8s - 2.8s);
  }
  .arcobaleno .led {
    animation: onda 3s ease-in-out infinite;
    animation-delay: calc(var(--i) * -3s / 28);
  }
  .fuoco .led {
    animation: fuoco calc(0.5s + mod(var(--i) * 7, 5) * 0.09s) steps(4, jump-none) infinite alternate;
  }
  .scintille .led {
    animation: scintilla calc(1.4s + mod(var(--i) * 5, 7) * 0.2s) ease-out infinite;
    animation-delay: calc(mod(var(--i) * 3, 11) * -0.23s);
  }
  .tramonto .led {
    animation: respiro 5s ease-in-out infinite alternate;
  }
  @keyframes onda {
    0%,
    100% {
      opacity: 1;
    }
    50% {
      opacity: 0.14;
    }
  }
  @keyframes respiro {
    from {
      opacity: 1;
    }
    to {
      opacity: 0.12;
    }
  }
  @keyframes scia {
    0% {
      opacity: 1;
    }
    8% {
      opacity: 0.65;
    }
    20% {
      opacity: 0.4;
    }
    35% {
      opacity: 0.2;
    }
    55%,
    100% {
      opacity: 0.08;
    }
  }
  @keyframes fuoco {
    from {
      opacity: 1;
    }
    to {
      opacity: 0.45;
    }
  }
  @keyframes scintilla {
    0%,
    100% {
      opacity: 0.12;
    }
    8% {
      opacity: 1;
    }
    30% {
      opacity: 0.12;
    }
  }
</style>
