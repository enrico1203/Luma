<script lang="ts">
  // Musica: brano in riproduzione, comandi, volume, coda e dispositivi.
  // Il frontend non chiama mai Spotify: passa sempre dall'API di LUMA.
  import { Icon, Cursore, Foglio, Pulsante } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { minSec } from '../lib/formato';
  import Copertina from '../componenti/Copertina.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  const m = $derived(luma.stato?.media);
  const brano = $derived(m?.track);

  // posizione corrente, ricalcolata due volte al secondo solo se la schermata è visibile
  let adesso = $state(Date.now());
  $effect(() => {
    if (!attiva || !m?.playing) return;
    const t = setInterval(() => (adesso = Date.now()), 500);
    return () => clearInterval(t);
  });
  const posizione = $derived.by(() => {
    if (!m || !brano) return 0;
    const p = m.playing ? m.position_ms + (adesso - Date.parse(m.position_at)) : m.position_ms;
    return Math.max(0, Math.min(brano.duration_ms, p));
  });

  let tempoTrascorso: HTMLSpanElement | null = $state(null);
  let volumeTesto: HTMLSpanElement | null = $state(null);

  const sorgente = $derived.by(() => {
    const s = m?.source;
    if (!s) return '';
    const tipo = { playlist: 'Playlist', album: 'Album', radio: 'Radio', other: '' }[s.kind] ?? '';
    return [s.service, tipo ? `${tipo} “${s.name}”` : s.name].filter(Boolean).join(' · ');
  });

  function playPausa() {
    if (!m) return;
    const play = !m.playing;
    luma.musica({ action: play ? 'play' : 'pause' }, { playing: play, position_ms: posizione, position_at: new Date().toISOString() });
  }

  let coda = $state(false);
  let dispositivi = $state(false);
  let elencoCoda = $state<S<'TrackOut'>[]>([]);
  let elencoUscite = $state<S<'OutputOut'>[]>([]);
  let caricamento = $state(false);

  async function leggi(carica: () => Promise<void>) {
    caricamento = true;
    try {
      await carica();
    } catch (e) {
      luma.avviso((e as Error).message, 'errore');
    } finally {
      caricamento = false;
    }
  }

  function apriCoda() {
    coda = true;
    void leggi(async () => void (elencoCoda = await luma.client.media.queue()));
  }

  function apriDispositivi() {
    dispositivi = true;
    void leggi(async () => void (elencoUscite = await luma.client.media.outputs()));
  }

  function trasferisci(o: S<'OutputOut'>) {
    luma.musica({ action: 'transfer', output_id: o.id }, { output_name: o.name });
    dispositivi = false;
  }

  const ripeti = $derived(m?.repeat ?? 'off');
  function cambiaRipeti() {
    const prossimo = ripeti === 'off' ? 'context' : ripeti === 'context' ? 'track' : 'off';
    luma.musica({ action: 'repeat', repeat: prossimo }, { repeat: prossimo });
  }
</script>

