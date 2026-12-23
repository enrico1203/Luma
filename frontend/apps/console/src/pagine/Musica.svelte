<script lang="ts">
  // Musica: brano corrente con i comandi, ricerca, dispositivi e coda.
  // Segue la schermata docs/design/schermate/musica.webp, adattata alla console.
  import { Icon, type NomeIcona } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

  let uscite = $state<S<'OutputOut'>[]>([]);
  let coda = $state<S<'TrackOut'>[]>([]);
  let trovati = $state<S<'FoundOut'>[]>([]);
  let letti = $state(false);
  let testo = $state('');
  const m = $derived(diretta.valore?.media);
  const collegato = $derived(diretta.valore?.connectors.spotify?.status === 'ok');
  const tipi = { track: 'Brano', album: 'Album', playlist: 'Playlist' };
  const ripeti = [
    { valore: 'off', nome: 'Non ripetere' },
    { valore: 'context', nome: 'Ripeti tutto' },
    { valore: 'track', nome: 'Ripeti il brano' },
  ] as const;
  const { stato, esegui } = operazione(async () => {});

  // la posizione nel brano avanza da sola mentre suona: si ricalcola ogni secondo
  let adesso = $state(Date.now());
  $effect(() => {
    const t = setInterval(() => (adesso = Date.now()), 1000);
    return () => clearInterval(t);
  });
  // riga sopra il titolo: servizio, playlist o album, dispositivo
  const fonte = $derived(
    m ? [m.source?.service ?? 'Spotify', m.source?.name, `su ${m.output_name}`].filter(Boolean).join(' · ') : 'Spotify',
  );
  const durata = $derived(m?.track?.duration_ms ?? 0);
  const posizione = $derived.by(() => {
    if (!m) return 0;
    const passato = m.playing ? adesso - Date.parse(m.position_at) : 0;
    return Math.min(durata, m.position_ms + Math.max(0, passato));
  });
  // mentre si trascina un cursore conta il valore scelto, non quello che arriva dall'hub
  let trascina = $state<number | null>(null);
  let volume = $state<number | null>(null);
  const punto = $derived(trascina ?? posizione);
  const tempo = (ms: number) => {
    const s = Math.floor(ms / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  };

  const manda = (body: S<'MediaCommand'>) => esegui(() => api.POST('/api/v1/media/command', { body }));
  // la ricerca sta più in basso della domanda
  const inVista = (el: HTMLElement) => el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });

  // Play chiede sempre dove ascoltare. `uri` vuoto = riprende l'ultimo ascolto.
  let daRiprodurre = $state<{ titolo: string; uri?: string } | null>(null);
  let partenza = $state(30);
  async function chiedi(titolo: string, uri?: string) {
    daRiprodurre = { titolo, uri };
    await esegui(async () => (uscite = (await api.GET('/api/v1/media/outputs')).data!));
  }
  async function riproduciSu(output_id: string) {
    const uri = daRiprodurre?.uri;
    daRiprodurre = null;
    await manda({ action: 'play', uri, output_id, volume: partenza });
  }
  const leggi = () =>
    esegui(async () => {
      uscite = (await api.GET('/api/v1/media/outputs')).data!;
      coda = (await api.GET('/api/v1/media/queue')).data!;
      letti = true;
    });
  const cerca = () =>
    esegui(async () => (trovati = (await api.GET('/api/v1/media/search', { params: { query: { q: testo } } })).data!));
</script>

