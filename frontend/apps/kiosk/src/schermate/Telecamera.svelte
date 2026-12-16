<script lang="ts">
  // Telecamera: video in diretta e movimenti registrati.
  // Il flusso arriva da /api/v1/camera/{id}/stream; se non c'è si passa ai
  // fotogrammi singoli ogni 2 secondi. In demo si vede l'immagine di design.
  import { Interruttore, Scheda } from '@luma/ui';
  import type { Clip } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { giorniDa, quando, secondi } from '../lib/formato';
  import { telecamera } from '../lib/immagini';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  const cam = $derived(Object.values(luma.stato?.devices ?? {}).find((d) => d.capabilities.includes('camera')));
  const registra = $derived(!!cam?.state.record_motion);

  let modo = $state<'flusso' | 'fotogrammi'>('flusso');
  let t = $state(Date.now());
  let clip = $state<Clip[]>([]);
  let scelta = $state<Clip | null>(null);
  let erroreVideo = $state(false);

  const sorgente = $derived.by(() => {
    if (!cam || !attiva) return '';
    if (luma.demo) return telecamera.grande;
    return modo === 'flusso' ? luma.client.camera.streamUrl(cam.id) : luma.client.camera.frameUrl(cam.id, t);
  });

  $effect(() => {
    if (!attiva || modo !== 'fotogrammi' || luma.demo) return;
    const id = setInterval(() => (t = Date.now()), 2000);
    return () => clearInterval(id);
  });

  async function caricaClip(id: string) {
    try {
      const p = await luma.client.camera.clips(id, 4);
      clip = p.items;
    } catch {
      clip = [];
    }
  }

  // le clip si ricaricano entrando e quando arriva un nuovo movimento
  $effect(() => {
    const id = cam?.id;
    void cam?.state.last_motion_at;
    if (attiva && id) caricaClip(id);
  });

  $effect(() => {
    if (!attiva) scelta = null;
  });

  const oggi = $derived(clip.filter((c) => giorniDa(orologio.adesso, new Date(c.started_at)) === 0).length);

  function cambiaRegistrazione(v: boolean) {
    if (cam) luma.dispositivo(cam.id, 'camera', { record_motion: v }, { record_motion: v });
  }

  function miniatura(c: Clip) {
    return luma.demo ? telecamera.mini : luma.client.camera.mediaUrl(c.thumbnail_url);
  }
</script>

<div class="tele">
  {#if !cam}
    <h1 class="luma-titolo">Telecamera</h1>
    <p class="luma-sottotitolo">Nessuna telecamera collegata.</p>
  {:else}
    <div class="testata">
      <div>
        <h1 class="luma-titolo">{cam.name}</h1>
        <p class="luma-sottotitolo">I video restano sull’hub</p>
      </div>
      <div class="registra">
        <span>Registra i movimenti</span>
        <Interruttore checked={registra} label="Registra i movimenti" onchange={cambiaRegistrazione} disabled={!cam.online} />
      </div>
    </div>
    <div class="pannelli">
      <div class="video">
        {#if scelta}
          {#if erroreVideo}
            <img src={miniatura(scelta)} alt="" class="riempi" />
            <div class="messaggio">Video non disponibile</div>
          {:else}
            <!-- svelte-ignore a11y_media_has_caption -->
            <video src={luma.client.camera.mediaUrl(scelta.video_url)} class="riempi" autoplay playsinline onerror={() => (erroreVideo = true)}></video>
          {/if}
          <button type="button" class="etichetta" onclick={() => (scelta = null)}>
            <span class="pallino diretta" aria-hidden="true"></span>Torna alla diretta
          </button>
        {:else}
          {#if sorgente}
            <img
              src={sorgente}
              alt="Ingresso in diretta"
              class="riempi"
              onerror={() => {
                if (modo === 'flusso') modo = 'fotogrammi';
              }}
            />
          {/if}
          {#if !cam.online}
            <div class="messaggio">La telecamera non risponde</div>
          {/if}
          <div class="etichetta">
            <span class="pallino" aria-hidden="true"></span>{cam.online ? 'In diretta' : 'Non in linea'}
          </div>
        {/if}
      </div>
      <Scheda style="width:280px;height:396px;display:flex;flex-direction:column;gap:18px">
        <div class="mov-testa">
          <h2>Movimenti</h2>
          <span>{oggi} oggi</span>
        </div>
        {#if !clip.length}
          <p class="vuoto">Nessun movimento registrato</p>
        {:else}
          <ul>
            {#each clip as c (c.id)}
              <li>
                <button
                  type="button"
                  class="clip"
                  class:scelta={scelta?.id === c.id}
                  onclick={() => {
                    erroreVideo = false;
                    scelta = c;
                  }}
                >
                  <img src={miniatura(c)} alt="" width="96" height="64" />
                  <span class="testo">
                    <strong>{quando(orologio.adesso, new Date(c.started_at))}</strong>
                    <span>{secondi(c.duration_s)}</span>
                  </span>
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </Scheda>
    </div>
  {/if}
</div>

<style>
  .tele {
    position: absolute;
    inset: 0;
    padding: 20px 36px 0;
  }
  .testata {
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 64px;
  }
  .testata p {
    margin-top: 2px;
  }
  .registra {
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 15px;
    font-weight: 600;
  }
  .pannelli {
    display: flex;
    gap: 16px;
    margin-top: 16px;
  }
  .video {
    position: relative;
    width: 572px;
    height: 396px;
    border-radius: 24px;
    overflow: hidden;
    background: var(--luma-surface-3);
  }
  .riempi {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .etichetta {
    position: absolute;
    left: 16px;
    top: 16px;
    height: 32px;
    padding: 8px 14px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--luma-su-accento) 75%, transparent);
    color: var(--luma-su-foto);
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    font-weight: 600;
  }
  .pallino {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .messaggio {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    color: var(--luma-su-foto);
    font-size: 16px;
    font-weight: 600;
    background: color-mix(in srgb, var(--luma-su-accento) 45%, transparent);
  }
  .mov-testa {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  h2 {
    font-size: 20px;
    font-weight: 700;
    line-height: 25px;
  }
  .mov-testa span {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 18.75px;
  }
  .clip {
    display: flex;
    align-items: center;
    gap: 14px;
    width: 100%;
    text-align: left;
    border-radius: 12px;
  }
  .clip img {
    width: 96px;
    height: 64px;
    border-radius: 12px;
    object-fit: cover;
  }
  .clip.scelta img {
    box-shadow: 0 0 0 2px var(--luma-accent);
  }
  .testo {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  strong {
    font-size: 16px;
    font-weight: 700;
    line-height: 20px;
  }
  .testo span {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
  }
  .vuoto {
    color: var(--luma-alpha-text-70);
    font-size: 14px;
  }
</style>
