<script lang="ts">
  // "Dove vuoi ascoltare?": si apre a ogni play. Il volume si imposta prima che parta il suono.
  import { Cursore, Foglio, Icon } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';

  let uscite = $state<S<'OutputOut'>[]>([]);
  let nota = $state('');
  let volume = $state(30);
  let testoVolume = $state<HTMLSpanElement | null>(null);

  $effect(() => {
    if (!luma.chiediUscita) return;
    uscite = [];
    nota = 'Cerco i dispositivi…';
    luma.client.media.outputs().then(
      (r) => {
        uscite = r;
        nota = 'Nessun dispositivo acceso. Apri Spotify sul telefono o su una cassa.';
      },
      (e) => (nota = (e as Error).message),
    );
  });

  function scegli(o: S<'OutputOut'>) {
    luma.chiediUscita = false;
    const partenza = Math.round(volume);
    luma.musica({ action: 'play', output_id: o.id, volume: partenza }, luma.stato?.media ? { output_name: o.name, volume: partenza } : {});
  }
</script>

<Foglio aperto={luma.chiediUscita} titolo="Dove vuoi ascoltare?" onchiudi={() => (luma.chiediUscita = false)} altezza={440}>
  <div class="volume">
    <Icon name="volume" size={20} />
    <span>Volume di partenza</span>
    <div class="cursore">
      <Cursore variante="volume" label="Volume di partenza" value={volume} etichetta={testoVolume} onchange={(v) => (volume = v)} />
    </div>
    <span class="percento" bind:this={testoVolume}>{Math.round(volume)}%</span>
  </div>
  <div class="uscite">
    {#each uscite as o (o.id)}
      <button type="button" onclick={() => scegli(o)}>
        <Icon name="speaker" size={22} />
        <span>{o.name}</span>
        {#if o.active}<span class="ultimo">Usato per ultimo</span>{/if}
      </button>
    {:else}
      <p>{nota}</p>
    {/each}
  </div>
</Foglio>

<style>
  .volume {
    display: flex;
    align-items: center;
    gap: 12px;
    height: 48px;
    margin-bottom: 12px;
    font-size: 15px;
    font-weight: 600;
  }
  .cursore {
    flex: 1;
  }
  .percento {
    width: 44px;
    text-align: right;
  }
  .uscite {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .uscite button {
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
  .ultimo {
    margin-left: auto;
    font-size: 13px;
    color: var(--luma-alpha-text-70);
  }
  p {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
</style>
