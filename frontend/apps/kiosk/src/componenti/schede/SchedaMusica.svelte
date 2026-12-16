<script lang="ts">
  import { Icon } from '@luma/ui';
  import type { CardSize } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import Copertina from '../Copertina.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();
  const m = $derived(luma.stato?.media);

  function playPausa(e: MouseEvent) {
    e.stopPropagation();
    if (!m) return;
    const play = !m.playing;
    luma.musica({ action: play ? 'play' : 'pause' }, { playing: play });
  }
</script>

<div class="musica {misura}">
  <div class="comandi">
    <Copertina url={m?.track?.art_url} size={misura === 'small' ? 56 : 84} raggio={16} />
    {#if m?.track}
      <button type="button" class="play" aria-label={m.playing ? 'Pausa' : 'Riproduci'} onclick={playPausa} onpointerdown={(e) => e.stopPropagation()}>
        <Icon name={m.playing ? 'pause' : 'play'} size={24} />
      </button>
    {/if}
  </div>
  {#if misura !== 'small'}
    <div class="brano">
      {#if m?.track}
        <h3>{m.track.title}</h3>
        <p>{m.track.artist}</p>
      {:else}
        <h3>Musica</h3>
        <p>Niente in riproduzione</p>
      {/if}
    </div>
  {/if}
</div>

<style>
  .musica {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .comandi {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .play {
    width: 56px;
    height: 56px;
    border-radius: 28px;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    display: grid;
    place-items: center;
  }
  .play:active {
    transform: scale(0.94);
  }
  h3 {
    font-size: 18px;
    font-weight: 700;
    line-height: 23px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  p {
    margin-top: 2px;
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
</style>
