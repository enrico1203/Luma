<script lang="ts">
  // Telecamera: diretta, clip registrate, conservazione e zone senza movimento.
  import type { S } from '@luma/api-client';
  import { Diretta, Icon, Interruttore, Rilevamenti } from '@luma/ui';
  import { api, stato as hub } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Mosaico from '../componenti/Mosaico.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import ZoneEscluse from '../componenti/ZoneEscluse.svelte';

  let { admin }: { admin: boolean } = $props();

  const telecamere = $derived(Object.values(hub.valore?.devices ?? {}).filter((d) => d.capabilities.includes('camera')));
  let scelta = $state(''); // vuota = tutte, se ce n'è più di una
  const tutte = $derived(telecamere.length > 1 && !telecamere.some((d) => d.id === scelta));
  const camera = $derived(telecamere.find((d) => d.id === scelta) ?? telecamere[0]);
  const id = $derived(camera?.id);
  const registra = $derived(camera?.state.record_motion === true);
  // Una telecamera senza movimento fa solo la diretta: niente clip.
  const movimenti = $derived(!!camera?.capabilities.includes('motion'));
  const webcamHub = $derived(camera?.source.type === 'hub');

  // Debug della webcam dell'hub: la richiesta vale 30 secondi e si rinnova finché resta aperto.
  let debug = $state(false);
  $effect(() => {
    if (!debug || !webcamHub || !id || tutte) return;
    const device_id = id;
    const rinnova = () =>
      api
        .POST('/api/v1/camera/{device_id}/debug', { params: { path: { device_id } }, body: { seconds: 30 } })
        .catch(() => (debug = false));
    void rinnova();
    const t = setInterval(rinnova, 20000);
    return () => clearInterval(t);
  });

  let clip = $state<S<'ClipOut'>[]>([]);
  let altre = $state<string | null>(null);
  let aperta = $state<S<'ClipOut'> | null>(null);
  let giorni = $state(14);
  let secondi = $state(15);
  const { stato, esegui } = operazione(async () => {
    giorni = (await api.GET('/api/v1/settings')).data!.clips_keep_days;
  });

  async function leggiClip(device_id: string, cursor?: string) {
    const params = { path: { device_id }, query: { limit: 20, cursor } };
    const pagina = (await api.GET('/api/v1/camera/{device_id}/clips', { params })).data!;
    clip = cursor ? [...clip, ...pagina.items] : pagina.items;
    altre = pagina.next_cursor ?? null;
  }
  $effect(() => {
    void camera?.state.last_clip_at; // una clip nuova aggiorna l'elenco
    if (id && movimenti) leggiClip(id).catch(() => (clip = []));
    else clip = [];
  });
  // cambiando telecamera si torna alla diretta
  $effect(() => {
    void id;
    aperta = null;
  });

  const negozia = async (device_id: string, sdp: string) =>
    (await api.POST('/api/v1/camera/{device_id}/webrtc', { params: { path: { device_id } }, body: { sdp } })).data!;

  // <img> e <video> usano il cookie ma non lo rinnovano: se è scaduto ci pensa questa richiesta.
  const rinnovaAccesso = () => api.GET('/api/v1/auth/me').catch(() => undefined);
  const fotogramma = (device_id: string, t: number) => `/api/v1/camera/${encodeURIComponent(device_id)}/frame?t=${t}`;

  async function apri(c: S<'ClipOut'>) {
    await rinnovaAccesso();
    aperta = c;
  }

  // "17:12" per oggi, "ieri, 18:20", poi "19 dic, 09:05"
  function quando(iso: string) {
    const d = new Date(iso);
    const ora = d.toLocaleTimeString('it', { hour: '2-digit', minute: '2-digit' });
    const giorno = (x: Date) => x.toDateString();
    const ieri = new Date(Date.now() - 86400000);
    if (giorno(d) === giorno(new Date())) return ora;
    if (giorno(d) === giorno(ieri)) return `ieri, ${ora}`;
    return `${d.toLocaleDateString('it', { day: 'numeric', month: 'short' })}, ${ora}`;
  }
  const oggi = $derived(clip.filter((c) => new Date(c.started_at).toDateString() === new Date().toDateString()).length);
  const mega = (byte: number) => (byte / 1e6).toLocaleString('it', { maximumFractionDigits: 1 });
</script>

