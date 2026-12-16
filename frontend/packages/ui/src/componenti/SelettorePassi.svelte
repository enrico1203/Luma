<script lang="ts">
  // Selettore a passi: meno, valore, più. Tenendo premuto ripete.
  import Icon from './Icon.svelte';

  interface Props {
    valore: number;
    min?: number;
    max?: number;
    passo?: number;
    label: string;
    formato?: (v: number) => string;
    onchange: (v: number) => void;
  }
  let { valore, min = 0, max = 100, passo = 1, label, formato = (v: number) => String(v), onchange }: Props = $props();

  let timer: ReturnType<typeof setTimeout> | null = null;
  let corrente = 0;

  function cambia(dir: 1 | -1) {
    const v = Math.min(max, Math.max(min, Math.round((corrente + dir * passo) / passo) * passo));
    if (v === corrente) return;
    corrente = v;
    onchange(v);
  }

  function premi(dir: 1 | -1, e: PointerEvent) {
    e.stopPropagation();
    corrente = valore;
    cambia(dir);
    let ritardo = 420;
    const ripeti = () => {
      cambia(dir);
      ritardo = Math.max(60, ritardo * 0.8);
      timer = setTimeout(ripeti, ritardo);
    };
    timer = setTimeout(ripeti, ritardo);
  }

  function rilascia() {
    if (timer) clearTimeout(timer);
    timer = null;
  }

  function tasto(dir: 1 | -1, e: KeyboardEvent) {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    corrente = valore;
    cambia(dir);
  }
</script>

<div class="passi" role="group" aria-label={label}>
  <button
    type="button"
    class="tasto"
    aria-label="Diminuisci {label}"
    disabled={valore <= min}
    onpointerdown={(e) => premi(-1, e)}
    onpointerup={rilascia}
    onpointerleave={rilascia}
    onpointercancel={rilascia}
    onkeydown={(e) => tasto(-1, e)}
  >
    <span class="meno" aria-hidden="true"></span>
  </button>
  <output class="valore" aria-live="polite">{formato(valore)}</output>
  <button
    type="button"
    class="tasto"
    aria-label="Aumenta {label}"
    disabled={valore >= max}
    onpointerdown={(e) => premi(1, e)}
    onpointerup={rilascia}
    onpointerleave={rilascia}
    onpointercancel={rilascia}
    onkeydown={(e) => tasto(1, e)}
  >
    <Icon name="plus" size={20} />
  </button>
</div>

<style>
  .passi {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px;
    border-radius: 24px;
    background: var(--luma-alpha-text-8);
    flex: none;
  }
  .tasto {
    width: 44px;
    height: 44px;
    border-radius: 22px;
    display: grid;
    place-items: center;
    background: var(--luma-surface);
    color: var(--luma-text);
  }
  .tasto:active:not(:disabled) {
    transform: scale(0.92);
  }
  .tasto:disabled {
    opacity: 0.4;
  }
  .meno {
    width: 14px;
    height: 2px;
    border-radius: 1px;
    background: currentColor;
  }
  .valore {
    min-width: 84px;
    text-align: center;
    font-size: 16px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }
</style>
