<script lang="ts">
  // Previsioni dei prossimi giorni: icona ferma, massima, minima e pioggia.
  import type { CardSize, WeatherData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { giornoBreve, giornoRelativo, gradi, maiuscola } from '../../lib/formato';
  import { cielo } from '../../lib/widget';
  import ScenaMeteo from '../widget/ScenaMeteo.svelte';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const w = $derived(luma.stato?.connectors?.weather?.data as WeatherData | undefined);
  // da domani; la scheda piccola mostra solo domani
  const giorni = $derived((w?.days ?? []).slice(1, misura === 'large' ? 5 : misura === 'medium' ? 3 : 2));
  const nome = (data: string) => {
    const d = new Date(data + 'T12:00:00');
    return giornoRelativo(orologio.adesso, d) === 'domani' ? 'Domani' : maiuscola(giornoBreve(d));
  };
</script>

<div class="prev {misura}">
  <Etichetta icona="sun" testo="Previsioni" />
  {#if !giorni.length}
    <p class="vuoto">Non disponibili</p>
  {:else if misura === 'small'}
    {@const g = giorni[0]}
    <div class="riga-piccola">
      <ScenaMeteo cielo={cielo(g.condition)} lato={44} animato={false} />
      <div>
        <div class="max">{nome(g.date)} {gradi(g.max_c, 0)}</div>
        <div class="min">{maiuscola(g.condition)}</div>
      </div>
    </div>
  {:else}
    <div class="giorni" class:colonne={misura === 'large'}>
      {#each giorni as g (g.date)}
        <div class="giorno">
          <span class="nome">{nome(g.date)}</span>
          <ScenaMeteo cielo={cielo(g.condition)} lato={misura === 'large' ? 52 : 36} animato={false} />
          <span class="max">{gradi(g.max_c, 0)}</span>
          <span class="min">{gradi(g.min_c, 0)}</span>
          {#if misura === 'large'}<span class="pioggia">{g.rain_percent ?? 0}%</span>{/if}
        </div>
      {/each}
    </div>
  {/if}
</div>

<style>
  .prev {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .giorni {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .giorno {
    display: grid;
    grid-template-columns: 1fr 36px 40px 36px;
    align-items: center;
    gap: 6px;
    font-size: 15px;
    font-weight: 600;
  }
  .colonne {
    flex-direction: row;
    justify-content: space-between;
  }
  .colonne .giorno {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .nome {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  .max {
    font-size: 17px;
    font-weight: 700;
    text-align: right;
  }
  .min {
    color: var(--luma-alpha-text-55);
    text-align: right;
  }
  .colonne .max,
  .colonne .min {
    text-align: center;
  }
  .pioggia {
    font-size: 13px;
    color: var(--luma-accent-light);
  }
  .riga-piccola {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .riga-piccola .max,
  .riga-piccola .min {
    text-align: left;
  }
  .riga-piccola .min {
    font-size: 13px;
  }
  .vuoto {
    font-size: 16px;
    color: var(--luma-alpha-text-70);
  }
</style>