{#snippet opzione(label: string, checked: boolean, valore: (v: boolean) => Record<string, boolean>)}
  <div class="interruttore">
    <span>{label}</span>
    <Interruttore
      {label}
      {checked}
      disabled={stato.occupato}
      onchange={(v) =>
        esegui(() =>
          api.POST('/api/v1/devices/{device_id}/commands', {
            params: { path: { device_id: camera!.id } },
            body: { capability: 'camera', value: valore(v) },
          }),
        )}
    />
  </div>
{/snippet}

<h1>Telecamera</h1>
<Avviso {stato} />

{#if !camera}
  <section class="scheda vuoto">
    <span class="icona-tonda"><Icon name="camera" size={26} /></span>
    <h2>Nessuna telecamera</h2>
    <p class="nota">
      Quella di un nodo si accende dalla pagina Nodi; la webcam dell'hub con LUMA_HUB_CAMERA nel file .env.
    </p>
  </section>
{:else}
  {@const path = { device_id: camera.id }}
  <fieldset class="moduli" disabled={stato.occupato}>
    {#if telecamere.length > 1}
      <div class="scelte" role="group" aria-label="Telecamera">
        <button aria-pressed={tutte} onclick={() => (scelta = '')}>Tutte</button>
        {#each telecamere as t (t.id)}
          <button aria-pressed={!tutte && t.id === camera.id} onclick={() => (scelta = t.id)}>
            <Icon name="camera" size={18} />{t.name}
          </button>
        {/each}
      </div>
    {/if}

    {#if tutte}
      <Mosaico {telecamere} {negozia} {fotogramma} onerrore={rinnovaAccesso} onapri={(id) => (scelta = id)} />
    {:else}
    <div class="palco" class:con-clip={movimenti}>
      <section class="scheda">
        <div class="testa-scheda">
          <div class="intestazione">
            <h2 class="titolo">{camera.name}</h2>
            <span class="etichetta" class:accesa={camera.online}>
              <Icon name={camera.state.motion ? 'motion' : 'camera'} size={16} />
              {camera.online ? (camera.state.motion ? 'Movimento adesso' : 'In linea') : 'Non in linea'}
            </span>
          </div>
          {#if movimenti}
            <div class="opzioni">
              {@render opzione('Registra i movimenti', registra, (v) => ({ record_motion: v }))}
              {#if 'record_audio' in camera.state}
                {@render opzione('Audio nelle clip', camera.state.record_audio === true, (v) => ({ record_audio: v }))}
              {/if}
            </div>
          {/if}
        </div>
        {#if camera.state.audio_error}<p class="errore" role="alert">{camera.state.audio_error}</p>{/if}
        {#if camera.state.vision_error}<p class="errore" role="alert">{camera.state.vision_error}</p>{/if}

        {#if aperta}
          {@const c = aperta}
          <div class="video">
            <!-- svelte-ignore a11y_media_has_caption -->
            <video src={c.video_url} controls autoplay aria-label="Clip del {quando(c.started_at)}"></video>
            <span class="segno">Clip · {quando(c.started_at)}</span>
          </div>
        {:else if camera.online}
          {#key camera.id}
            <div class="video">
              <Diretta
                descrizione="{camera.name} in diretta"
                negozia={(sdp) => negozia(camera.id, sdp)}
                fotogramma={(t) => fotogramma(camera.id, t)}
                onerrore={rinnovaAccesso}
                mjpeg={webcamHub ? `/api/v1/camera/${encodeURIComponent(camera.id)}/stream.mjpeg` : undefined}
              />
              {#if debug && webcamHub}<Rilevamenti elementi={hub.rilevamenti[camera.id] ?? []} />{/if}
              <span class="segno"><span class="punto acceso"></span>In diretta</span>
            </div>
          {/key}
        {:else}
          <div class="video spenta"><p class="nota">La telecamera non è in linea.</p></div>
        {/if}

        <div class="azioni comandi">
          {#if aperta}
            <button onclick={() => (aperta = null)}><Icon name="prev" size={18} />Torna alla diretta</button>
          {/if}
          <a class="pulsante" href={fotogramma(camera.id, 0)} download="{camera.name}.jpg">Scarica un fotogramma</a>
          {#if webcamHub && camera.online}
            <button class="pillola" aria-pressed={debug} onclick={() => (debug = !debug)}>Mostra debug</button>
          {/if}
          {#if movimenti}
            <div class="registra">
              <label class="secondi">
                <input type="number" min="5" max="60" aria-label="Durata della registrazione in secondi" bind:value={secondi} />
                secondi
              </label>
              <button
                class="primario"
                onclick={() =>
                  esegui(
                    () => api.POST('/api/v1/camera/{device_id}/record', { params: { path }, body: { seconds: secondi } }),
                    'Registrazione avviata.',
                  )}
              >
                <span class="punto"></span>Registra
              </button>
            </div>
          {/if}
        </div>
      </section>

      {#if movimenti}
        <section class="scheda clip">
          <div class="testa-scheda">
            <h2>Movimenti</h2>
            {#if clip.length}<span class="nota">{oggi} oggi</span>{/if}
          </div>
          <ul>
            {#each clip as c (c.id)}
              <li>
                <button
                  class="miniatura"
                  aria-pressed={aperta?.id === c.id}
                  aria-label="Guarda la clip del {new Date(c.started_at).toLocaleString('it')}"
                  onclick={() => apri(c)}
                >
                  <img src={c.thumbnail_url} alt="" />
                  <span class="testo">
                    <strong>{quando(c.started_at)}</strong>
                    <span>{Math.round(c.duration_s)} s · {mega(c.size_bytes)} MB</span>
                  </span>
                </button>
                {#if admin}
                  <button
                    class="leggero pericolo"
                    aria-label="Cancella la clip del {quando(c.started_at)}"
                    onclick={() =>
                      confirm('Cancellare questa clip?') &&
                      esegui(async () => {
                        await api.DELETE('/api/v1/camera/clips/{clip_id}', { params: { path: { clip_id: c.id } } });
                        clip = clip.filter((x) => x.id !== c.id);
                        if (aperta?.id === c.id) aperta = null;
                      })}
                  >
                    Cancella
                  </button>
                {/if}
              </li>
            {:else}<li class="nota">Nessuna clip registrata.</li>{/each}
          </ul>
          {#if altre}<button class="altre" onclick={() => esegui(() => leggiClip(camera.id, altre!))}>Mostra altre</button>{/if}

          {#if admin}
            <h2 class="sezione">Conservazione</h2>
            <p class="nota">Le clip più vecchie vengono cancellate da sole.</p>
            <div class="azioni conserva">
              <label>
                Conserva per <input type="number" min="1" max="365" aria-label="Giorni di conservazione" bind:value={giorni} /> giorni
              </label>
              <button onclick={() => esegui(() => api.PATCH('/api/v1/settings', { body: { clips_keep_days: giorni } }), 'Salvato.')}>
                Salva
              </button>
            </div>
          {/if}
        </section>
      {/if}
    </div>

    {#if admin && camera.online && movimenti && !webcamHub}
      {#key camera.id}<ZoneEscluse nodo={camera.id} />{/key}
    {/if}
    {/if}
  </fieldset>
{/if}

<style>
  .opzioni {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 24px;
  }
  /* diretta a sinistra, movimenti a destra; su schermi stretti uno sotto l'altro */
  .palco {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--luma-gap);
    align-items: start;
  }
  .palco.con-clip {
    grid-template-columns: minmax(0, 1fr) minmax(300px, 360px);
  }
  @media (max-width: 1100px) {
    .palco.con-clip {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .palco > .scheda {
    margin: 0;
  }

  .interruttore {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-left: auto;
    font-weight: 600;
  }

  .video {
    position: relative;
    aspect-ratio: 16 / 9;
    border-radius: 18px;
    overflow: hidden;
    background: var(--luma-surface-3);
  }
  .video > video {
    width: 100%;
    height: 100%;
    display: block;
    background: var(--luma-surface-3);
  }
  .video.spenta {
    display: grid;
    place-items: center;
  }
  /* "In diretta" o la clip in riproduzione, in alto a sinistra sopra il video */
  .segno {
    position: absolute;
    top: 14px;
    left: 14px;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
    background: var(--luma-alpha-surface-92);
    color: var(--luma-text);
    pointer-events: none;
  }
  .segno > .punto {
    margin-right: 0;
  }
  .primario .punto {
    background: var(--luma-su-accento);
  }

  .comandi {
    margin: 14px 0 0;
  }
  .intestazione {
    flex: 1 1 220px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 12px;
    min-width: 0;
  }
  .intestazione > h2 {
    margin: 0;
  }
  .registra {
    display: flex;
    gap: 8px;
    align-items: center;
    margin-left: auto;
  }
  .secondi {
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 500;
  }
  input[type='number'] {
    width: 4.5em;
  }

  .clip ul {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .clip li {
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .miniatura {
    flex: 1;
    min-width: 0;
    justify-content: start;
    gap: 14px;
    padding: 6px;
    border-radius: 16px;
    background: none;
    text-align: left;
  }
  .miniatura[aria-pressed='true'] {
    background: var(--luma-alpha-accent-18);
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .miniatura img {
    flex: none;
    width: 96px;
    aspect-ratio: 3 / 2;
    object-fit: cover;
    border-radius: 12px;
    background: var(--luma-surface-3);
  }
  .testo {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .testo strong {
    font-size: 17px;
  }
  .testo span {
    white-space: nowrap;
    font-size: 13px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .clip .leggero {
    padding-inline: 8px;
  }
  .altre {
    width: 100%;
    margin-top: 10px;
  }
  .conserva label {
    font-weight: 500;
  }
</style>
