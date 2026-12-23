<script lang="ts">
  // Barra della musica (componente mini-player, sempre in tema scuro).
  // Compare nella Home quando la pagina non ha la scheda musica, e per pochi
  // secondi nelle altre schermate quando cambia brano. Entra con transform.
  import { onDestroy } from 'svelte';
  import { Icon } from '@luma/ui';
  import { Springs, presets, gesture, type DragState } from '@luma/motion';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import Copertina from './Copertina.svelte';

  interface Props {
    visibileHome: boolean;
  }
  let { visibileHome }: Props = $props();

  const m = $derived(luma.stato?.media);
  let temporaneo = $state(false);
  let chiusoPer = $state<string | null>(null);
  let timer: ReturnType<typeof setTimeout> | null = null;

  let ultimoBrano: string | undefined;
  $effect(() => {
    const titolo = m?.track?.title;
    if (titolo && ultimoBrano !== undefined && titolo !== ultimoBrano && nav.attiva !== 'musica') {
      temporaneo = true;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => (temporaneo = false), 5000);
    }
    ultimoBrano = titolo;
  });

  const visibile = $derived(
    !!m?.track && chiusoPer !== m.track.title && nav.attiva !== 'musica' && (visibileHome || temporaneo),
  );

  let barra: HTMLDivElement;
  let riempimento = $state<HTMLDivElement>();
  const molla = new Springs({ y: 120 }, (v) => {
    if (!barra) return;
    barra.style.transform = `translate3d(0,${v.y.toFixed(2)}px,0)`;
    barra.style.opacity = String(Math.max(0, 1 - v.y / 120).toFixed(3));
  }, presets.standard);
  $effect(() => {
    molla.to({ y: visibile ? 0 : 120 });
  });

  // avanzamento: scaleX scritto direttamente, due volte al secondo e solo se visibile
  $effect(() => {
    if (!visibile || !m?.track) return;
    const aggiorna = () => {
      const mm = luma.stato?.media;
      if (!mm?.track || !riempimento) return;
      const pos = mm.playing ? mm.position_ms + (Date.now() - Date.parse(mm.position_at)) : mm.position_ms;
      riempimento.style.transform = `scaleX(${Math.min(1, pos / mm.track.duration_ms).toFixed(4)})`;
    };
    aggiorna();
    const t = setInterval(aggiorna, 500);
    return () => clearInterval(t);
  });

  function comando(e: MouseEvent, azione: 'previous' | 'next' | 'play' | 'pause') {
    e.stopPropagation();
    if (azione === 'play') luma.riproduci();
    else if (azione === 'pause') luma.musica({ action: azione }, { playing: false });
    else luma.musica({ action: azione });
  }

  const gesto = {
    axis: 'y' as const,
    onDrag: (s: DragState) => molla.set({ y: Math.max(0, s.dy) }),
    onDragEnd: (s: DragState) => {
      if (s.dy > 40 || s.vy > 400) {
        chiusoPer = m?.track?.title ?? null;
        temporaneo = false;
      } else molla.to({ y: 0 }, { velocity: { y: s.vy } });
    },
    onTap: () => nav.vai('musica'),
  };

  onDestroy(() => {
    molla.destroy();
    if (timer) clearTimeout(timer);
  });
</script>

<div class="posto" class:nascosto={!visibile}>
  <div class="mini" data-tema="scuro" bind:this={barra} use:gesture={gesto} role="button" tabindex={visibile ? 0 : -1} aria-label="Apri la musica">
    {#if m?.track}
      <Copertina url={m.track.art_url} size={56} raggio={14} />
      <div class="meta">
        <strong>{m.track.title}</strong>
        <span class="sotto">
          <span class="artista">{m.track.artist}</span>
          <span class="punto">·</span>
          <span class="uscita"><Icon name="speaker" size={13} />{m.output_name}</span>
        </span>
      </div>
      <div class="controlli">
        <button type="button" class="piccolo" aria-label="Brano precedente" onclick={(e) => comando(e, 'previous')} onpointerdown={(e) => e.stopPropagation()}>
          <Icon name="prev" size={22} />
        </button>
        <button type="button" class="play" aria-label={m.playing ? 'Pausa' : 'Riproduci'} onclick={(e) => comando(e, m!.playing ? 'pause' : 'play')} onpointerdown={(e) => e.stopPropagation()}>
          <Icon name={m.playing ? 'pause' : 'play'} size={24} />
        </button>
        <button type="button" class="piccolo" aria-label="Brano successivo" onclick={(e) => comando(e, 'next')} onpointerdown={(e) => e.stopPropagation()}>
          <Icon name="next" size={22} />
        </button>
      </div>
      <div class="avanzamento"><div class="pieno" bind:this={riempimento}></div></div>
    {/if}
  </div>
</div>

<style>
  .posto {
    position: absolute;
    left: 40px;
    right: 40px;
    bottom: 12px;
    height: 80px;
    z-index: 25;
  }
  .posto.nascosto {
    pointer-events: none;
  }
  .mini {
    position: relative;
    height: 80px;
    border-radius: 22px;
    background: var(--luma-alpha-surface-92);
    box-shadow:
      inset 0 0 0 1px var(--luma-alpha-text-8),
      0 12px 32px var(--luma-alpha-text-40);
    color: var(--luma-text);
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 12px 16px 12px 12px;
    overflow: hidden;
    will-change: transform, opacity;
    transform: translate3d(0, 120px, 0);
    opacity: 0;
  }
  .meta {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  strong {
    font-size: 17px;
    font-weight: 700;
    line-height: 21px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .sotto {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    line-height: 16px;
  }
  .artista {
    color: var(--luma-alpha-text-60);
    font-weight: 500;
  }
  .punto {
    color: var(--luma-alpha-text-40);
  }
  .uscita {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--luma-accent);
    font-weight: 600;
  }
  .controlli {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .piccolo {
    width: 48px;
    height: 48px;
    border-radius: 24px;
    display: grid;
    place-items: center;
  }
  .play {
    width: 56px;
    height: 56px;
    border-radius: 28px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    display: grid;
    place-items: center;
  }
  button:active {
    transform: scale(0.94);
  }
  .avanzamento {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    height: 3px;
    background: var(--luma-alpha-text-10);
  }
  .pieno {
    position: absolute;
    inset: 0;
    background: var(--luma-accent);
    transform-origin: 0 50%;
    transform: scaleX(0);
  }
</style>
