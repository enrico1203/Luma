<script lang="ts">
  // Guscio del kiosk: barra laterale, barra in alto, schermate sempre montate
  // e livelli sopra (WiFi, prima accensione, sveglia, riposo, avvisi).
  // Il cambio di schermata muove solo transform e opacity.
  import { onDestroy, untrack } from 'svelte';
  import { BarraLaterale, Chip, Pulsante, type VoceBarra } from '@luma/ui';
  import { Springs, presets, gesture, type DragState } from '@luma/motion';
  import { luma } from './lib/luma.svelte';
  import { nav, type IdSchermata } from './lib/navigazione.svelte';
  import { orologio } from './lib/orologio.svelte';
  import { temaDa } from './lib/tema';
  import { segnale } from './lib/sensori';
  import { plurale } from './lib/formato';
  import BarraAlta from './componenti/BarraAlta.svelte';
  import MiniPlayer from './componenti/MiniPlayer.svelte';
  import SceltaUscita from './componenti/SceltaUscita.svelte';
  import Avvisi from './componenti/Avvisi.svelte';
  import Home from './schermate/Home.svelte';
  import Musica from './schermate/Musica.svelte';
  import Luci from './schermate/Luci.svelte';
  import Clima from './schermate/Clima.svelte';
  import Telecamera from './schermate/Telecamera.svelte';
  import Routine from './schermate/Routine.svelte';
  import Impostazioni from './schermate/Impostazioni.svelte';
  import Dettaglio from './schermate/Dettaglio.svelte';
  import Calendario from './schermate/Calendario.svelte';
  import Wifi from './schermate/Wifi.svelte';
  import PrimaAccensione from './schermate/PrimaAccensione.svelte';
  import Sveglia from './schermate/Sveglia.svelte';
  import Riposo from './schermate/Riposo.svelte';
  import PannelloAgente from './componenti/PannelloAgente.svelte';
  import type { WeatherData } from '@luma/api-client';

  interface Props {
    temaForzato?: 'chiaro' | 'scuro' | null;
  }
  let { temaForzato = null }: Props = $props();

  const voci: VoceBarra[] = [
    { id: 'home', icona: 'home', label: 'Home' },
    { id: 'musica', icona: 'music', label: 'Musica' },
    { id: 'luci', icona: 'light', label: 'Luci' },
    { id: 'clima', icona: 'climate', label: 'Clima' },
    { id: 'telecamera', icona: 'camera', label: 'Telecamera' },
    { id: 'routine', icona: 'routine', label: 'Routine' },
    { id: 'impostazioni', icona: 'settings', label: 'Impostazioni', inFondo: true },
  ];
  const schermate: IdSchermata[] = ['home', 'musica', 'luci', 'clima', 'telecamera', 'routine', 'impostazioni', 'dettaglio', 'calendario'];

  orologio.avvia();

  // Modalità hub dalla console: lo schermo da 1024×600 si ingrandisce o si
  // rimpicciolisce per stare nella finestra.
  let scala = $state(1);
  $effect(() => {
    if (!luma.remoto) return;
    const adatta = () => (scala = Math.min(innerWidth / 1024, innerHeight / 600));
    adatta();
    addEventListener('resize', adatta);
    return () => removeEventListener('resize', adatta);
  });

  // --- tema: chiaro di giorno, scuro la sera ---
  const tema = $derived.by(() => {
    if (temaForzato) return temaForzato;
    const w = luma.stato?.connectors?.weather?.data as WeatherData | undefined;
    const buia = luma.stato?.devices?.hub?.state?.room_dark as boolean | undefined;
    return temaDa(luma.stato?.system?.display?.theme ?? 'auto', orologio.adesso, w?.sunrise, w?.sunset, buia);
  });
  $effect(() => {
    document.documentElement.dataset.tema = tema;
  });

  // --- livelli sopra le schermate ---
  const stato = $derived(luma.stato);
  const primaAccensione = $derived(!!stato && !stato.system.setup.completed);
  let noLinkDa = $state<number | null>(null);
  let adessoSecondi = $state(Date.now());
  $effect(() => {
    const rete = stato?.system.network;
    if (rete?.state === 'no_link') {
      if (noLinkDa === null) noLinkDa = rete.state_since ? Date.parse(rete.state_since) : Date.now();
      const t = setInterval(() => (adessoSecondi = Date.now()), 1000);
      return () => clearInterval(t);
    }
    noLinkDa = null;
  });
  // Un'interruzione breve non apre il WiFi: servono 30 secondi senza collegamento.
  const senzaRete = $derived(noLinkDa !== null && adessoSecondi - noLinkDa >= 30000);
  const mostraWifi = $derived(!primaAccensione && (senzaRete || nav.wifiManuale));
  $effect(() => {
    if (!luma.sbloccato || mostraWifi || nav.attiva === 'impostazioni' || nav.attiva === 'routine') return;
    const timer=setTimeout(()=>luma.blocca(),60000);
    return ()=>clearTimeout(timer);
  });
  $effect(() => {
    if (stato && !stato.system.display_pin_set && luma.sbloccato) luma.blocca(false);
  });
  const sveglia = $derived(stato?.alarms.ringing ?? null);

  let agente = $state(false);
  let riposo = $state(false);
  let ultimoTocco = Date.now();
  const tempoRiposo = $derived((stato?.system.display.idle_s ?? 120) * 1000);
  function tocco() {
    ultimoTocco = Date.now();
  }
  $effect(() => {
    const limite = tempoRiposo;
    if (primaAccensione || mostraWifi || sveglia || limite <= 0) return;
    const t = setInterval(() => {
      if (!riposo && Date.now() - ultimoTocco > limite) riposo = true;
    }, 1000);
    return () => clearInterval(t);
  });
  function sveglia_() {
    tocco();
    riposo = false;
  }
  // La webcam dell'hub ha visto qualcuno (impostazione "Esci dal riposo quando arriva qualcuno").
  $effect(() => {
    if (luma.risvegli) untrack(sveglia_);
  });

  // --- barra laterale ---
  const railAttiva = $derived(nav.attiva === 'dettaglio' || nav.attiva === 'calendario' ? null : nav.attiva);
  function seleziona(id: string) {
    if (id === 'impostazioni') nav.impostazioni = 'menu';
    nav.vai(id as IdSchermata);
  }

  // --- transizioni tra schermate ---
  const el: Partial<Record<IdSchermata, HTMLElement>> = {};
  let mostrata: IdSchermata = 'home';
  const AREA = { x: 0, y: 56, w: 940, h: 544 };

  function scrivi(id: IdSchermata, o: number, tx = 0, ty = 0, s = 1) {
    const e = el[id];
    if (!e) return;
    e.style.opacity = o.toFixed(3);
    e.style.transform = tx || ty || s !== 1 ? `translate3d(${tx.toFixed(2)}px,${ty.toFixed(2)}px,0) scale(${s.toFixed(4)})` : '';
    e.style.visibility = o <= 0.001 ? 'hidden' : 'visible';
  }

  let da: IdSchermata = 'home';
  let a: IdSchermata = 'home';
  let zoom: { tx: number; ty: number; k: number } | null = null;
  const transizione = new Springs({ p: 1, dy: 0 }, (v) => disegna(v.p, v.dy), presets.morbida);

  function disegna(p: number, dy: number) {
    if (zoom) {
      const k = zoom.k + (1 - zoom.k) * p;
      const s = k * (1 - Math.max(0, dy) / 2400);
      scrivi(a, Math.min(1, p * 2.2), zoom.tx * (1 - p), zoom.ty * (1 - p) + dy, s);
      if (da !== a) scrivi(da, Math.max(1 - p, Math.min(1, dy / 260)), 0, 0, 0.96 + 0.04 * Math.max(1 - p, Math.min(1, dy / 260)));
    } else {
      scrivi(a, p, 0, 10 * (1 - p));
      if (da !== a) scrivi(da, 1 - p);
    }
  }

  $effect(() => {
    const nuova = nav.attiva;
    if (nuova === mostrata) return;
    const origine = nav.origine;
    da = mostrata;
    a = nuova;
    mostrata = nuova;
    for (const id of schermate) if (id !== da && id !== a) scrivi(id, 0);
    if (origine) {
      zoom = {
        k: (origine.w / AREA.w + origine.h / AREA.h) / 2,
        tx: origine.x + origine.w / 2 - (AREA.x + AREA.w / 2),
        ty: origine.y + origine.h / 2 - (AREA.y + AREA.h / 2),
      };
      transizione.set({ p: 0, dy: 0 });
      transizione.to({ p: 1 }, { config: presets.morbida });
    } else {
      zoom = null;
      transizione.set({ p: 0, dy: 0 });
      transizione.to({ p: 1 }, { config: presets.rapida });
    }
  });

  // Chiusura trascinando in basso una schermata aperta da una scheda.
  function gestoChiusura(id: IdSchermata) {
    return {
      axis: 'y' as const,
      dragThreshold: 12,
      get enabled() {
        return nav.attiva === id && !!nav.origine && id !== 'home';
      },
      onDragStart: () => {
        transizione.stop();
        if (el[da]) el[da]!.style.visibility = 'visible';
      },
      onDrag: (s: DragState) => {
        transizione.set({ p: 1, dy: Math.max(0, s.dy) });
      },
      onDragEnd: (s: DragState) => {
        if (s.dy > 140 || s.vy > 700) {
          // torna alla scheda: la schermata rientra nel suo rettangolo
          const origine = nav.origine;
          nav.precedente = nav.attiva;
          nav.attiva = 'home';
          nav.origine = null;
          mostrata = 'home';
          const daId = a;
          a = daId;
          da = 'home';
          if (origine) {
            transizione.to({ p: 0, dy: 0 }, { velocity: { dy: s.vy, p: -s.vy / 600 } }).then(() => {
              if (mostrata === 'home') {
                scrivi(daId, 0);
                scrivi('home', 1);
              }
            });
          }
        } else transizione.to({ dy: 0 }, { velocity: { dy: s.vy } });
      },
    };
  }

  onDestroy(() => transizione.destroy());

  // --- contenuto della barra in alto ---
  let paginaConMusica = $state(false);
  const chip = $derived.by((): { icona: 'speaker' | 'light' | 'radio' | 'camera' | 'routine' | 'settings' | 'calendar'; testo: string } | null => {
    const s = stato;
    if (!s) return null;
    const dev = Object.values(s.devices);
    switch (nav.attiva) {
      case 'home': {
        if (nav.modifica) return { icona: 'settings', testo: 'Modifica della Home' };
        const n = dev.filter((d) => d.online).length;
        return { icona: 'speaker', testo: `${plurale(n, 'dispositivo', 'dispositivi')} in linea` };
      }
      case 'musica':
        return s.media ? { icona: 'speaker', testo: `In riproduzione su ${s.media.output_name}` } : { icona: 'speaker', testo: 'Musica' };
      case 'luci': {
        const led = dev.find((d) => d.kind === 'light');
        if (!led) return { icona: 'light', testo: 'Nessuna luce' };
        const nome = led.source.type === 'wled' ? 'ESP32' : led.name;
        return { icona: 'light', testo: `${nome} ${led.online ? 'in linea' : 'non raggiungibile'}` };
      }
      case 'clima': {
        const d = dev.find((x) => x.id === nav.riferimento?.id && x.capabilities.includes('temperature')) ?? dev.find((x) => x.capabilities.includes('temperature'));
        const n = d?.source.node_id ? s.nodes[d.source.node_id] : undefined;
        if (!n) return { icona: 'radio', testo: d ? d.name : 'Nessun sensore' };
        if (!n.online) return { icona: 'radio', testo: `${n.name} non risponde` };
        if (n.uplink === 'lora') return { icona: 'radio', testo: `${n.name}, segnale LoRa ${segnale(n.rssi).toLowerCase()}` };
        return { icona: 'radio', testo: `${n.name} in linea` };
      }
      case 'telecamera': {
        const d = dev.find((x) => x.capabilities.includes('camera'));
        const n = d?.source.node_id ? s.nodes[d.source.node_id] : undefined;
        if (!d) return { icona: 'camera', testo: 'Nessuna telecamera' };
        const nome = n?.name ?? d.name;
        return { icona: 'camera', testo: `${nome} ${(n?.online ?? d.online) ? 'in linea' : 'non risponde'}` };
      }
      case 'routine': {
        const n = Object.values(s.routines).filter((r) => r.enabled).length;
        return { icona: 'routine', testo: `${plurale(n, 'routine attiva', 'routine attive')}` };
      }
      case 'impostazioni':
        return nav.impostazioni === 'aggiungi-nodo' ? { icona: 'radio', testo: 'Nodo trovato' } : { icona: 'settings', testo: 'Impostazioni' };
      case 'dettaglio':
        return { icona: 'calendar', testo: 'Dettaglio' };
      case 'calendario': {
        const collegati = (s.calendar?.calendars ?? []).filter((c) => c.id !== 'local').map((c) => c.name);
        return { icona: 'calendar', testo: collegati.length ? `LUMA, ${collegati.join(', ')}` : 'Calendario di LUMA' };
      }
    }
  });
  const senzaInternet = $derived(stato?.system.network.state === 'no_internet');
