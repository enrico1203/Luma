<script lang="ts">
  // Tutte le telecamere insieme: un tocco ne apre una. Sotto, gli ultimi movimenti di ognuna.
  import { Diretta } from '@luma/ui';
  import type { Clip, Device } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { quando } from '../lib/formato';

  interface Props {
    telecamere: Device[];
    attiva: boolean;
    onapri: (id: string, clip?: Clip) => void;
  }
  let { telecamere, attiva, onapri }: Props = $props();

  // con due telecamere resta lo spazio per i movimenti; con tre o più servono due righe di video
  const conMovimenti = $derived(telecamere.length <= 2);
  const visibili = $derived(telecamere.slice(0, 4));
  const nome = (id: string) => telecamere.find((t) => t.id === id)?.name ?? '';

  let clip = $state<Clip[]>([]);
  // si ricarica quando una telecamera salva una clip
  const versione = $derived(telecamere.map((t) => `${t.id}|${t.state.last_clip_at ?? ''}`).join());
  $effect(() => {
    if (!attiva || !conMovimenti) return;
    const ids = versione.split(',').map((v) => v.split('|')[0]);
    let valido = true;
    void Promise.all(ids.map((id) => luma.client.camera.clips(id, 5).then((r) => r.items, () => [] as Clip[]))).then((r) => {
      if (valido) clip = r.flat().sort((a, b) => b.started_at.localeCompare(a.started_at)).slice(0, 5);
    });
    return () => (valido = false);
  });
</script>

<div class="griglia" class:basse={!conMovimenti}>
  {#each visibili as t (t.id)}
    <button type="button" class="video" aria-label="Apri {t.name}" onclick={() => onapri(t.id)}>
      {#if attiva && t.online}
        <Diretta
          descrizione="{t.name} in diretta"
          negozia={(sdp) => luma.client.camera.negotiate(t.id, sdp)}
          fotogramma={(x) => luma.client.camera.frameUrl(t.id, x)}
          mjpeg={t.source.type === 'hub' ? `/api/v1/camera/${encodeURIComponent(t.id)}/stream.mjpeg` : undefined}
        />
      {/if}
      <span class="etichetta"><span class="pallino" class:spento={!t.online}></span>{t.name}</span>
      {#if !t.online}<span class="messaggio">Non risponde</span>
      {:else if t.state.motion}<span class="etichetta movimento">Movimento</span>{/if}
    </button>
  {/each}
</div>
{#if conMovimenti}
  <h2>Ultimi movimenti</h2>
  {#if clip.length}
    <ul>
      {#each clip as c (c.id)}
        <li>
          <button type="button" class="clip" onclick={() => onapri(c.device_id, c)}>
            <img src={c.thumbnail_url} alt="" width="160" height="80" />
            <span><strong>{quando(orologio.adesso, new Date(c.started_at))}</strong> {nome(c.device_id)}</span>
          </button>
        </li>
      {/each}
    </ul>
  {:else}
    <p>Nessun movimento registrato</p>
  {/if}
{/if}

<style>
  .griglia {
    display: grid;
    grid-template-columns: 426px 426px;
    grid-auto-rows: 240px;
    gap: 16px;
    margin-top: 16px;
  }
  .griglia.basse {
    grid-auto-rows: 190px;
  }
  .video {
    position: relative;
    border-radius: 24px;
    overflow: hidden;
    background: var(--luma-surface-3);
  }
  .etichetta {
    position: absolute;
    left: 14px;
    top: 14px;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 7px 14px;
    border-radius: 20px;
    background: color-mix(in srgb, var(--luma-su-accento) 75%, transparent);
    color: var(--luma-su-foto);
    font-size: 13px;
    font-weight: 600;
    line-height: 18px;
  }
  .movimento {
    left: auto;
    right: 14px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }
  .pallino {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .pallino.spento {
    background: var(--luma-surface-3);
  }
  .messaggio {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 16px;
    font-weight: 600;
    color: var(--luma-alpha-text-70);
  }
  h2 {
    margin: 14px 0 8px;
    font-size: 16px;
    font-weight: 700;
    line-height: 20px;
  }
  ul {
    display: flex;
    gap: 17px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .clip {
    width: 160px;
    text-align: left;
  }
  .clip img {
    display: block;
    width: 160px;
    height: 80px;
    border-radius: 14px;
    object-fit: cover;
  }
  .clip span {
    display: block;
    margin-top: 4px;
    font-size: 13px;
    line-height: 16px;
    color: var(--luma-alpha-text-70);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .clip strong {
    color: var(--luma-text);
  }
  p {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
</style>
