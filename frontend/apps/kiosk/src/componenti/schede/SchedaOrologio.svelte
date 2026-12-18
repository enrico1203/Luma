<script lang="ts">
  // Tre orologi: analogico, digitale, a parole.
  // Le lancette girano con un'animazione CSS che parte dall'ora giusta (ritardo
  // negativo): nessun aggiornamento da JavaScript ogni secondo. Ogni ora si
  // ricrea il quadrante, così anche dopo ore non si accumula scarto.
  import type { CardSize } from '@luma/api-client';
  import { orologio } from '../../lib/orologio.svelte';
  import { dataLunga, giornoSettimana, ora } from '../../lib/formato';
  import { oraInParole } from '../../lib/widget';

  interface Props {
    tipo: 'analogico' | 'digitale' | 'parole';
    misura: CardSize;
  }
  let { tipo, misura }: Props = $props();

  const adesso = $derived(orologio.adesso);
  const giro = $derived(adesso.getHours());

  function ritardi() {
    const d = new Date();
    const s = d.getSeconds() + d.getMilliseconds() / 1000;
    const m = d.getMinutes() * 60 + s;
    const h = (d.getHours() % 12) * 3600 + m;
    return { s: -s, m: -m, h: -h };
  }
  const lato = $derived(misura === 'small' ? 76 : misura === 'medium' ? 178 : 190);
  const tacche = Array.from({ length: 12 }, (_, i) => i);
</script>

<div class="orologio {tipo} {misura}">
  {#if tipo === 'analogico'}
    {#key giro}
      {@const r = ritardi()}
      <div class="quadrante" style="width:{lato}px;height:{lato}px" aria-label="Ore {ora(adesso)}" role="img">
        {#each tacche as i (i)}
          <span class="tacca" class:grande={i % 3 === 0} style="transform:rotate({i * 30}deg)"></span>
        {/each}
        <div class="braccio" style="animation-duration:43200s;animation-delay:{r.h}s"><span class="ore"></span></div>
        <div class="braccio" style="animation-duration:3600s;animation-delay:{r.m}s"><span class="minuti"></span></div>
        {#if misura !== 'small'}
          <div class="braccio" style="animation-duration:60s;animation-delay:{r.s}s"><span class="secondi"></span></div>
        {/if}
        <span class="perno"></span>
      </div>
    {/key}
    {#if misura !== 'medium'}
      <div class="accanto">
        <div class="giorno">{giornoSettimana(adesso)}</div>
        {#if misura === 'large'}
          <div class="ora-digitale">{ora(adesso)}</div>
          <div class="data">{dataLunga(adesso).replace(/^\S+\s/, '')}</div>
        {:else}
          <div class="data">{adesso.getDate()}</div>
        {/if}
      </div>
    {/if}
  {:else if tipo === 'digitale'}
    {@const [hh, mm] = ora(adesso).split(':')}
    <div class="cifre">{hh}<span class="due-punti">:</span>{mm}</div>
    <div class="data">{misura === 'small' ? giornoSettimana(adesso) : dataLunga(adesso)}</div>
  {:else}
    <p class="parole">
      {#each oraInParole(adesso) as p, i (i)}<span class:forte={p.forte}>{p.testo}</span>{' '}{/each}
    </p>
  {/if}
</div>

<style>
  .orologio {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: center;
  }
  .analogico {
    flex-direction: row;
    align-items: center;
    justify-content: center;
    gap: 24px;
  }
  .analogico.small {
    justify-content: flex-start;
    padding: 14px 20px;
    gap: 18px;
  }

  /* quadrante */
  .quadrante {
    position: relative;
    flex: none;
    border-radius: 50%;
    background: var(--luma-bg);
  }
  .tacca {
    position: absolute;
    inset: 0;
  }
  .tacca::before {
    content: '';
    position: absolute;
    left: calc(50% - 1px);
    top: 6%;
    width: 2px;
    height: 5%;
    border-radius: 1px;
    background: var(--luma-alpha-text-40);
  }
  .tacca.grande::before {
    left: calc(50% - 2px);
    width: 4px;
    height: 9%;
    background: var(--luma-text);
  }
  .braccio {
    position: absolute;
    inset: 0;
    animation-name: gira;
    animation-timing-function: linear;
    animation-iteration-count: infinite;
  }
  .braccio span {
    position: absolute;
    left: 50%;
    bottom: 50%;
    border-radius: 4px;
    transform: translateX(-50%);
  }
  .ore {
    width: 6px;
    height: 27%;
    background: var(--luma-text);
  }
  .minuti {
    width: 4px;
    height: 38%;
    background: var(--luma-text);
  }
  .secondi {
    width: 2px;
    height: 42%;
    background: var(--luma-accent);
  }
  .small .ore {
    width: 4px;
  }
  .small .minuti {
    width: 3px;
  }
  .perno {
    position: absolute;
    left: calc(50% - 5px);
    top: calc(50% - 5px);
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .accanto .giorno {
    font-size: 16px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  .accanto .ora-digitale {
    font-size: 44px;
    font-weight: 800;
    line-height: 50px;
    font-variant-numeric: tabular-nums;
  }
  .accanto .data {
    font-size: 16px;
    font-weight: 600;
  }
  .small .accanto .data {
    font-size: 34px;
    font-weight: 800;
    line-height: 38px;
  }
  @keyframes gira {
    to {
      transform: rotate(360deg);
    }
  }

  /* digitale */
  .cifre {
    font-size: 64px;
    font-weight: 800;
    line-height: 68px;
    letter-spacing: -1px;
    font-variant-numeric: tabular-nums;
  }
  .large .cifre {
    font-size: 104px;
    line-height: 108px;
    letter-spacing: -3px;
  }
  .small .cifre {
    font-size: 40px;
    line-height: 44px;
  }
  .due-punti {
    display: inline-block;
    color: var(--luma-accent);
    animation: battito 2s steps(1, end) infinite;
  }
  .digitale .data {
    margin-top: 4px;
    font-size: 16px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  .large.digitale .data {
    font-size: 20px;
  }
  @keyframes battito {
    50% {
      opacity: 0.2;
    }
  }

  /* parole */
  .parole {
    margin: 0;
    font-size: 26px;
    font-weight: 600;
    line-height: 32px;
    color: var(--luma-alpha-text-40);
  }
  .large .parole {
    font-size: 40px;
    line-height: 48px;
  }
  .small .parole {
    font-size: 18px;
    line-height: 23px;
  }
  .forte {
    font-weight: 800;
    color: var(--luma-text);
  }
</style>
