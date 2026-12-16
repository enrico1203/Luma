<script lang="ts">
  // Andamento della temperatura (scheda Temperatura della schermata Clima).
  // SVG statico: si ridisegna solo quando arrivano dati nuovi.
  import type { HistoryPoint } from '@luma/api-client';
  import { numero, ora, giornoBreve } from '../lib/formato';

  interface Props {
    punti: HistoryPoint[];
    periodo: '24h' | '7g';
    adesso: Date;
  }
  let { punti, periodo, adesso }: Props = $props();

  const W = 386;
  const H = 190;
  const X0 = 32;
  const X1 = 378;
  const YALTO = 40;
  const YBASSO = 180;

  const da = $derived(adesso.getTime() - (periodo === '24h' ? 24 : 24 * 7) * 3600000);
  const scala = $derived.by(() => {
    if (!punti.length) return { min: 0, max: 10 };
    const valori = punti.map((p) => p.value);
    let min = Math.floor(Math.min(...valori) / 5) * 5;
    let max = Math.ceil(Math.max(...valori) / 5) * 5;
    if (max - min < 10) max = min + 10;
    return { min, max };
  });
  const xDi = (t: number) => X0 + ((t - da) / (adesso.getTime() - da)) * (X1 - X0);
  const yDi = (v: number) => YBASSO - ((v - scala.min) / (scala.max - scala.min)) * (YBASSO - YALTO);

  const coordinate = $derived(
    punti
      .map((p) => ({ x: xDi(Date.parse(p.ts)), y: yDi(p.value) }))
      .filter((p) => p.x >= X0 - 0.5 && p.x <= X1 + 0.5),
  );

  // curva morbida (Catmull-Rom convertita in Bézier)
  const linea = $derived.by(() => {
    const c = coordinate;
    if (c.length < 2) return '';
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
  });
  const area = $derived(
    linea ? `${linea} L${coordinate[coordinate.length - 1].x.toFixed(1)},${YBASSO} L${coordinate[0].x.toFixed(1)},${YBASSO} Z` : '',
  );
  const ultimo = $derived(coordinate[coordinate.length - 1]);

  const etichette = $derived.by(() => {
    const out: Array<{ x: number; testo: string }> = [];
    if (periodo === '24h') {
      const t = new Date(da);
      t.setMinutes(0, 0, 0);
      t.setHours(Math.ceil((t.getHours() + 1) / 6) * 6);
      for (let x = t.getTime(); x < adesso.getTime() - 2 * 3600000; x += 6 * 3600000) out.push({ x: xDi(x), testo: ora(x) });
    } else {
      const t = new Date(da);
      t.setHours(24, 0, 0, 0);
      for (let x = t.getTime(); x < adesso.getTime() - 12 * 3600000; x += 24 * 3600000) out.push({ x: xDi(x + 12 * 3600000), testo: giornoBreve(new Date(x)) });
    }
    return out;
  });
  const meta = $derived((scala.min + scala.max) / 2);
</script>

<div class="grafico">
  <svg width={W} height={H} viewBox="0 0 {W} {H}" role="img" aria-label="Andamento della temperatura">
    {#each [scala.max, meta, scala.min] as v, i (i)}
      <line x1={X0} x2={X1} y1={yDi(v)} y2={yDi(v)} class="griglia" />
      <text x="0" y={yDi(v) + 4} class="asse">{numero(v)}°</text>
    {/each}
    {#if area}
      <path d={area} class="area" />
      <path d={linea} class="linea" />
    {/if}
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
