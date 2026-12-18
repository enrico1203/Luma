<script lang="ts">
  // Telecamera: diretta, clip registrate, conservazione e zone senza movimento.
  import type { S } from '@luma/api-client';
  import { Diretta, Rilevamenti } from '@luma/ui';
  import { api, stato as hub } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import ZoneEscluse from '../componenti/ZoneEscluse.svelte';

  let { admin }: { admin: boolean } = $props();

  const telecamere = $derived(Object.values(hub.valore?.devices ?? {}).filter((d) => d.capabilities.includes('camera')));
  let scelta = $state('');
  const camera = $derived(telecamere.find((d) => d.id === scelta) ?? telecamere[0]);
  const id = $derived(camera?.id);
  const registra = $derived(camera?.state.record_motion === true);
  // Una telecamera senza movimento fa solo la diretta: niente clip.
  const movimenti = $derived(!!camera?.capabilities.includes('motion'));
  const webcamHub = $derived(camera?.source.type === 'hub');

  // Debug della webcam dell'hub: la richiesta vale 30 secondi e si rinnova finché resta aperto.
  let debug = $state(false);
  $effect(() => {
    if (!debug || !webcamHub || !id) return;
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
  let aperta = $state<string | null>(null);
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

  const negozia = async (device_id: string, sdp: string) =>
    (await api.POST('/api/v1/camera/{device_id}/webrtc', { params: { path: { device_id } }, body: { sdp } })).data!;

  // <img> e <video> usano il cookie ma non lo rinnovano: se è scaduto ci pensa questa richiesta.
  const rinnovaAccesso = () => api.GET('/api/v1/auth/me').catch(() => undefined);
  const fotogramma = (device_id: string, t: number) => `/api/v1/camera/${encodeURIComponent(device_id)}/frame?t=${t}`;

  async function apri(clip_id: string) {
    await rinnovaAccesso();
    aperta = clip_id;
  }
</script>

<h1>Telecamera</h1>
<Avviso {stato} />

{#if !camera}
  <p class="nota">
    Nessuna telecamera. Quella di un nodo si accende dalla pagina Nodi; la webcam dell'hub con LUMA_HUB_CAMERA nel file
    .env.
  </p>
{:else}
  {@const path = { device_id: camera.id }}
  <fieldset class="moduli" disabled={stato.occupato}>
    <section class="scheda">
      <div class="azioni">
        {#if telecamere.length > 1}
          <select aria-label="Telecamera" value={camera.id} onchange={(e) => (scelta = e.currentTarget.value)}>
            {#each telecamere as t (t.id)}<option value={t.id}>{t.name}</option>{/each}
          </select>
        {:else}<h2>{camera.name}</h2>{/if}
        <span class="nota">{camera.online ? (camera.state.motion ? 'Movimento adesso' : 'In linea') : 'Non in linea'}</span>
        {#if camera.state.vision_error}<span class="nota" role="alert">{camera.state.vision_error}</span>{/if}
      </div>
      {#if camera.online}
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
          </div>
        {/key}
      {/if}
      <div class="azioni">
        <a href={fotogramma(camera.id, 0)} download="{camera.name}.jpg">Scarica un fotogramma</a>
        {#if webcamHub && camera.online}
          <label><input type="checkbox" bind:checked={debug} /> Mostra debug</label>
        {/if}
        {#if movimenti}
        <button
          class="primario"
          onclick={() =>
            esegui(() => api.POST('/api/v1/camera/{device_id}/record', { params: { path }, body: { seconds: secondi } }))}
        >
          Registra
        </button>
        <label>per <input type="number" min="5" max="60" bind:value={secondi} /> secondi</label>
        <label>
          <input
            type="checkbox"
            checked={registra}
            onchange={(e) => {
              const value = { record_motion: e.currentTarget.checked };
              esegui(() =>
                api.POST('/api/v1/devices/{device_id}/commands', { params: { path }, body: { capability: 'camera', value } }),
              );
            }}
          />
          Registra i movimenti
        </label>
        {/if}
      </div>
    </section>

    {#if movimenti}
    <section class="scheda">
      <h2>Clip</h2>
      {#if admin}
        <div class="azioni">
          <label>Conserva per <input type="number" min="1" max="365" bind:value={giorni} /> giorni</label>
          <button onclick={() => esegui(() => api.PATCH('/api/v1/settings', { body: { clips_keep_days: giorni } }))}>
            Salva
          </button>
        </div>
      {/if}
      <ul>
        {#each clip as c (c.id)}
          {@const quando = new Date(c.started_at).toLocaleString('it')}
          <li>
            {#if aperta === c.id}
              <!-- svelte-ignore a11y_media_has_caption -->
              <video src={c.video_url} controls autoplay></video>
            {:else}
              <button class="miniatura" aria-label="Guarda la clip del {quando}" onclick={() => apri(c.id)}>
                <img src={c.thumbnail_url} alt="" />
              </button>
            {/if}
            <span>{quando} · {Math.round(c.duration_s)} s · {(c.size_bytes / 1e6).toLocaleString('it', { maximumFractionDigits: 1 })} MB</span>
            {#if admin}
              <button
                class="pericolo"
                onclick={() =>
                  confirm('Cancellare questa clip?') &&
                  esegui(async () => {
                    await api.DELETE('/api/v1/camera/clips/{clip_id}', { params: { path: { clip_id: c.id } } });
                    clip = clip.filter((x) => x.id !== c.id);
                  })}
              >
                Cancella
              </button>
            {/if}
          </li>
        {:else}<li class="nota">Nessuna clip registrata.</li>{/each}
      </ul>
      {#if altre}<button onclick={() => leggiClip(camera.id, altre!)}>Mostra altre</button>{/if}
    </section>
    {/if}

    {#if admin && camera.online && movimenti && !webcamHub}
      {#key camera.id}<ZoneEscluse nodo={camera.id} />{/key}
    {/if}
  </fieldset>
{/if}

<style>
  a {
    color: var(--luma-accent);
    font-weight: 600;
  }
  .video {
    position: relative;
    aspect-ratio: 16 / 9;
    max-width: 800px;
    border-radius: 16px;
    overflow: hidden;
    margin-bottom: 12px;
    background: var(--luma-surface-3);
  }
  ul {
    list-style: none;
    padding: 0;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 16px;
  }
  li {
    display: flex;
    flex-direction: column;
    gap: 6px;
    align-items: start;
  }
  li video,
  .miniatura {
    width: 100%;
    aspect-ratio: 16 / 9;
    border-radius: 12px;
    overflow: hidden;
    padding: 0;
  }
  .miniatura img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  input[type='number'] {
    width: 5em;
  }
</style>