{#snippet comando(icona: NomeIcona, nome: string, body: S<'MediaCommand'>, classe = '')}
  <button class="tondo {classe}" aria-label={nome} title={nome} onclick={() => manda(body)}>
    <Icon name={icona} size={classe === 'principale' ? 28 : 22} />
  </button>
{/snippet}

{#snippet copertina(url: string | null | undefined, grande = false)}
  <div class="copertina" class:grande>
    {#if url}<img src={url} alt="" />{:else}<Icon name="music" size={grande ? 56 : 20} />{/if}
  </div>
{/snippet}

<h1>Musica</h1>
<Avviso {stato} />
{#if !collegato}
  <section class="scheda vuoto">
    <span class="icona-tonda"><Icon name="music" size={26} /></span>
    <h2>Spotify non è collegato</h2>
    <p class="nota">Si collega dalla pagina Connettori, con l’account Spotify di casa.</p>
    <a class="pulsante primario vai" href="#/connettori">Apri Connettori</a>
  </section>
{:else}
  <fieldset class="moduli" disabled={stato.occupato}>
    {#if daRiprodurre}
      <section class="scheda" aria-label="Dove vuoi ascoltare?" use:inVista>
        <div class="testa-scheda">
          <h2 class="sezione">Dove vuoi ascoltare?</h2>
          <button class="leggero" onclick={() => (daRiprodurre = null)}>Annulla</button>
        </div>
        <p class="nota">{daRiprodurre.titolo}</p>
        <label class="volume">
          <Icon name="volume" size={22} />
          <span class="etichetta-volume">Volume di partenza</span>
          <input type="range" min="0" max="100" bind:value={partenza} style:--pieno="{partenza}%" />
          <span class="percento">{partenza}%</span>
        </label>
        <div class="scelte">
          {#each uscite as u (u.id)}
            <button onclick={() => riproduciSu(u.id)}><Icon name="speaker" size={18} />{u.name}</button>
          {:else}
            <p class="nota">{stato.occupato ? 'Cerco i dispositivi…' : 'Nessun dispositivo acceso con Spotify.'}</p>
          {/each}
        </div>
      </section>
    {/if}
    <section class="scheda lettore">
      {@render copertina(m?.track?.art_url, true)}
      <div class="brano">
        <p class="fonte">
          <Icon name="speaker" size={16} />
          {fonte}
        </p>
        <h2 class="titolo">{m?.track?.title ?? 'Niente in riproduzione'}</h2>
        {#if m?.track}
          <p class="artista">{m.track.artist}{m.track.album ? ` · ${m.track.album}` : ''}</p>
        {:else}
          <p class="nota">Cerca un brano qui sotto, o riprendi l’ultimo ascoltato.</p>
        {/if}

        {#if m?.track}
          <label class="avanzamento">
            <span class="nascosto">Posizione nel brano</span>
            <input
              type="range"
              min="0"
              max={durata}
              step="1000"
              value={punto}
              style:--pieno="{durata ? (punto / durata) * 100 : 0}%"
              oninput={(e) => (trascina = e.currentTarget.valueAsNumber)}
              onchange={async (e) => {
                await manda({ action: 'seek', position_ms: e.currentTarget.valueAsNumber });
                trascina = null;
              }}
            />
            <span class="tempi"><span>{tempo(punto)}</span><span>-{tempo(durata - punto)}</span></span>
          </label>
        {/if}

        <div class="comandi">
          {#if m}
            {@render comando('prev', 'Brano precedente', { action: 'previous' })}
          {/if}
          {#if m?.playing}{@render comando('pause', 'Pausa', { action: 'pause' }, 'principale')}
          {:else}<button class="tondo principale" aria-label="Riproduci" title="Riproduci" onclick={() => chiedi(m?.track?.title ?? 'Ultimo ascolto')}><Icon name="play" size={28} /></button>{/if}
          {#if m}
            {@render comando('next', 'Brano successivo', { action: 'next' })}
          {/if}
        </div>
      </div>

      {#if m}
        <div class="barra">
          <button
            class="pillola"
            aria-pressed={m.liked}
            onclick={() => manda({ action: 'like', liked: !m.liked })}
          >
            <Icon name="heart" size={20} />Nei preferiti
          </button>
          <button class="pillola" aria-pressed={m.shuffle} onclick={() => manda({ action: 'shuffle', shuffle: !m.shuffle })}>
            <Icon name="shuffle" size={20} />Ordine casuale
          </button>
          <label class="volume">
            <Icon name="volume" size={22} />
            <span class="nascosto">Volume</span>
            <input
              type="range"
              min="0"
              max="100"
              value={volume ?? m.volume}
              style:--pieno="{volume ?? m.volume}%"
              oninput={(e) => (volume = e.currentTarget.valueAsNumber)}
              onchange={async (e) => {
                await manda({ action: 'volume', volume: e.currentTarget.valueAsNumber });
                volume = null;
              }}
            />
            <span class="percento">{volume ?? m.volume}%</span>
          </label>
          <fieldset class="scelte ripeti">
            <legend class="nascosto">Ripeti</legend>
            {#each ripeti as r (r.valore)}
              <button aria-pressed={m.repeat === r.valore} onclick={() => manda({ action: 'repeat', repeat: r.valore })}>
                {r.nome}
              </button>
            {/each}
          </fieldset>
        </div>
      {/if}
    </section>

    <div class="affiancate">
      <section class="scheda">
        <h2 class="sezione">Cerca</h2>
        <p class="nota">Brani, album e playlist di Spotify.</p>
        <form
          class="ricerca"
          onsubmit={(e) => {
            e.preventDefault();
            void cerca();
          }}
        >
          <input aria-label="Cerca" placeholder="Titolo, artista o playlist" bind:value={testo} maxlength="100" required />
          <button type="submit" class="primario">Cerca</button>
        </form>
        {#each trovati as t (t.uri)}
          <div class="riga">
            {@render copertina(t.art_url)}
            <div class="testo">
              <strong>{t.title}</strong>
              <span>{tipi[t.kind]}{t.artist ? ` · ${t.artist}` : ''}</span>
            </div>
            <button class="tondo" aria-label="Riproduci {t.title}" title="Riproduci" onclick={() => chiedi(t.title, t.uri)}>
              <Icon name="play" size={20} />
            </button>
          </div>
        {/each}
      </section>

      <section class="scheda">
        <div class="testa-scheda">
          <h2 class="sezione">Dispositivi e coda</h2>
          <button class="leggero" onclick={leggi}><Icon name="radio" size={18} />Leggi da Spotify</button>
        </div>
        {#if !letti}
          <p class="nota">Premi Leggi da Spotify per vedere su quali dispositivi si può ascoltare e cosa viene dopo.</p>
        {:else}
          <h3><Icon name="speaker" size={18} />Dispositivi</h3>
          {#each uscite as u (u.id)}
            <div class="riga">
              <div class="testo"><strong>{u.name}</strong>{#if u.active}<span class="in-uso">In uso</span>{/if}</div>
              {#if !u.active}
                <button aria-label="Ascolta su {u.name}" onclick={() => manda({ action: 'transfer', output_id: u.id })}>Ascolta qui</button>
              {/if}
            </div>
          {:else}
            <p class="nota">Nessun dispositivo acceso con Spotify.</p>
          {/each}
          <h3><Icon name="queue" size={18} />Coda{coda.length ? ` · ${coda.length}` : ''}</h3>
          <ol class="righe">
            {#each coda as b, i (i)}
              <li class="riga">
                <span class="numero">{i + 1}</span>
                <div class="testo"><strong>{b.title}</strong><span>{b.artist}</span></div>
              </li>
            {:else}
              <li class="nota">La coda è vuota.</li>
            {/each}
          </ol>
        {/if}
      </section>
    </div>
  </fieldset>
{/if}

<style>
  .etichetta-volume {
    white-space: nowrap;
  }
  /* lettore: copertina a sinistra, brano e comandi a destra, barra sotto */
  .lettore {
    display: grid;
    grid-template-columns: minmax(160px, 280px) minmax(0, 1fr);
    gap: 28px;
    align-items: center;
  }
  .copertina {
    display: grid;
    place-items: center;
    flex: none;
    width: 44px;
    height: 44px;
    border-radius: 10px;
    overflow: hidden;
    background: var(--luma-alpha-accent-18);
    color: var(--luma-accent-light);
  }
  .copertina.grande {
    width: 100%;
    height: auto;
    aspect-ratio: 1;
    border-radius: 20px;
    background: linear-gradient(135deg, var(--luma-accent-yellow), var(--luma-accent), var(--luma-accent-red));
    color: var(--luma-su-accento);
  }
  .copertina img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .brano {
    min-width: 0;
  }
  .fonte {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 6px;
    color: var(--luma-accent-light);
    font-size: 13px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .titolo {
    font-size: 34px;
    font-weight: 800;
    line-height: 1.1;
    margin: 0 0 6px;
  }
  .artista {
    margin: 0;
    font-size: 18px;
    color: var(--luma-alpha-text-60);
  }

  .avanzamento {
    display: block;
    margin-top: 6px;
  }
  .avanzamento input {
    margin-bottom: 6px;
  }
  .tempi {
    display: flex;
    justify-content: space-between;
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }

  .comandi {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 16px;
    margin-top: 14px;
  }
  .tondo {
    width: 52px;
    height: 52px;
    padding: 0;
    border-radius: 999px;
    flex: none;
  }
  .tondo.principale {
    width: 72px;
    height: 72px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }

  .barra {
    grid-column: 1 / -1;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px 24px;
    padding-top: 18px;
    border-top: 1px solid var(--luma-alpha-text-8);
  }
  .volume {
    display: flex;
    align-items: center;
    gap: 10px;
    flex: 1 1 220px;
    color: var(--luma-alpha-text-70);
  }
  .percento {
    min-width: 4ch;
    font-size: 14px;
    font-weight: 600;
  }
  .ripeti {
    flex-basis: 100%;
    margin: 0;
  }

  .ricerca {
    display: flex;
    gap: 8px;
    margin-bottom: 8px;
  }
  .ricerca input {
    flex: 1;
  }
  h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 16px 0 6px;
    font-size: 15px;
  }
  h3 :global(.icona) {
    color: var(--luma-accent-light);
  }
  .vai {
    margin-top: 8px;
  }
  .testo > .in-uso {
    color: var(--luma-accent-light);
    font-weight: 600;
  }
  .numero {
    width: 24px;
    text-align: right;
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }

  @media (max-width: 760px) {
    .lettore {
      grid-template-columns: minmax(0, 1fr);
      gap: 18px;
    }
    .copertina.grande {
      width: min(220px, 70%);
      justify-self: center;
    }
    .titolo {
      font-size: 26px;
    }
    .comandi {
      gap: 8px;
    }
  }
</style>
