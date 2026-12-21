<script lang="ts">
  // Cursore per luminosità, volume e avanzamento.
  // Durante il trascinamento la posizione si scrive direttamente su transform,
  // fuori dalla reattività; il valore si comunica al rilascio (onchange).
  import { onDestroy, untrack } from 'svelte';
  import { gesture, Springs, presets, clamp, type DragState, type GesturePoint } from '@luma/motion';

  interface Props {
    value: number;
    min?: number;
    max?: number;
    step?: number;
    label: string;
    /** 'grande': alto 44 e trascinamento relativo; 'sottile' e 'volume': posizione assoluta */
    variante?: 'grande' | 'sottile' | 'volume';
    onchange?: (v: number) => void;
    /** chiamato durante il trascinamento, al massimo una volta per fotogramma */
    oninput?: (v: number) => void;
    /** elemento in cui scrivere il valore durante il trascinamento */
    etichetta?: HTMLElement | null;
    formato?: (v: number) => string;
    disabled?: boolean;
    /** false: i cambi di valore da fuori si applicano senza molla (avanzamento) */
    animato?: boolean;
  }
  let {
    value,
    min = 0,
    max = 100,
    step = 1,
    label,
    variante = 'grande',
    onchange,
    oninput,
    etichetta = null,
    formato = (v: number) => `${Math.round(v)}%`,
    disabled = false,
    animato = true,
  }: Props = $props();

  let root: HTMLDivElement;
  let fill: HTMLDivElement;
  let handle: HTMLDivElement;
  // larghezza di layout, per disegnare: non cambia con le trasformazioni degli
  // antenati (zoom d'ingresso della schermata, kiosk scalato in remoto)
  let width = 0;
  // larghezza sullo schermo, per convertire il movimento del dito
  let schermo = 0;
  let dragging = false;
  let startV = 0;
  let current = 0;

  const norm = (v: number) => (max === min ? 0 : clamp((v - min) / (max - min), 0, 1));
  const denorm = (p: number) => {
    const raw = min + p * (max - min);
    return clamp(Math.round(raw / step) * step, min, max);
  };

  function paint(p: number) {
    current = p;
    if (!fill || !handle) return;
    fill.style.transform = `scaleX(${p.toFixed(4)})`;
    const hw = variante === 'sottile' ? 16 : 14;
    const x = variante === 'grande' ? clamp(p * width - 14, 10, Math.max(10, width - 14)) : p * width - hw / 2;
    handle.style.transform = `translate3d(${x.toFixed(2)}px,0,0)`;
  }

  const spring = new Springs({ p: untrack(() => norm(value)) }, (v) => paint(v.p), presets.rapida);

  $effect(() => {
    const p = norm(value);
    if (dragging) return;
    if (!width || !animato) {
      spring.set({ p });
      return;
    }
    spring.to({ p });
  });

  function measure() {
    width = root?.offsetWidth ?? 0;
    paint(current);
  }

  $effect(() => {
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(root);
    return () => ro.disconnect();
  });

  let lastSent = -1;
  function emitInput(p: number) {
    const v = denorm(p);
    if (etichetta) etichetta.textContent = formato(v);
    if (oninput && v !== lastSent) {
      lastSent = v;
      oninput(v);
    }
  }

  function pointToP(x: number) {
    const r = root.getBoundingClientRect();
    return r.width ? clamp((x - r.left) / r.width, 0, 1) : current;
  }

  function onDown(pt: GesturePoint) {
    if (disabled) return;
    spring.stop();
    width = root.offsetWidth;
    schermo = root.getBoundingClientRect().width || width;
    startV = current;
    if (variante !== 'grande') {
      // tocco diretto: il pomello salta sotto il dito
      startV = pointToP(pt.x);
      paint(startV);
    }
  }

  const relativo = (dx: number) => clamp(startV + dx / (schermo || 1), 0, 1);

  function onDrag(s: DragState) {
    dragging = true;
    const p = variante === 'grande' ? relativo(s.dx) : pointToP(s.x);
    paint(p);
    emitInput(p);
  }

  function commit(p: number) {
    dragging = false;
    const v = denorm(p);
    spring.set({ p: norm(v) });
    if (etichetta) etichetta.textContent = formato(v);
    if (v !== value) onchange?.(v);
  }

  function onTap(pt: GesturePoint) {
    if (disabled) return;
    const p = pointToP(pt.x);
    spring.to({ p });
    commit(p);
  }

  function onKey(e: KeyboardEvent) {
    if (disabled) return;
    const big = (max - min) / 10;
    let v = value;
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') v += step;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') v -= step;
    else if (e.key === 'PageUp') v += big;
    else if (e.key === 'PageDown') v -= big;
    else if (e.key === 'Home') v = min;
    else if (e.key === 'End') v = max;
    else return;
    e.preventDefault();
    onchange?.(clamp(v, min, max));
  }

  onDestroy(() => spring.destroy());
</script>

<div
  bind:this={root}
  class={['cursore', variante, { disabled }]}
  role="slider"
  tabindex={disabled ? -1 : 0}
  aria-label={label}
  aria-valuemin={min}
  aria-valuemax={max}
  aria-valuenow={Math.round(value)}
  aria-valuetext={formato(value)}
  onkeydown={onKey}
  use:gesture={{
    axis: 'x',
    dragThreshold: 4,
    onDown,
    onDrag,
    onDragEnd: (s) => commit(variante === 'grande' ? relativo(s.dx) : pointToP(s.x)),
    onTap,
    onCancel: () => (dragging = false),
  }}
>
  <div class="binario">
    <div class="livello" bind:this={fill}></div>
  </div>
  <div class="presa" bind:this={handle}></div>
</div>

<style>
  .cursore {
    position: relative;
    width: 100%;
    touch-action: none;
    cursor: pointer;
  }
  .binario {
    position: absolute;
    left: 0;
    right: 0;
    overflow: hidden;
  }
  .livello {
    position: absolute;
    inset: 0;
    transform-origin: 0 50%;
    transform: scaleX(0);
    will-change: transform;
  }
  .presa {
    position: absolute;
    left: 0;
    will-change: transform;
  }

  .grande {
    height: 44px;
  }
  .grande .binario {
    top: 0;
    bottom: 0;
    border-radius: 16px;
    background: var(--luma-surface-3);
  }
  .grande .livello {
    background: var(--luma-accent);
  }
  .grande .presa {
    top: 12px;
    width: 4px;
    height: 20px;
    border-radius: 2px;
    background: var(--luma-knob);
  }

  .sottile {
    height: 16px;
  }
  .sottile::before,
  .volume::before {
    content: '';
    position: absolute;
    inset: -14px 0;
  }
  .sottile .binario {
    top: 5px;
    height: 6px;
    border-radius: 3px;
    background: var(--luma-alpha-text-14);
  }
  .sottile .livello {
    background: var(--luma-accent);
  }
  .sottile .presa {
    top: 0;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: var(--luma-text);
    box-shadow: 0 2px 6px var(--luma-alpha-text-40);
  }

  .volume {
    height: 14px;
  }
  .volume .binario {
    top: 5px;
    height: 4px;
    border-radius: 2px;
    background: var(--luma-alpha-text-14);
  }
  .volume .livello {
    background: var(--luma-alpha-text-85);
  }
  .volume .presa {
    top: 0;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--luma-text);
  }
  .disabled {
    opacity: 0.5;
    cursor: default;
  }
</style>
