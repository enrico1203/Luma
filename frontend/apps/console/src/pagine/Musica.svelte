<script lang="ts">
  // Musica: brano corrente, comandi, dispositivi, coda e ricerca.
  import { Icon, type NomeIcona } from '@luma/ui';
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

  let uscite = $state<S<'OutputOut'>[]>([]);
  let coda = $state<S<'TrackOut'>[]>([]);
  let trovati = $state<S<'FoundOut'>[]>([]);
  let testo = $state('');
  const m = $derived(diretta.valore?.media);
  const collegato = $derived(diretta.valore?.connectors.spotify?.status === 'ok');
  const tipi = { track: 'Brano', album: 'Album', playlist: 'Playlist' };
  const { stato, esegui } = operazione(async () => {});

  const manda = (body: S<'MediaCommand'>) => esegui(() => api.POST('/api/v1/media/command', { body }));
  const leggi = () =>
    esegui(async () => {
      uscite = (await api.GET('/api/v1/media/outputs')).data!;
      coda = (await api.GET('/api/v1/media/queue')).data!;
    });
  const cerca = () =>
    esegui(async () => (trovati = (await api.GET('/api/v1/media/search', { params: { query: { q: testo } } })).data!));
</script>

{#snippet comando(icona: NomeIcona, nome: string, body: S<'MediaCommand'>)}
  <button aria-label={nome} title={nome} onclick={() => manda(body)}><Icon name={icona} size={20} /></button>
{/snippet}

<h1>Musica</h1>
<Avviso {stato} />
{#if !collegato}
  <section class="scheda"><p>Spotify non è collegato. Si collega dalla pagina <a href="#/connettori">Connettori</a>.</p></section>
{:else}
  <fieldset class="moduli" disabled={stato.occupato}>
    <section class="scheda">
      <h2>{m?.track?.title ?? 'Niente in riproduzione'}</h2>
      {#if m?.track}<p>{m.track.artist} · {m.output_name}</p>{/if}
      <div class="azioni">
        {#if m}{@render comando('prev', 'Brano precedente', { action: 'previous' })}{/if}
        {#if m?.playing}{@render comando('pause', 'Pausa', { action: 'pause' })}
        {:else}{@render comando('play', 'Riproduci', { action: 'play' })}{/if}
        {#if m}{@render comando('next', 'Brano successivo', { action: 'next' })}{/if}
      </div>
      {#if m}
        <label class="campo">
          Volume<input
            type="range"
            min="0"
            max="100"
            value={m.volume}
            onchange={(e) => manda({ action: 'volume', volume: e.currentTarget.valueAsNumber })}
          />
        </label>
        <div class="azioni">
          <label>
            <input type="checkbox" checked={m.shuffle} onchange={() => manda({ action: 'shuffle', shuffle: !m.shuffle })} />
            Ordine casuale
          </label>
          <label>
            <input type="checkbox" checked={m.liked} onchange={() => manda({ action: 'like', liked: !m.liked })} />
            Nei preferiti
          </label>
        </div>
        <label class="campo">
          Ripeti<select
            value={m.repeat}
            onchange={(e) => manda({ action: 'repeat', repeat: e.currentTarget.value as 'off' | 'context' | 'track' })}
          >
            <option value="off">No</option>
            <option value="context">Tutto</option>
            <option value="track">Il brano</option>
          </select>
        </label>
      {/if}
    </section>
    <section class="scheda">
      <h2>Cerca</h2>
      <form
        class="azioni"
        onsubmit={(e) => {
          e.preventDefault();
          void cerca();
        }}
      >
        <input aria-label="Cerca" bind:value={testo} maxlength="100" required />
        <button type="submit">Cerca</button>
      </form>
      {#each trovati as t (t.uri)}
        <div class="azioni">
          {@render comando('play', `Riproduci ${t.title}`, { action: 'play', uri: t.uri })}
          <span>{t.title} · {tipi[t.kind]}{t.artist ? ` di ${t.artist}` : ''}</span>
        </div>
      {/each}
    </section>
    <section class="scheda">
      <h2>Dispositivi e coda</h2>
      <div class="azioni"><button onclick={leggi}>Leggi da Spotify</button></div>
      {#each uscite as u (u.id)}
        <div class="azioni">
          <button disabled={u.active} onclick={() => manda({ action: 'transfer', output_id: u.id })}>
            {u.active ? `In uso: ${u.name}` : `Ascolta su ${u.name}`}
          </button>
        </div>
      {/each}
      <ol>
        {#each coda as b, i (i)}<li>{b.title} · {b.artist}</li>{/each}
      </ol>
    </section>
  </fieldset>
{/if}
