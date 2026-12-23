<script lang="ts">
  // Tutte le telecamere in diretta, una accanto all'altra. Un clic ne apre una.
  import { Diretta } from '@luma/ui';
  import type { Device } from '@luma/api-client';

  interface Props {
    telecamere: Device[];
    negozia: (id: string, sdp: string) => Promise<{ sdp: string }>;
    fotogramma: (id: string, t: number) => string;
    onerrore: () => void;
    onapri: (id: string) => void;
  }
  let { telecamere, negozia, fotogramma, onerrore, onapri }: Props = $props();
</script>

<div class="mosaico">
  {#each telecamere as t (t.id)}
    <button aria-label="Apri {t.name}" onclick={() => onapri(t.id)}>
      {#if t.online}
        <Diretta
          descrizione="{t.name} in diretta"
          negozia={(sdp) => negozia(t.id, sdp)}
          fotogramma={(x) => fotogramma(t.id, x)}
          {onerrore}
          mjpeg={t.source.type === 'hub' ? `/api/v1/camera/${encodeURIComponent(t.id)}/stream.mjpeg` : undefined}
        />
      {:else}
        <span class="nota">Non è in linea</span>
      {/if}
      <span class="segno"><span class="punto" class:acceso={t.online}></span>{t.name}</span>
      {#if t.state.motion}<span class="segno movimento">Movimento</span>{/if}
    </button>
  {/each}
</div>

<style>
  .mosaico {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr));
    gap: var(--luma-gap);
  }
  button {
    position: relative;
    aspect-ratio: 16 / 9;
    padding: 0;
    border-radius: 24px;
    overflow: hidden;
    background: var(--luma-surface-3);
  }
  .segno {
    position: absolute;
    top: 14px;
    left: 14px;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
    background: var(--luma-alpha-surface-92);
    color: var(--luma-text);
  }
  .movimento {
    left: auto;
    right: 14px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }
</style>
