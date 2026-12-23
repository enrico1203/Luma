<script lang="ts">
  // Andamento di una misura (scheda grande della schermata Clima).
  // SVG statico: si ridisegna solo quando arrivano dati nuovi.
  import type { HistoryPoint } from '@luma/api-client';
  import { PERIODI, divisioni, tacche, testoTacca, tratti, type Periodo } from '@luma/ui';
  import { numero } from '../lib/formato';

  interface Props {
    punti: HistoryPoint[];
    periodo: Periodo;
    adesso: Date;
    nome: string;
    /** unità attaccata ai numeri dell'asse, per esempio ° */
    unita?: string;
    /** ampiezza minima della scala: le piccole oscillazioni restano piccole */
    ampiezza?: number;
  }
  let { punti, periodo, adesso, nome, unita = '', ampiezza = 0 }: Props = $props();

  const W = 386;
  const H = 190;
  const X0 = 40;
  const X1 = 378;
  const YALTO = 40;
  const YBASSO = 180;

  const da = $derived(adesso.getTime() - PERIODI[periodo].ore * 3600000);
  const righe = $derived.by(() => {
    if (!punti.length) return [0, 10];
    const valori = punti.map((p) => p.value);
    return divisioni(Math.min(...valori), Math.max(...valori), ampiezza);
  });
  const scala = $derived({ min: righe[0], max: righe[righe.length - 1] });
  const xDi = (t: number) => X0 + ((t - da) / (adesso.getTime() - da)) * (X1 - X0);
  const yDi = (v: number) => YBASSO - ((v - scala.min) / (scala.max - scala.min)) * (YBASSO - YALTO);

  interface Coordinata {
    x: number;
    y: number;
  }
  // curva morbida (Catmull-Rom convertita in Bézier)
  function curva(c: Coordinata[]): string {
    let d = `M${c[0].x.toFixed(1)},${c[0].y.toFixed(1)}`;
    for (let i = 0; i < c.length - 1; i++) {
      const p0 = c[Math.max(0, i - 1)];
      const p1 = c[i];
      const p2 = c[i + 1];
      const p3 = c[Math.min(c.length - 1, i + 2)];
      const c1x = p1.x + (p2.x - p0.x) / 6;
      const c1y = p1.y + (p2.y - p0.y) / 6;
      const c2x = p2.x - (p3.x - p1.x) / 6;
      const c2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2.x.toFixed(1)},${p2.y.toFixed(1)}`;
    }
    return d;
  }
  const linee = $derived(
    tratti(punti, periodo)
      .map((t) => t.map((p) => ({ x: xDi(Date.parse(p.ts)), y: yDi(p.value) })).filter((p) => p.x >= X0 - 0.5 && p.x <= X1 + 0.5))
      .filter((c) => c.length)
      .map((c) => {
        const linea = curva(c);
        return { linea, area: `${linea} L${c[c.length - 1].x.toFixed(1)},${YBASSO} L${c[0].x.toFixed(1)},${YBASSO} Z`, ultimo: c[c.length - 1] };
      }),
  );
  const ultimo = $derived(linee[linee.length - 1]?.ultimo);
  const etichette = $derived(
    tacche(periodo, da, adesso.getTime())
      .map((t) => ({ x: xDi(t), testo: testoTacca(periodo, t) }))
      .filter((e) => e.x > X0 && e.x < X1 - 44),
  );
</script>

<div class="grafico">
  <svg width={W} height={H} viewBox="0 0 {W} {H}" role="img" aria-label="Andamento: {nome}">
    {#each righe as v (v)}
      <line x1={X0} x2={X1} y1={yDi(v)} y2={yDi(v)} class="griglia" />
      <text x="0" y={yDi(v) + 4} class="asse">{numero(v)}{unita}</text>
    {/each}
    {#each linee as l, i (i)}
      <path d={l.area} class="area" />
      <path d={l.linea} class="linea" />
    {/each}
    {#if ultimo}
      <circle cx={ultimo.x} cy={ultimo.y} r="7.5" class="punto" />
    {/if}
  </svg>
  <div class="ore">
    {#each etichette as e (e.x)}
      <span style="left:{e.x}px">{e.testo}</span>
    {/each}
    <span class="ora" style="left:{X1}px">ora</span>
  </div>
</div>

<style>
  .grafico {
    position: relative;
    width: 386px;
  }
  svg {
    display: block;
    overflow: visible;
  }
  .griglia {
    stroke: var(--luma-alpha-text-14);
    stroke-width: 1;
  }
  .asse {
    font-size: 12px;
    font-weight: 500;
    fill: var(--luma-alpha-text-70);
  }
  .area {
    fill: var(--luma-alpha-accent-18);
  }
  .linea {
    fill: none;
    stroke: var(--luma-accent);
    stroke-width: 3;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .punto {
    fill: var(--luma-accent);
    stroke: var(--luma-surface);
    stroke-width: 3;
  }
  .ore {
    position: relative;
    height: 16px;
    margin-top: 8px;
  }
  .ore span {
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    font-size: 12px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
    white-space: nowrap;
  }
  .ore .ora {
    transform: translateX(-60%);
  }
</style>
