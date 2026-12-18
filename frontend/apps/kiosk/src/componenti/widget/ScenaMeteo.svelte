<script lang="ts">
  // Cielo animato del meteo. Solo elementi HTML con transform e opacity, così il
  // compositore della GPU li muove senza ridisegnare. Le misure sono in em:
  // 1em è un centesimo del lato della scena.
  import type { Cielo } from '../../lib/widget';

  interface Props {
    cielo: Cielo;
    /** lato della scena in px */
    lato: number;
    animato?: boolean;
  }
  let { cielo, lato, animato = true }: Props = $props();

  const conSole = $derived(cielo === 'sereno' || cielo === 'variabile');
  const nuvole = $derived(
    cielo === 'variabile' ? 1 : cielo === 'nuvoloso' || cielo === 'pioggia' || cielo === 'neve' || cielo === 'temporale' ? 2 : 0,
  );
  const gocce = [12, 30, 48, 66, 22, 58];
</script>

<div class="scena {cielo}" class:ferma={!animato} style="width:{lato}px;height:{lato}px;font-size:{lato / 100}px" aria-hidden="true">
  {#if conSole}
    <div class="sole" class:dietro={cielo === 'variabile'}>
      <div class="raggi">
        {#each Array.from({ length: 8 }, (_, i) => i) as i (i)}
          <span style="transform:rotate({i * 45}deg) translateY(-30em)"></span>
        {/each}
      </div>
      <div class="disco"></div>
    </div>
  {/if}

  {#if cielo === 'notte'}
    <div class="luna"><div class="ombra"></div></div>
    {#each [[18, 22, 0], [78, 16, 1.1], [70, 70, 2.2]] as [x, y, ritardo], i (i)}
      <span class="stella" style="left:{x}em;top:{y}em;animation-delay:-{ritardo}s"></span>
    {/each}
  {/if}

  {#if cielo === 'nebbia'}
    {#each [30, 48, 66] as y, i (y)}
      <span class="banco" style="top:{y}em;animation-delay:-{i * 1.6}s"></span>
    {/each}
  {/if}

  {#if nuvole === 2}
    <div class="nuvola lontana"></div>
  {/if}
  {#if nuvole}
    <div class="nuvola vicina" class:piccola={cielo === 'variabile'}></div>
  {/if}

  {#if cielo === 'pioggia' || cielo === 'temporale'}
    {#each gocce as x, i (i)}
      <span class="goccia" style="left:{x + 10}em;animation-delay:-{(i * 0.37) % 1}s"></span>
    {/each}
  {/if}
  {#if cielo === 'neve'}
    {#each gocce as x, i (i)}
      <span class="fiocco" style="left:{x + 10}em;animation-delay:-{(i * 0.9) % 3}s"></span>
    {/each}
  {/if}
  {#if cielo === 'temporale'}
    <span class="lampo"></span>
  {/if}
</div>

<style>
  .scena {
    position: relative;
    flex: none;
    contain: layout paint;
  }
  .scena > *,
  .scena .sole > * {
    position: absolute;
  }
  .ferma *,
  .ferma *::before,
  .ferma *::after {
    animation: none !important;
  }
  /* senza animazione gocce, fiocchi e lampo restano visibili a metà caduta */
  .ferma .goccia,
  .ferma .fiocco {
    opacity: 0.9;
    transform: translateY(8em);
  }
  .ferma .lampo {
    opacity: 1;
  }

  /* sole */
  .sole {
    left: 20em;
    top: 20em;
    width: 60em;
    height: 60em;
  }
  .sole.dietro {
    left: 6em;
    top: 4em;
    transform: scale(0.8);
  }
  .disco {
    inset: 14em;
    border-radius: 50%;
    background: var(--luma-accent-yellow);
    animation: respiro 4s ease-in-out infinite alternate;
  }
  .raggi {
    inset: 0;
    animation: gira 24s linear infinite;
  }
  .raggi span {
    position: absolute;
    left: 28em;
    top: 26em;
    width: 4em;
    height: 8em;
    border-radius: 2em;
    background: var(--luma-accent);
    transform-origin: 2em 4em;
  }

  /* notte */
  .luna {
    left: 24em;
    top: 18em;
    width: 50em;
    height: 50em;
    border-radius: 50%;
    background: var(--luma-accent-yellow);
    overflow: hidden;
    animation: respiro 5s ease-in-out infinite alternate;
  }
  .ombra {
    position: absolute;
    left: 16em;
    top: -8em;
    width: 50em;
    height: 50em;
    border-radius: 50%;
    background: var(--luma-surface);
  }
  .stella {
    width: 4em;
    height: 4em;
    border-radius: 50%;
    background: var(--luma-accent-yellow);
    animation: brilla 3.3s ease-in-out infinite;
  }

  /* nuvole: un corpo arrotondato con due gobbe */
  .nuvola {
    width: 64em;
    height: 26em;
    border-radius: 13em;
    background: var(--luma-surface-3);
  }
  .nuvola::before,
  .nuvola::after {
    content: '';
    position: absolute;
    border-radius: 50%;
    background: inherit;
  }
  .nuvola::before {
    left: 10em;
    top: -14em;
    width: 26em;
    height: 26em;
  }
  .nuvola::after {
    left: 26em;
    top: -22em;
    width: 32em;
    height: 32em;
  }
  .vicina {
    left: 22em;
    top: 46em;
    animation: deriva 7s ease-in-out infinite alternate;
  }
  .vicina.piccola {
    left: 30em;
    top: 52em;
    transform: scale(0.85);
    animation-name: deriva-piccola;
  }
  .lontana {
    left: 4em;
    top: 32em;
    opacity: 0.6;
    transform: scale(0.75);
    animation: deriva-lontana 9s ease-in-out infinite alternate;
  }

  /* pioggia, neve, lampo, nebbia */
  .goccia {
    top: 72em;
    width: 2.4em;
    height: 10em;
    border-radius: 2em;
    background: var(--luma-accent);
    opacity: 0;
    animation: cade 1s linear infinite;
  }
  .fiocco {
    top: 70em;
    width: 5em;
    height: 5em;
    border-radius: 50%;
    background: var(--luma-alpha-text-40);
    opacity: 0;
    animation: nevica 3s linear infinite;
  }
  .lampo {
    left: 44em;
    top: 62em;
    width: 16em;
    height: 30em;
    background: var(--luma-accent-yellow);
    clip-path: polygon(40% 0, 100% 0, 62% 42%, 92% 42%, 20% 100%, 38% 54%, 8% 54%);
    opacity: 0;
    animation: lampeggia 4.5s linear infinite;
  }
  .banco {
    left: 10em;
    width: 80em;
    height: 8em;
    border-radius: 4em;
    background: var(--luma-alpha-text-14);
    animation: deriva 6s ease-in-out infinite alternate;
  }

  @keyframes gira {
    to {
      transform: rotate(360deg);
    }
  }
  @keyframes respiro {
    to {
      transform: scale(1.05);
    }
  }
  @keyframes brilla {
    0%,
    100% {
      opacity: 0.2;
    }
    50% {
      opacity: 1;
    }
  }
  @keyframes deriva {
    from {
      transform: translateX(-4em);
    }
    to {
      transform: translateX(4em);
    }
  }
  @keyframes deriva-piccola {
    from {
      transform: translateX(-3em) scale(0.85);
    }
    to {
      transform: translateX(5em) scale(0.85);
    }
  }
  @keyframes deriva-lontana {
    from {
      transform: translateX(5em) scale(0.75);
    }
    to {
      transform: translateX(-5em) scale(0.75);
    }
  }
  @keyframes cade {
    0% {
      transform: translateY(0);
      opacity: 0;
    }
    20% {
      opacity: 0.9;
    }
    100% {
      transform: translateY(22em);
      opacity: 0;
    }
  }
  @keyframes nevica {
    0% {
      transform: translate(0, 0);
      opacity: 0;
    }
    25% {
      opacity: 1;
    }
    50% {
      transform: translate(3em, 12em);
    }
    100% {
      transform: translate(-2em, 26em);
      opacity: 0;
    }
  }
  @keyframes lampeggia {
    0%,
    86%,
    100% {
      opacity: 0;
    }
    88%,
    92% {
      opacity: 1;
    }
    90% {
      opacity: 0.2;
    }
  }
</style>
