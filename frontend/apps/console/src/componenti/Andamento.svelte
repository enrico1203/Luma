<script lang="ts">
  // Andamento di una misura: linea dei valori, banda tra minimo e massimo, lettura al passaggio del cursore.
  import { PERIODI, divisioni, tacche, testoTacca, tratti, type Periodo, type Punto } from '@luma/ui';

  interface Props {
    nome: string;
    unita?: string | null;
    punti: Punto[];
    periodo: Periodo;
    a: number;
  }
  let { nome, unita, punti, periodo, a }: Props = $props();

  const ALTEZZA = 150;
  const SOPRA = 8;
  const SOTTO = 22;
  const SINISTRA = 44;
  let larghezza = $state(320);

  const da = $derived(a - PERIODI[periodo].ore * 3600e3);
  const righe = $derived.by(() => {
    const bassi = punti.map((p) => p.min ?? p.value);
    const alti = punti.map((p) => p.max ?? p.value);
    return divisioni(Math.min(...bassi), Math.max(...alti));
  });
  const x = (t: number) => SINISTRA + ((t - da) / (a - da)) * (larghezza - SINISTRA - 8);
  const y = (v: number) => {
    const [basso, alto] = [righe[0], righe[righe.length - 1]];
    return ALTEZZA - SOTTO - ((v - basso) / (alto - basso)) * (ALTEZZA - SOTTO - SOPRA);
  };
  const px = (p: Punto) => x(Date.parse(p.ts));
  const linee = $derived(
    tratti(punti, periodo).map((t) => ({
      linea: t.map((p) => `${px(p)},${y(p.value)}`).join(' '),
      banda: [...t.map((p) => `${px(p)},${y(p.max ?? p.value)}`), ...t.toReversed().map((p) => `${px(p)},${y(p.min ?? p.value)}`)].join(' '),
      solo: t.length === 1 ? t[0] : null,
    })),
  );
  const numero = (v: number) => v.toLocaleString('it', { maximumFractionDigits: 2 });
  const testo = (v: number) => `${numero(v)}${unita ? ` ${unita}` : ''}`;
  const momento = (ts: string) =>
    new Date(ts).toLocaleString('it', periodo === '1a' ? { day: 'numeric', month: 'long' } : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

  let scelto = $state<number | null>(null);
  const attivo = $derived(scelto === null ? undefined : punti[Math.min(scelto, punti.length - 1)]);
  function vicino(e: PointerEvent) {
    const qui = e.clientX - (e.currentTarget as Element).getBoundingClientRect().left;
    let migliore = 0;
    for (let i = 1; i < punti.length; i++)
      if (Math.abs(px(punti[i]) - qui) < Math.abs(px(punti[migliore]) - qui)) migliore = i;
    scelto = migliore;
  }
  function tasti(e: KeyboardEvent) {
    const passo = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!passo) return;
    e.preventDefault();
    scelto = Math.max(0, Math.min(punti.length - 1, (scelto ?? punti.length) + passo));
  }
</script>

<div class="andamento" bind:clientWidth={larghezza}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <svg
    width={larghezza}
    height={ALTEZZA}
    role="img"
    tabindex="0"
    aria-label="{nome}, {PERIODI[periodo].nome}: da {testo(Math.min(...punti.map((p) => p.min ?? p.value)))} a {testo(Math.max(...punti.map((p) => p.max ?? p.value)))}"
    onpointermove={vicino}
    onpointerdown={vicino}
    onpointerleave={() => (scelto = null)}
    onkeydown={tasti}
    onblur={() => (scelto = null)}
  >
    {#each righe as v (v)}
      <line class="riga" x1={SINISTRA} x2={larghezza - 8} y1={y(v)} y2={y(v)} />
      <text x={SINISTRA - 8} y={y(v) + 4} text-anchor="end">{numero(v)}</text>
    {/each}
    {#each tacche(periodo, da, a).filter((t) => x(t) > SINISTRA + 14 && x(t) < larghezza - 26) as t (t)}
      <text x={x(t)} y={ALTEZZA - 4} text-anchor="middle">{testoTacca(periodo, t)}</text>
    {/each}
    {#each linee as l, i (i)}
      <polygon class="banda" points={l.banda} />
      <polyline class="linea" points={l.linea} />
      {#if l.solo}<circle class="punto" cx={px(l.solo)} cy={y(l.solo.value)} r="3" />{/if}
    {/each}
    {#if attivo}
      <line class="mirino" x1={px(attivo)} x2={px(attivo)} y1={SOPRA} y2={ALTEZZA - SOTTO} />
      <circle class="punto segnato" cx={px(attivo)} cy={y(attivo.value)} r="5" />
    {/if}
  </svg>
  {#if attivo}
    <div class="lettura" class:destra={px(attivo) > larghezza / 2} style="left:{px(attivo)}px">
      <strong>{testo(attivo.value)}</strong>
      <span>{momento(attivo.ts)}</span>
      {#if attivo.min != null && attivo.max != null && attivo.min !== attivo.max}
        <span>da {numero(attivo.min)} a {numero(attivo.max)}</span>
      {/if}
    </div>
  {/if}
</div>

<style>
  .andamento {
    position: relative;
  }
  svg {
    display: block;
    touch-action: pan-y;
    border-radius: 8px;
  }
  text {
    font-size: 11px;
    fill: var(--luma-alpha-text-60);
  }
  .riga {
    stroke: var(--luma-alpha-text-8);
  }
  .banda {
    fill: var(--luma-alpha-accent-18);
  }
  .linea {
    fill: none;
    stroke: var(--luma-accent);
    stroke-width: 2;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  .mirino {
    stroke: var(--luma-alpha-text-40);
  }
  .punto {
    fill: var(--luma-accent);
  }
  .segnato {
    stroke: var(--luma-surface);
    stroke-width: 2;
  }
  .lettura {
    position: absolute;
    top: 0;
    z-index: 1;
    display: flex;
    flex-direction: column;
    margin-left: 10px;
    padding: 6px 10px;
    border-radius: 10px;
    background: var(--luma-surface);
    box-shadow: 0 0 0 1px var(--luma-alpha-text-14);
    font-size: 12px;
    white-space: nowrap;
    pointer-events: none;
  }
  .lettura.destra {
    margin-left: -10px;
    transform: translateX(-100%);
  }
  .lettura strong {
    font-size: 14px;
  }
</style>