</script>

<svelte:window onpointerdowncapture={tocco} onkeydowncapture={tocco} />

<div class="kiosk" style:transform={luma.remoto ? `scale(${scala})` : undefined}>
  <BarraLaterale {voci} attiva={railAttiva} onselect={seleziona} />
  <div class="area">
    <BarraAlta
      onrete={() => (nav.wifiManuale = true)}
      onagente={() => (agente = true)}
      onnotifiche={() => nav.vai('dettaglio', { riferimento: { tipo: 'notifications' } })}
    >
      {#snippet sinistra()}
        {#if chip}
          <Chip icona={chip.icona}>{chip.testo}</Chip>
        {/if}
        {#if senzaInternet}
          <Chip icona="wifi" tono="avviso" onclick={() => (nav.wifiManuale = true)}>Senza internet</Chip>
        {/if}
      {/snippet}
    </BarraAlta>

    {#each schermate as id (id)}
      <section
        class="schermata"
        class:sopra={id === nav.attiva}
        data-schermata={id}
        bind:this={el[id]}
        style={id === 'home' ? '' : 'opacity:0;visibility:hidden'}
        aria-hidden={id !== nav.attiva}
        inert={id !== nav.attiva}
        use:gesture={gestoChiusura(id)}
      >
        {#if id === 'home'}
          <Home attiva={nav.attiva === 'home' && !riposo} bind:paginaConMusica />
        {:else if id === 'musica'}
          <Musica attiva={nav.attiva === 'musica' && !riposo} />
        {:else if id === 'luci'}
          <Luci attiva={nav.attiva === 'luci' && !riposo} {tema} />
        {:else if id === 'clima'}
          <Clima attiva={nav.attiva === 'clima' && !riposo} />
        {:else if id === 'telecamera'}
          <Telecamera attiva={nav.attiva === 'telecamera' && !riposo} />
        {:else if id === 'routine'}
          <Routine attiva={nav.attiva === 'routine' && !riposo} />
        {:else if id === 'impostazioni'}
          <Impostazioni attiva={nav.attiva === 'impostazioni' && !riposo && !mostraWifi && !primaAccensione} />
        {:else if id === 'dettaglio'}
          <Dettaglio attiva={nav.attiva === 'dettaglio' && !riposo} />
        {:else if id === 'calendario'}
          <Calendario attiva={nav.attiva === 'calendario' && !riposo} />
        {/if}
      </section>
    {/each}

    <MiniPlayer visibileHome={nav.attiva === 'home' && !paginaConMusica && !nav.modifica} />
  </div>

  {#if !stato}
    <div class="avvio" role="status">
      <span class="marchio">LUMA</span>
      <span class="messaggio">{luma.connessione === 'reconnecting' ? 'Hub non raggiungibile, nuovo tentativo in corso' : 'Collegamento all’hub'}</span>
    </div>
  {/if}

  <PannelloAgente bind:aperto={agente} onvoce={sveglia_} />
  <Wifi aperto={mostraWifi} obbligatorio={senzaRete} onchiudi={() => (nav.wifiManuale = false)} />
  <PrimaAccensione aperta={primaAccensione} />
  <Sveglia {sveglia} />
  <Riposo aperto={riposo && !sveglia && !mostraWifi && !primaAccensione} onsveglia={sveglia_} />
  <SceltaUscita />
  <Avvisi />
</div>

<style>
  :global(body) {
    width: 100vw;
    height: 100vh;
    display: grid;
    place-items: center;
    overflow: hidden;
  }
  .kiosk {
    position: relative;
    width: 1024px;
    height: 600px;
    display: flex;
    overflow: hidden;
    background: var(--luma-bg);
    contain: strict;
  }
  .area {
    position: relative;
    flex: 1;
    height: 100%;
  }
  .schermata {
    position: absolute;
    left: 0;
    top: 56px;
    width: 940px;
    height: 544px;
    transform-origin: 50% 50%;
    will-change: transform, opacity;
  }
  .schermata.sopra {
    z-index: 2;
  }
  .avvio {
    position: absolute;
    inset: 0;
    z-index: 90;
    background: var(--luma-bg);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 16px;
  }
  .marchio {
    font-family: var(--luma-font-marchio);
    font-size: 40px;
    letter-spacing: 0.08em;
    color: var(--luma-accent);
  }
  .messaggio {
    font-size: 15px;
    color: var(--luma-alpha-text-70);
    animation: pulsa 1.4s ease-in-out infinite alternate;
  }
  @keyframes pulsa {
    from {
      opacity: 1;
    }
    to {
      opacity: 0.4;
    }
  }
</style>
