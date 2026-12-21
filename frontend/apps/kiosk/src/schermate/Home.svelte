<script lang="ts">
  // Home: pagine orizzontali di schede in tre misure.
  // - scorrimento tra le pagine con il dito, molla che eredita la velocità;
  // - pressione lunga su una scheda: modifica e trascinamento per riordinare,
  //   con le altre schede che si spostano;
  // - in modifica, l'angolo in basso a destra cambia la misura;
  // - tocco: apre la schermata della scheda a pieno schermo.
  // Durante i gesti le posizioni si scrivono su transform, fuori dalla
  // reattività; lo stato (ordine e misure) si salva al rilascio.
  import { onDestroy, tick } from 'svelte';
  import { gesture, Springs, presets, projection, rubberband, clamp, type DragState } from '@luma/motion';
  import { Scheda, Icon, Foglio, Pulsante } from '@luma/ui';
  import type { CardKind, CardSize, LayoutCard } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav, type IdSchermata, type Rettangolo } from '../lib/navigazione.svelte';
  import { disponi, assoluta, indiceMigliore, misuraVicina, misure, sposta, PASSO_PAGINA, type Disposizione } from '../lib/disposizione';
  import SchedaLed from '../componenti/schede/SchedaLed.svelte';
  import SchedaSensore from '../componenti/schede/SchedaSensore.svelte';
  import SchedaTelecamera from '../componenti/schede/SchedaTelecamera.svelte';
  import SchedaCalendario from '../componenti/schede/SchedaCalendario.svelte';
  import SchedaMusica from '../componenti/schede/SchedaMusica.svelte';
  import SchedaInfo from '../componenti/schede/SchedaInfo.svelte';
  import SchedaMeteo from '../componenti/schede/SchedaMeteo.svelte';
  import SchedaPrevisioni from '../componenti/schede/SchedaPrevisioni.svelte';
  import SchedaOrologio from '../componenti/schede/SchedaOrologio.svelte';
  import SchedaMondo from '../componenti/schede/SchedaMondo.svelte';
  import SchedaSole from '../componenti/schede/SchedaSole.svelte';
  import SchedaLuna from '../componenti/schede/SchedaLuna.svelte';
  import SchedaMese from '../componenti/schede/SchedaMese.svelte';
  import SchedaAria from '../componenti/schede/SchedaAria.svelte';
  import SchedaVelocita from '../componenti/schede/SchedaVelocita.svelte';

  interface Props {
    attiva: boolean;
    /** la Home ha una scheda musica nella pagina visibile */
    paginaConMusica?: boolean;
  }
  let { attiva, paginaConMusica = $bindable(false) }: Props = $props();

  const MARGINE_X = 36;
  const MARGINE_Y = 56;

  let pista: HTMLDivElement;
  let pagina = $state(0);
  let ordine: LayoutCard[] = [];
  let disp: Disposizione = disponi([]);
  let numeroPagine = $state(1);
  let trascinata: string | null = null;
  let sollevata = $state<string | null>(null);

  // --- pista delle pagine ---
  const scorrimento = new Springs({ x: 0 }, (v) => {
    if (pista) pista.style.transform = `translate3d(${v.x.toFixed(2)}px,0,0)`;
  }, presets.standard);

  function vaiPagina(p: number, velocita = 0) {
    pagina = clamp(p, 0, numeroPagine - 1);
    scorrimento.to({ x: -pagina * PASSO_PAGINA }, { velocity: { x: velocita } });
  }

  let inizioPista = 0;
  const gestoPagine = {
    axis: 'x' as const,
    dragThreshold: 10,
    onDown: () => {
      inizioPista = scorrimento.get('x');
      scorrimento.stop();
    },
    onDrag: (s: DragState) => {
      const min = -(numeroPagine - 1) * PASSO_PAGINA;
      let x = inizioPista + s.dx;
      if (x > 0) x = rubberband(x, PASSO_PAGINA);
      else if (x < min) x = min + rubberband(x - min, PASSO_PAGINA);
      scorrimento.set({ x });
    },
    onDragEnd: (s: DragState) => {
      const x = scorrimento.get('x');
      const arrivo = projection(x, s.vx, 0.994);
      const partenza = Math.round(-inizioPista / PASSO_PAGINA);
      const scelta = clamp(Math.round(-arrivo / PASSO_PAGINA), partenza - 1, partenza + 1);
      vaiPagina(scelta, s.vx);
    },
    onTap: () => {
      if (nav.modifica) nav.modifica = false;
    },
    onCancel: () => {
      // un'altra scheda ha preso il dito: la pista torna a posto
      if (!scorrimento.moving) vaiPagina(pagina);
    },
  };

  // --- molle delle singole schede ---
  type Chiavi = 'x' | 'y' | 's' | 'sx' | 'sy';
  const celle = new Map<string, HTMLDivElement>();
  const molle = new Map<string, Springs<Chiavi>>();

  function disegna(id: string, v: Record<Chiavi, number>) {
    const el = celle.get(id);
    const p = disp.posizioni.get(id);
    if (!el || !p) return;
    const tx = v.x + (p.w * (1 - v.s)) / 2;
    const ty = v.y + (p.h * (1 - v.s)) / 2;
    el.style.transform = `translate3d(${tx.toFixed(2)}px,${ty.toFixed(2)}px,0) scale(${(v.s * v.sx).toFixed(4)},${(v.s * v.sy).toFixed(4)})`;
  }

  function molla(id: string): Springs<Chiavi> {
    let m = molle.get(id);
    if (!m) {
      m = new Springs<Chiavi>({ x: 0, y: 0, s: 1, sx: 1, sy: 1 }, (v) => disegna(id, v), presets.standard);
      molle.set(id, m);
    }
    return m;
  }

  function cella(el: HTMLDivElement, id: string) {
    celle.set(id, el);
    const p = disp.posizioni.get(id);
    if (p) {
      const a = assoluta(p);
      molla(id).set({ x: a.x, y: a.y });
    }
    return {
      destroy() {
        celle.delete(id);
        molle.get(id)?.destroy();
        molle.delete(id);
      },
    };
  }

  /** Porta ogni scheda al suo posto. `salvo` resta sotto il dito. */
  function sistema(salvo: string | null, subito = false) {
    disp = disponi(ordine);
    numeroPagine = disp.pagine;
    for (const s of ordine) {
      if (s.id === salvo) continue;
      const p = disp.posizioni.get(s.id);
      if (!p) continue;
      const a = assoluta(p);
      if (subito) molla(s.id).set({ x: a.x, y: a.y });
      else molla(s.id).to({ x: a.x, y: a.y });
    }
  }

  // Ordine e misure arrivano dallo stato; durante un trascinamento si ignorano.
  let primaVolta = true;
  $effect(() => {
    const schede = luma.schede;
    if (trascinata) return;
    ordine = schede.map((s) => ({ ...s }));
    sistema(null, primaVolta);
    if (schede.length) primaVolta = false;
    if (pagina > numeroPagine - 1) vaiPagina(numeroPagine - 1);
  });

  $effect(() => {
    const p = pagina;
    paginaConMusica = luma.schede.some((s) => disp.posizioni.get(s.id)?.pagina === p && s.kind === 'media');
  });

  // --- contenuto delle schede ---
  function dispositivoDi(s: LayoutCard) {
    return s.ref ? luma.stato?.devices?.[s.ref] : undefined;
  }

  function destinazione(s: LayoutCard): { id: IdSchermata; tipo?: string } {
    const d = dispositivoDi(s);
    const k = d?.kind;
    if (s.kind === 'media') return { id: 'musica' };
    if (k === 'light') return { id: 'luci' };
    if (s.kind === 'camera' || k === 'camera') return { id: 'telecamera' };
    if (s.kind === 'sensor' || k === 'sensor') return { id: 'clima' };
    if (s.kind === 'routines') return { id: 'routine' };
    if (s.kind === 'forecast' || s.kind === 'sun' || s.kind === 'air') return { id: 'dettaglio', tipo: 'weather' };
    if (s.kind === 'month' || s.kind === 'calendar') return { id: 'calendario' };
    return { id: 'dettaglio', tipo: s.kind };
  }

  // Schede che si guardano e basta: il tocco non apre niente.
  const soloDaGuardare = new Set<CardKind>(['clock_analog', 'clock_digital', 'clock_words', 'world_clock', 'moon', 'speedtest']);

  function rettangolo(id: string): Rettangolo | null {
    const p = disp.posizioni.get(id);
    if (!p) return null;
    const a = assoluta(p);
    return { x: MARGINE_X + a.x - pagina * PASSO_PAGINA, y: MARGINE_Y + a.y, w: p.w, h: p.h };
  }

  function apri(s: LayoutCard) {
    if (nav.modifica || soloDaGuardare.has(s.kind)) return;
    const d = destinazione(s);
    nav.vai(d.id, { origine: rettangolo(s.id), riferimento: { tipo: d.tipo ?? s.kind, id: s.ref ?? null } });
  }

  // --- trascinamento per riordinare ---
  let partenza = { x: 0, y: 0, pagina: 0 };
  let indiceAttuale = -1;
  let bordoTimer: ReturnType<typeof setTimeout> | null = null;
  let modificato = false;

  function inizia(id: string) {
    trascinata = id;
    sollevata = id;
    const m = molla(id);
    partenza = { x: m.get('x'), y: m.get('y'), pagina };
    indiceAttuale = ordine.findIndex((s) => s.id === id);
    m.to({ s: 1.04 }, { config: presets.rapida });
  }

  function muovi(id: string, s: DragState) {
    const p = disp.posizioni.get(id);
    if (!p) return;
    const x = partenza.x + s.dx + (pagina - partenza.pagina) * PASSO_PAGINA;
    const y = partenza.y + s.dy;
    const m = molla(id);
    m.set({ x, y });
    const i = indiceMigliore(ordine, id, x + p.w / 2, y + p.h / 2);
    if (i >= 0 && i !== indiceAttuale) {
      ordine = sposta(ordine, indiceAttuale, i);
      indiceAttuale = i;
      modificato = true;
      sistema(id);
    }
    // vicino ai bordi si passa alla pagina accanto
    const bordo = s.x < 120 ? -1 : s.x > 1000 ? 1 : 0;
    if (bordo && !bordoTimer) {
      bordoTimer = setTimeout(() => {
        bordoTimer = null;
        if (trascinata && pagina + bordo >= 0 && pagina + bordo <= numeroPagine) {
          numeroPagine = Math.max(numeroPagine, pagina + bordo + 1);
          vaiPagina(pagina + bordo);
        }
      }, 650);
    } else if (!bordo && bordoTimer) {
      clearTimeout(bordoTimer);
      bordoTimer = null;
    }
  }

  function rilascia(id: string, s: DragState) {
    if (bordoTimer) clearTimeout(bordoTimer);
    bordoTimer = null;
    trascinata = null;
    sollevata = null;
    sistema(null);
    const p = disp.posizioni.get(id);
    if (p) {
      const a = assoluta(p);
      molla(id).to({ x: a.x, y: a.y, s: 1 }, { velocity: { x: s.vx, y: s.vy } });
    }
    if (numeroPagine - 1 < pagina) vaiPagina(numeroPagine - 1);
    if (modificato) {
      modificato = false;
      luma.salvaSchede(ordine.map((c) => ({ ...c })));
    }
  }

  function gestoScheda(s: LayoutCard, modifica: boolean) {
    return {
      longPress: modifica ? (false as const) : 480,
      dragAfterLongPress: true,
      dragWithoutLongPress: modifica,
      dragThreshold: 6,
      onTap: () => apri(s),
      onLongPress: () => {
        nav.modifica = true;
        navigator.vibrate?.(10);
        inizia(s.id);
      },
      onDragStart: () => {
        if (trascinata !== s.id) inizia(s.id);
      },
      onDrag: (d: DragState) => muovi(s.id, d),
      onDragEnd: (d: DragState) => rilascia(s.id, d),
      onUp: () => {
        // pressione lunga senza movimento: la scheda torna giù
        if (trascinata === s.id) rilascia(s.id, { vx: 0, vy: 0 } as DragState);
      },
      onCancel: () => {
        if (trascinata === s.id) rilascia(s.id, { vx: 0, vy: 0 } as DragState);
      },
    };
  }

  // --- cambio di misura trascinando l'angolo ---
  let candidata = $state<{ id: string; misura: CardSize } | null>(null);

  function gestoAngolo(s: LayoutCard) {
    return {
      axis: 'both' as const,
      dragThreshold: 2,
      onDrag: (d: DragState) => {
        const m = misure[s.size];
        const nuova = misuraVicina(m.w + d.dx, m.h + d.dy);
        if (candidata?.misura !== nuova || candidata?.id !== s.id) candidata = { id: s.id, misura: nuova };
      },
      onDragEnd: async () => {
        const c = candidata;
        candidata = null;
        if (!c || c.misura === s.size) return;
        const vecchia = misure[s.size];
        const nuova = misure[c.misura];
        ordine = ordine.map((x) => (x.id === s.id ? { ...x, size: c.misura } : x));
        luma.salvaSchede(ordine.map((x) => ({ ...x })));
        await tick();
        // FLIP: la scheda parte dalla vecchia misura e si allarga con una molla
        molla(s.id).set({ sx: vecchia.w / nuova.w, sy: vecchia.h / nuova.h });
        molla(s.id).to({ sx: 1, sy: 1 });
      },
    };
  }

  // --- aggiunta e rimozione ---
  let aggiungi = $state(false);

  function rimuovi(id: string) {
    const nuove = luma.schede.filter((s) => s.id !== id);
    luma.salvaSchede(nuove);
  }

  const proposte = $derived.by(() => {
    const presenti = new Set(luma.schede.map((s) => `${s.kind}:${s.ref ?? ''}`));
    const out: Array<{ kind: CardKind; ref?: string; nome: string; misura: CardSize }> = [];
    for (const d of Object.values(luma.stato?.devices ?? {})) {
      const kind: CardKind = d.kind === 'sensor' ? 'sensor' : d.kind === 'camera' ? 'camera' : 'device';
      if (!presenti.has(`${kind}:${d.id}`)) out.push({ kind, ref: d.id, nome: d.name, misura: d.kind === 'light' ? 'large' : 'medium' });
    }
    const servizi: Array<[CardKind, string, CardSize]> = [
      ['calendar', 'Impegni di oggi', 'large'],
      ['media', 'Musica', 'medium'],
      ['weather', 'Meteo animato', 'medium'],
      ['forecast', 'Previsioni', 'large'],
      ['clock_analog', 'Orologio analogico', 'medium'],
      ['clock_digital', 'Orologio digitale', 'large'],
      ['clock_words', 'Orologio a parole', 'medium'],
      ['world_clock', 'Orologi del mondo', 'medium'],
      ['sun', 'Alba e tramonto', 'medium'],
      ['moon', 'Fase lunare', 'medium'],
      ['month', 'Calendario del mese', 'large'],
      ['air', 'Aria fuori', 'medium'],
      ['speedtest', 'Velocità di internet', 'medium'],
      ['news', 'Notizie', 'medium'],
      ['waste', 'Raccolta differenziata', 'small'],
      ['parcels', 'Pacchi', 'small'],
      ['alarm', 'Sveglia', 'small'],
      ['routines', 'Routine', 'small'],
      ['nodes', 'Nodi', 'medium'],
    ];
    for (const [kind, nome, misura] of servizi) if (!presenti.has(`${kind}:`)) out.push({ kind, nome, misura });
    return out;
  });

  function aggiungiScheda(p: { kind: CardKind; ref?: string; misura: CardSize }) {
    const id = `c-${p.kind}-${p.ref ?? 'x'}-${Date.now().toString(36)}`;
    luma.salvaSchede([...luma.schede, { id, kind: p.kind, ref: p.ref ?? null, size: p.misura }]);
    aggiungi = false;
  }

  // Uscendo dalla Home si esce anche dalla modifica.
  $effect(() => {
    if (!attiva && nav.modifica) nav.modifica = false;
  });

  onDestroy(() => {
    scorrimento.destroy();
    for (const m of molle.values()) m.destroy();
  });