<div class="musica">
  <div class="aloni" aria-hidden="true">
    <span class="alone a1"></span>
    <span class="alone a2"></span>
    <span class="alone a3"></span>
  </div>

  {#if !m || !brano}
    <div class="vuoto">
      <h1 class="luma-titolo">Musica</h1>
      <p class="luma-sottotitolo">{luma.stato?.connectors?.spotify?.status === 'ok' ? 'Niente in riproduzione' : 'Spotify non è collegato. Si collega dalla console.'}</p>
      {#if luma.stato?.connectors?.spotify?.status === 'ok'}
        <div><Pulsante onclick={() => luma.musica({ action: 'play' })}>Riprendi</Pulsante></div>
      {/if}
    </div>
  {:else}
    <div class="player">
      <div class="cop">
        <Copertina url={brano.art_url} size={328} raggio={28} decorata />
      </div>
      <div class="info">
        {#if sorgente}
          <div class="sorgente"><span class="pallino" aria-hidden="true"></span>{sorgente}</div>
        {/if}
        <h1 class="titolo">{brano.title}</h1>
        <p class="artista">{brano.artist}{brano.album ? ` — ${brano.album}` : ''}</p>

        <div class="avanzamento">
          <Cursore
            variante="sottile"
            label="Avanzamento"
            value={posizione}
            max={brano.duration_ms}
            step={1000}
            animato={false}
            etichetta={tempoTrascorso}
            formato={minSec}
            onchange={(v) => luma.musica({ action: 'seek', position_ms: v }, { position_ms: v, position_at: new Date().toISOString() })}
          />
          <div class="tempi">
            <span bind:this={tempoTrascorso}>{minSec(posizione)}</span>
            <span>-{minSec(brano.duration_ms - posizione)}</span>
          </div>
        </div>

        <div class="controlli">
          <button
            type="button"
            class="tondo piccolo"
            class:acceso={m.shuffle}
            aria-label="Ordine casuale"
            aria-pressed={m.shuffle}
            onclick={() => luma.musica({ action: 'shuffle', shuffle: !m.shuffle }, { shuffle: !m.shuffle })}
          >
            <Icon name="shuffle" size={22} />
            {#if m.shuffle}<span class="segno" aria-hidden="true"></span>{/if}
          </button>
          <button type="button" class="tondo medio" aria-label="Brano precedente" onclick={() => luma.musica({ action: 'previous' })}>
            <Icon name="prev" size={28} />
          </button>
          <button type="button" class="tondo grande" aria-label={m.playing ? 'Pausa' : 'Riproduci'} onclick={playPausa}>
            <Icon name={m.playing ? 'pause' : 'play'} size={36} />
          </button>
          <button type="button" class="tondo medio" aria-label="Brano successivo" onclick={() => luma.musica({ action: 'next' })}>
            <Icon name="next" size={28} />
          </button>
          <button
            type="button"
            class="tondo piccolo"
            class:acceso={ripeti !== 'off'}
            aria-label={ripeti === 'track' ? 'Ripeti il brano' : 'Ripeti'}
            aria-pressed={ripeti !== 'off'}
            onclick={cambiaRipeti}
          >
            <Icon name="repeat" size={22} />
            {#if ripeti === 'track'}<span class="uno" aria-hidden="true">1</span>{/if}
            {#if ripeti !== 'off'}<span class="segno" aria-hidden="true"></span>{/if}
          </button>
        </div>
      </div>
    </div>

    <div class="sotto">
      <button
        type="button"
        class="pillola"
        class:preferito={m.liked}
        aria-pressed={m.liked}
        onclick={() => luma.musica({ action: 'like', liked: !m.liked }, { liked: !m.liked })}
      >
        <span class="cuore" class:pieno={m.liked}><Icon name="heart" size={18} /></span>
        {m.liked ? 'Nei preferiti' : 'Aggiungi ai preferiti'}
      </button>
      <div class="volume">
        <Icon name="volume" size={20} />
        <div class="cursore-volume">
          <Cursore
            variante="volume"
            label="Volume"
            value={m.volume}
            etichetta={volumeTesto}
            onchange={(v) => luma.musica({ action: 'volume', volume: v }, { volume: v })}
          />
        </div>
        <span class="percento" bind:this={volumeTesto}>{Math.round(m.volume)}%</span>
      </div>
      <div class="azioni">
        <button type="button" class="pillola" onclick={apriCoda}>
          <Icon name="queue" size={18} />Coda · {m.queue_length}
        </button>
        <button type="button" class="pillola" onclick={apriDispositivi}>
          <Icon name="speaker" size={18} />Dispositivi
        </button>
      </div>
    </div>
  {/if}
</div>

<Foglio aperto={coda} titolo="Coda" onchiudi={() => (coda = false)} altezza={440}>
  {#if caricamento}
    <p class="nota">Caricamento…</p>
  {:else if !elencoCoda.length}
    <p class="nota">La coda è vuota.</p>
  {:else}
    <ol class="elenco">
      {#each elencoCoda as b, i (i)}
        <li>
          <Copertina url={b.art_url} size={44} raggio={10} />
          <span class="eb"><strong>{b.title}</strong><span>{b.artist}</span></span>
        </li>
      {/each}
    </ol>
  {/if}
</Foglio>

<Foglio aperto={dispositivi} titolo="Riproduci su" onchiudi={() => (dispositivi = false)} altezza={340}>
  {#if caricamento}
    <p class="nota">Caricamento…</p>
  {:else}
    <div class="uscite">
      {#if !elencoUscite.length}<p class="nota">Nessun dispositivo acceso. Apri Spotify sul telefono o su una cassa.</p>{/if}
      {#each elencoUscite as o (o.id)}
        <button type="button" class="uscita" class:attiva={o.active} onclick={() => trasferisci(o)}>
          <Icon name="speaker" size={22} />
          <span>{o.name}</span>
          {#if o.active}<span class="spunta"><Icon name="check" size={20} /></span>{/if}
        </button>
      {/each}
    </div>
  {/if}
</Foglio>

<style>
  .musica {
    position: absolute;
    inset: 0;
    padding: 0 36px;
  }
  .aloni {
    position: absolute;
    left: -84px;
    top: -56px;
    width: 1024px;
    height: 600px;
    overflow: hidden;
    pointer-events: none;
  }
  .alone {
    position: absolute;
    border-radius: 50%;
  }
  .a1 {
    left: -90px;
    top: -90px;
    width: 740px;
    height: 740px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-40), transparent);
  }
  .a2 {
    left: 150px;
    top: 170px;
    width: 640px;
    height: 640px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-red-25), transparent);
  }
  .a3 {
    left: 570px;
    top: -270px;
    width: 620px;
    height: 620px;
    background: radial-gradient(closest-side, var(--luma-alpha-accent-yellow-10), transparent);
  }
  .vuoto {
    position: relative;
    padding-top: 20px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .player {
    position: relative;
    height: 482px;
    display: flex;
    align-items: center;
    gap: 40px;
  }
  .cop :global(.copertina) {
    box-shadow: 0 24px 56px var(--luma-alpha-accent-40);
  }
  .info {
    width: 500px;
    display: flex;
    flex-direction: column;
  }
  .sorgente {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    font-weight: 700;
    line-height: 15px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--luma-accent-light);
  }
  .pallino {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .titolo {
    margin-top: 14px;
    font-size: 40px;
    font-weight: 800;
    line-height: 46px;
    letter-spacing: -0.015em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .artista {
    margin-top: 6px;
    font-size: 18px;
    font-weight: 500;
    line-height: 23px;
    color: var(--luma-alpha-text-60);
  }
  .avanzamento {
    margin-top: 32px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .tempi {
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    font-weight: 600;
    line-height: 15px;
    color: var(--luma-alpha-text-55);
    font-variant-numeric: tabular-nums;
  }
  .controlli {
    margin-top: 26px;
    height: 92px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .tondo {
    position: relative;
    display: grid;
    place-items: center;
    border-radius: 50%;
    transition: transform 120ms ease-out;
  }
  .tondo:active {
    transform: scale(0.94);
  }
  .piccolo {
    width: 52px;
    height: 52px;
    color: var(--luma-text);
  }
  .piccolo.acceso {
    color: var(--luma-accent);
  }
  .segno {
    position: absolute;
    left: 24px;
    top: 44px;
    width: 4px;
    height: 4px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .uno {
    position: absolute;
    right: 6px;
    top: 4px;
    font-size: 10px;
    font-weight: 800;
  }
  .medio {
    width: 64px;
    height: 64px;
    background: var(--luma-alpha-text-8);
  }
  .grande {
    width: 92px;
    height: 92px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    box-shadow: 0 10px 28px var(--luma-alpha-accent-40);
  }
  .sotto {
    position: relative;
    height: 38px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .pillola {
    height: 38px;
    padding: 10px 16px 10px 14px;
    border-radius: 999px;
    background: var(--luma-alpha-text-8);
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-alpha-text-90);
  }
  .pillola :global(svg) {
    color: var(--luma-text);
  }
  .pillola.preferito {
    background: var(--luma-alpha-accent-16);
  }
  .cuore :global(svg) {
    color: var(--luma-accent);
  }
  .cuore.pieno :global(path) {
    fill: currentColor;
    fill-opacity: 0;
  }
  .volume {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 251px;
  }
  .cursore-volume {
    width: 180px;
  }
  .percento {
    font-size: 12px;
    font-weight: 600;
    color: var(--luma-alpha-text-55);
    font-variant-numeric: tabular-nums;
  }
  .azioni {
    display: flex;
    gap: 10px;
  }
  .nota {
    color: var(--luma-alpha-text-70);
  }
  .elenco {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .elenco li {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .eb {
    display: flex;
    flex-direction: column;
  }
  .eb strong {
    font-size: 15px;
  }
  .eb span {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
  }
  .uscite {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .uscita {
    height: 56px;
    border-radius: 16px;
    background: var(--luma-bg);
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 0 16px;
    font-size: 16px;
    font-weight: 600;
  }
  .uscita.attiva {
    background: var(--luma-alpha-accent-18);
  }
  .spunta {
    margin-left: auto;
    color: var(--luma-accent);
  }
</style>
