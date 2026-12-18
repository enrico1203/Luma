<script lang="ts">
  // Fase della luna calcolata sul display, senza servizi esterni.
  import type { CardSize } from '@luma/api-client';
  import { orologio } from '../../lib/orologio.svelte';
  import { numero } from '../../lib/formato';
  import { luna, percorsoLuna } from '../../lib/widget';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const l = $derived(luna(orologio.adesso));
  const r = $derived(misura === 'small' ? 30 : misura === 'medium' ? 52 : 70);
  const piena = $derived(Math.round(l.piena));
</script>

<div class="luna {misura}">
  <svg width={r * 2} height={r * 2} viewBox="0 0 {r * 2} {r * 2}" role="img" aria-label="{l.nome}, illuminata al {Math.round(l.luce * 100)}%">
    <circle cx={r} cy={r} r={r} class="buio" />
    <path d={percorsoLuna(l.fase, r)} class="chiaro" />
  </svg>
  <div class="testi">
    {#if misura !== 'small'}<Etichetta icona="clock" testo="Luna" />{/if}
    <div>
      <div class="nome">{l.nome}</div>
      <div class="nota">Illuminata al {numero(l.luce * 100)}%</div>
      {#if misura === 'large'}
        <div class="nota">{piena === 0 ? 'Luna piena stanotte' : piena === 1 ? 'Luna piena domani' : `Luna piena tra ${piena} giorni`}</div>
      {/if}
    </div>
  </div>
</div>

<style>
  .luna {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    align-items: center;
    gap: 20px;
  }
  .medium {
    flex-direction: column-reverse;
    align-items: stretch;
    justify-content: space-between;
  }
  .medium svg {
    position: absolute;
    right: 18px;
    top: 18px;
  }
  .large {
    gap: 28px;
    padding-left: 32px;
  }
  .small {
    padding: 14px 20px;
    gap: 14px;
  }
  svg {
    flex: none;
  }
  .buio {
    fill: var(--luma-alpha-text-10);
  }
  .chiaro {
    fill: var(--luma-accent-yellow);
  }
  .testi {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 18px;
    min-width: 0;
  }
  .medium .testi {
    flex: 1;
  }
  .nome {
    font-size: 20px;
    font-weight: 700;
    line-height: 25px;
  }
  .small .nome {
    font-size: 16px;
    line-height: 20px;
  }
  .nota {
    margin-top: 2px;
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
  .small .nota {
    font-size: 13px;
  }
</style>
