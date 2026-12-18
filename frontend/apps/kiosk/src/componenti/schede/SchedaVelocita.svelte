<script lang="ts">
  // Velocità di internet misurata dall'hub ogni 30 minuti (connettore speedtest).
  import type { CardSize, SpeedtestData } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { numero, quando } from '../../lib/formato';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const conn = $derived(luma.stato?.connectors?.speedtest);
  const d = $derived(conn?.data as SpeedtestData | undefined);
  const mbps = (v: number) => numero(v, v < 10 ? 1 : 0);

  // andamento del download: linea sulle ultime misure
  const W = 156;
  const H = 54;
  const linea = $derived.by(() => {
    const punti = (d?.history ?? []).slice(-24).map((h) => h.download_mbps);
    if (punti.length < 2) return '';
    const max = Math.max(...punti) || 1;
    return punti.map((v, i) => `${((i / (punti.length - 1)) * W).toFixed(1)},${(H - (v / max) * (H - 4) - 2).toFixed(1)}`).join(' ');
  });
</script>

<div class="vel {misura}">
  {#if misura !== 'small'}<Etichetta icona="wifi" testo="Velocità di internet" />{/if}
  {#if !conn}
    <p class="vuoto">Speed test non attivo</p>
  {:else if !d?.download_mbps && d?.download_mbps !== 0}
    <div class="corpo">
      <p class="vuoto">{d?.running ? 'Misura in corso' : conn.status === 'error' ? 'Misura non riuscita' : 'Prima misura tra poco'}</p>
      {#if d?.running}<div class="barra"><span></span></div>{/if}
    </div>
  {:else}
    <div class="corpo">
      <div class="principale">
        <span class="n">{mbps(d.download_mbps)}</span>
        <span class="u">Mb/s</span>
      </div>
      <div class="altri">
        <span>↑ {mbps(d.upload_mbps ?? 0)} Mb/s</span>
        {#if misura !== 'small'}<span>Ping {numero(d.ping_ms ?? 0)} ms</span>{/if}
      </div>
      {#if misura === 'large' && linea}
        <svg class="andamento" width={W} height={H} viewBox="0 0 {W} {H}" aria-hidden="true">
          <polyline points={linea} />
        </svg>
      {/if}
    </div>
    {#if misura !== 'small'}
      <div class="piede">
        {#if d.running}
          <div class="barra"><span></span></div>
        {:else if d.measured_at}
          Misurata {quando(orologio.adesso, new Date(d.measured_at)).toLowerCase()}
        {/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .vel {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .small {
    justify-content: center;
    padding: 12px 20px;
  }
  .corpo {
    position: relative;
  }
  .principale {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }
  .n {
    font-size: 52px;
    font-weight: 800;
    line-height: 56px;
    letter-spacing: -1px;
    font-variant-numeric: tabular-nums;
  }
  .small .n {
    font-size: 34px;
    line-height: 38px;
  }
  .u {
    font-size: 16px;
    font-weight: 700;
    color: var(--luma-alpha-text-60);
  }
  .altri {
    display: flex;
    gap: 14px;
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  .andamento {
    position: absolute;
    right: 0;
    top: 0;
  }
  polyline {
    fill: none;
    stroke: var(--luma-accent);
    stroke-width: 3;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  .piede {
    font-size: 13px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .barra {
    height: 6px;
    border-radius: 3px;
    background: var(--luma-alpha-text-10);
    overflow: hidden;
  }
  .barra span {
    display: block;
    width: 40%;
    height: 100%;
    border-radius: 3px;
    background: var(--luma-accent);
    animation: corre 1.4s ease-in-out infinite;
  }
  @keyframes corre {
    from {
      transform: translateX(-100%);
    }
    to {
      transform: translateX(250%);
    }
  }
  .vuoto {
    margin: 0 0 8px;
    font-size: 16px;
    color: var(--luma-alpha-text-70);
  }
</style>