</script>

<div class="home" class:modifica={nav.modifica}>
  <div class="finestra">
    <div class="pista" bind:this={pista} use:gesture={gestoPagine} data-testid="pista">
      {#each luma.schede as s (s.id)}
        {@const d = dispositivoDi(s)}
        {@const m = misure[s.size] ?? misure.medium}
        <div
          class="cella"
          class:sollevata={sollevata === s.id}
          style:width="{m.w}px"
          style:height="{m.h}px"
          data-id={s.id}
          data-testid="scheda"
          use:cella={s.id}
          use:gesture={gestoScheda(s, nav.modifica)}
        >
          <div class="oscilla">
            <Scheda
              variante={d?.kind === 'light' || d?.kind === 'camera' || s.kind === 'camera' ? 'foto' : 'superficie'}
              style="width:100%;height:100%"
              role="button"
              tabindex={0}
              aria-label={d?.name ?? s.kind}
              onkeydown={(e: KeyboardEvent) => e.key === 'Enter' && apri(s)}
            >
              {#if d?.kind === 'light'}
                <SchedaLed dispositivo={d} misura={s.size} />
              {:else if d && (d.kind === 'camera' || s.kind === 'camera')}
                <SchedaTelecamera dispositivo={d} misura={s.size} attiva={attiva} />
              {:else if d && (d.kind === 'sensor' || s.kind === 'sensor')}
                <SchedaSensore dispositivo={d} misura={s.size} />
              {:else if s.kind === 'media'}
                <SchedaMusica misura={s.size} />
              {:else if s.kind === 'calendar'}
                <SchedaCalendario misura={s.size} />
              {:else if s.kind === 'weather'}
                <SchedaMeteo misura={s.size} {attiva} />
              {:else if s.kind === 'forecast'}
                <SchedaPrevisioni misura={s.size} />
              {:else if s.kind === 'clock_analog'}
                <SchedaOrologio tipo="analogico" misura={s.size} />
              {:else if s.kind === 'clock_digital'}
                <SchedaOrologio tipo="digitale" misura={s.size} />
              {:else if s.kind === 'clock_words'}
                <SchedaOrologio tipo="parole" misura={s.size} />
              {:else if s.kind === 'world_clock'}
                <SchedaMondo misura={s.size} />
              {:else if s.kind === 'sun'}
                <SchedaSole misura={s.size} />
              {:else if s.kind === 'moon'}
                <SchedaLuna misura={s.size} />
              {:else if s.kind === 'month'}
                <SchedaMese misura={s.size} />
              {:else if s.kind === 'air'}
                <SchedaAria misura={s.size} />
              {:else if s.kind === 'speedtest'}
                <SchedaVelocita misura={s.size} />
              {:else if s.ref && !d}
                <div class="mancante">
                  <span>Dispositivo non trovato</span>
                </div>
              {:else}
                <SchedaInfo tipo={s.kind} misura={s.size} />
              {/if}
            </Scheda>
          </div>
          {#if nav.modifica}
            <button type="button" class="togli" aria-label="Togli la scheda" onclick={() => rimuovi(s.id)} onpointerdown={(e) => e.stopPropagation()}>
              <span aria-hidden="true"></span>
            </button>
            <div class="angolo" aria-label="Cambia misura" role="button" tabindex="-1" use:gesture={gestoAngolo(s)}>
              <span aria-hidden="true"></span>
            </div>
            {#each ['small', 'medium', 'large'] as const as k (k)}
              <div
                class="contorno"
                style="width:{misure[k].w}px;height:{misure[k].h}px;opacity:{candidata?.id === s.id && candidata.misura === k ? 1 : 0}"
                aria-hidden="true"
              ></div>
            {/each}
          {/if}
        </div>
      {/each}
    </div>
  </div>

  {#if !luma.schede.length && !nav.modifica}
    <div class="prima-scheda">
      <h1 class="luma-titolo">Home</h1>
      <p class="luma-sottotitolo">Scegli cosa mostrare sul display.</p>
      <Pulsante icona="plus" variante="primario" onclick={() => (aggiungi = true)}>Aggiungi scheda</Pulsante>
    </div>
  {/if}

  {#if numeroPagine > 1}
    <div class="pallini" aria-label="Pagina {pagina + 1} di {numeroPagine}">
      {#each Array.from({ length: numeroPagine }, (_, i) => i) as i (i)}
        <button type="button" class="pallino" class:ora={i === pagina} aria-label="Pagina {i + 1}" onclick={() => vaiPagina(i)}></button>
      {/each}
    </div>
  {/if}

  {#if nav.modifica}
    <div class="barra-modifica">
      <Pulsante icona="plus" onclick={() => (aggiungi = true)}>Aggiungi scheda</Pulsante>
      <Pulsante variante="primario" icona="check" onclick={() => (nav.modifica = false)}>Fine</Pulsante>
    </div>
  {/if}
</div>

<Foglio aperto={aggiungi} titolo="Aggiungi una scheda" onchiudi={() => (aggiungi = false)} altezza={400}>
  {#if !proposte.length}
    <p class="vuoto">Tutte le schede disponibili sono già nella Home.</p>
  {:else}
    <div class="proposte">
      {#each proposte as p (p.kind + (p.ref ?? ''))}
        <button type="button" class="proposta" onclick={() => aggiungiScheda(p)}>
          <Icon name="plus" size={20} />
          <span>{p.nome}</span>
        </button>
      {/each}
    </div>
  {/if}
</Foglio>

<style>
  .home {
    position: absolute;
    inset: 0;
  }
  .prima-scheda {
    position: absolute;
    inset: 20px 36px 48px;
    background: var(--luma-surface);
    border-radius: var(--luma-raggio-scheda);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: var(--luma-gap);
  }
  .finestra {
    position: absolute;
    left: 0;
    right: 0;
    top: 0;
    bottom: 0;
    overflow: hidden;
  }
  .pista {
    position: absolute;
    left: 36px;
    top: 0;
    width: 868px;
    height: 520px;
    will-change: transform;
    touch-action: none;
  }
  /* area tattile della pista larga quanto la finestra */
  .pista::before {
    content: '';
    position: absolute;
    left: -36px;
    top: 0;
    width: 100000px;
    height: 100%;
  }
  .cella {
    position: absolute;
    left: 0;
    top: 0;
    transform-origin: 0 0;
    will-change: transform;
    touch-action: none;
  }
  .cella.sollevata {
    z-index: 10;
  }
  .sollevata :global(.scheda) {
    box-shadow: 0 16px 40px var(--luma-alpha-text-14);
  }
  .oscilla {
    width: 100%;
    height: 100%;
  }
  .modifica .cella:not(.sollevata) .oscilla {
    animation: oscilla 0.3s ease-in-out infinite alternate;
  }
  .modifica .cella:nth-child(2n) .oscilla {
    animation-delay: -0.15s;
  }
  @keyframes oscilla {
    from {
      transform: rotate(-0.5deg);
    }
    to {
      transform: rotate(0.5deg);
    }
  }
  .togli {
    position: absolute;
    left: -10px;
    top: -10px;
    width: 44px;
    height: 44px;
    display: grid;
    place-items: center;
    z-index: 2;
  }
  .togli span {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    background: var(--luma-surface-3);
    box-shadow: 0 2px 6px var(--luma-alpha-text-14);
    position: relative;
  }
  .togli span::after {
    content: '';
    position: absolute;
    left: 7px;
    top: 12px;
    width: 12px;
    height: 2px;
    border-radius: 1px;
    background: var(--luma-text);
  }
  .angolo {
    position: absolute;
    right: -6px;
    bottom: -6px;
    width: 48px;
    height: 48px;
    z-index: 2;
    touch-action: none;
  }
  .angolo span {
    position: absolute;
    right: 10px;
    bottom: 10px;
    width: 22px;
    height: 22px;
    border-right: 4px solid var(--luma-accent);
    border-bottom: 4px solid var(--luma-accent);
    border-bottom-right-radius: 14px;
  }
  .contorno {
    position: absolute;
    left: 0;
    top: 0;
    border-radius: 24px;
    border: 2px dashed var(--luma-accent);
    pointer-events: none;
    transition: opacity 120ms ease-out;
  }
  .mancante {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  .pallini {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 2px;
    display: flex;
    justify-content: center;
    gap: 2px;
  }
  .pallino {
    width: 22px;
    height: 22px;
    display: grid;
    place-items: center;
  }
  .pallino::after {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--luma-alpha-text-14);
    transition: transform 200ms ease-out;
  }
  .pallino.ora::after {
    background: var(--luma-accent);
    transform: scale(1.2);
  }
  .barra-modifica {
    position: absolute;
    right: 36px;
    bottom: 0;
    display: flex;
    gap: 12px;
    z-index: 30;
  }
  .proposte {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 12px;
    max-height: 300px;
    overflow-y: auto;
    overscroll-behavior: contain;
  }
  .proposta {
    display: flex;
    align-items: center;
    gap: 10px;
    height: 56px;
    padding: 0 16px;
    border-radius: 16px;
    background: var(--luma-bg);
    font-size: 15px;
    font-weight: 600;
    text-align: left;
  }
  .proposta :global(svg) {
    color: var(--luma-accent);
  }
  .vuoto {
    color: var(--luma-alpha-text-70);
  }
</style>
