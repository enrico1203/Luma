<script lang="ts">
  // Zone in cui il movimento non conta, disegnate con il dito o il mouse sopra
  // un fotogramma. Fanno parte della configurazione del nodo.
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import { Icon } from '@luma/ui';
  import Avviso from './Avviso.svelte';

  let { nodo }: { nodo: string } = $props();
  type Zona = number[]; // [x, y, larghezza, altezza] in frazioni dell'immagine

  let config: S<'NodeConfigBody'>;
  let zone = $state<Zona[]>([]);
  let nuova = $state<Zona | null>(null);
  let inizio = [0, 0];
  const sfondo = $derived(`/api/v1/camera/${encodeURIComponent(nodo)}/frame?t=${Date.now()}`);
  const { stato, esegui } = operazione(carica);

  async function carica() {
    const dettaglio = (await api.GET('/api/v1/nodes/{node_id}', { params: { path: { node_id: nodo } } })).data!;
    const { rev: _rev, ...corpo } = dettaglio.desired_config;
    config = corpo as S<'NodeConfigBody'>;
    zone = config.modules.camera?.ignore_zones ?? [];
  }

  async function salva() {
    const camera = { ...config.modules.camera!, ignore_zones: $state.snapshot(zone) };
    await api.PUT('/api/v1/nodes/{node_id}/config', {
      params: { path: { node_id: nodo } },
      body: { ...config, modules: { ...config.modules, camera } },
    });
  }

  function punto(e: PointerEvent) {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const frazione = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000;
    return [frazione((e.clientX - r.left) / r.width), frazione((e.clientY - r.top) / r.height)];
  }
  function comincia(e: PointerEvent) {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    inizio = punto(e);
    nuova = [...inizio, 0, 0];
  }
  function allarga(e: PointerEvent) {
    if (!nuova) return;
    const [x, y] = punto(e);
    nuova = [Math.min(x, inizio[0]), Math.min(y, inizio[1]), Math.abs(x - inizio[0]), Math.abs(y - inizio[1])];
  }
  function finisci() {
    if (nuova && nuova[2] > 0.02 && nuova[3] > 0.02) zone.push(nuova);
    nuova = null;
  }
  const posizione = ([x, y, l, a]: Zona) => `left:${x * 100}%;top:${y * 100}%;width:${l * 100}%;height:${a * 100}%`;
</script>

<section class="scheda">
  <div class="testa-scheda">
    <h2>Zone da ignorare</h2>
    <span class="nota">{zone.length === 1 ? '1 zona' : `${zone.length} zone`}</span>
  </div>
  <p class="nota">
    Il movimento in queste zone non fa partire la registrazione. Trascina sull'immagine per coprire alberi, strada o altro
    che si muove sempre; tocca una zona per toglierla.
  </p>
  <Avviso {stato} />
  <div class="area" role="application" aria-label="Zone da ignorare" onpointerdown={comincia} onpointermove={allarga} onpointerup={finisci}>
    <img src={sfondo} alt="" draggable="false" />
    {#each zone as zona, i (i)}
      <button
        class="zona"
        style={posizione(zona)}
        aria-label="Togli la zona {i + 1}"
        onpointerdown={(e) => e.stopPropagation()}
        onclick={() => zone.splice(i, 1)}
      ><span>{i + 1}</span></button>
    {/each}
    {#if nuova}<div class="zona" style={posizione(nuova)}></div>{/if}
  </div>
  <div class="azioni piede">
    <button class="primario" disabled={stato.occupato} onclick={() => esegui(salva, 'Zone salvate.')}>
      <Icon name="check" size={18} />Salva le zone
    </button>
  </div>
</section>

<style>
  .area {
    position: relative;
    aspect-ratio: 16 / 9;
    margin-top: 12px;
    border-radius: 18px;
    overflow: hidden;
    touch-action: none;
    cursor: crosshair;
    background: var(--luma-surface-3);
  }
  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    pointer-events: none;
  }
  .zona {
    position: absolute;
    padding: 0;
    border-radius: 4px;
    border: 2px solid var(--luma-accent);
    background: var(--luma-alpha-accent-40);
    cursor: pointer;
  }
  .zona > span {
    position: absolute;
    top: 6px;
    left: 6px;
    min-width: 22px;
    padding: 2px 6px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }
  .piede {
    margin-top: 16px;
  }
</style>
