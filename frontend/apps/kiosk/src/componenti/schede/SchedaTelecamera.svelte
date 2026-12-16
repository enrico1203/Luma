<script lang="ts">
  import type { CardSize, Device } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { ora } from '../../lib/formato';
  import { telecamera } from '../../lib/immagini';

  interface Props {
    dispositivo: Device;
    misura: CardSize;
    attiva: boolean;
  }
  let { dispositivo, misura, attiva }: Props = $props();

  // Un fotogramma ogni 30 secondi basta per la scheda; in demo l'immagine di design.
  let t = $state(Date.now());
  $effect(() => {
    if (!attiva || luma.demo) return;
    const id = setInterval(() => (t = Date.now()), 30000);
    return () => clearInterval(id);
  });
  let errore = $state(false);
  const src = $derived(luma.demo || errore ? telecamera.scheda : luma.client.camera.frameUrl(dispositivo.id, t));
  const ultimo = $derived(dispositivo.state.last_motion_at as string | null | undefined);
</script>

<div class="cam {misura}">
  <img class="foto" {src} alt="" draggable="false" onerror={() => (errore = true)} />
  <div class="sfumatura"></div>
  <div class="testo">
    <h3>{dispositivo.name}</h3>
    {#if !dispositivo.online}
      <p>Non raggiungibile</p>
    {:else if dispositivo.state.motion}
      <p>Movimento adesso</p>
    {:else if ultimo}
      <p>Movimento alle {ora(ultimo)}</p>
    {:else}
      <p>Nessun movimento</p>
    {/if}
  </div>
</div>

<style>
  .cam {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
  }
  .foto,
  .sfumatura {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .sfumatura {
    background: linear-gradient(to top, color-mix(in srgb, var(--luma-su-accento) 85%, transparent) 0%, transparent 60%);
  }
  .testo {
    position: relative;
    color: var(--luma-su-foto);
  }
  h3 {
    font-size: 18px;
    font-weight: 700;
    line-height: 23px;
  }
  p {
    margin-top: 2px;
    font-size: 14px;
    font-weight: 500;
    line-height: 18px;
  }
  .small p {
    display: none;
  }
</style>
