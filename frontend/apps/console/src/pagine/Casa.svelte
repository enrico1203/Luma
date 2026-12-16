<script lang="ts">
  // Casa: dispositivi con stato e comandi, stanze, storico, ultimi comandi.
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import Esito from '../componenti/Esito.svelte';

  let { ruolo }: { ruolo: S<'MeOut'>['role'] } = $props();
  let dettaglio = $state<unknown>();
  function errore(e: Error) {
    esito = { ok: false, testo: e.message };
  }
  type Dispositivo = S<'DeviceOut'>;

  let dispositivi = $state<Dispositivo[]>([]);
  let stanze = $state<S<'RoomOut'>[]>([]);
  let capacita = $state<S<'CapabilityOut'>[]>([]);
  let comandi = $state<S<'CommandOut'>[]>([]);
  let scelto = $state<Dispositivo | null>(null);
  let effetti = $state('');
  let esito = $state<{ ok: boolean; testo: string } | null>(null);

  async function carica() {
    dispositivi = (await api.GET('/api/v1/devices')).data!.items;
    stanze = (await api.GET('/api/v1/rooms')).data!.items;
    capacita = (await api.GET('/api/v1/capabilities')).data!;
    comandi = (await api.GET('/api/v1/commands', { params: { query: { limit: 10 } } })).data!.items;
  }

  async function prova(azione: () => Promise<unknown>, ok: string) {
    try {
      await azione();
      esito = { ok: true, testo: ok };
      await carica();
    } catch (e) {
      esito = { ok: false, testo: (e as Error).message };
    }
  }

  async function apri(id: string) {
    scelto = (await api.GET('/api/v1/devices/{device_id}', { params: { path: { device_id: id } } })).data!;
    if (scelto.capabilities.includes('effect')) {
      const r = await api.GET('/api/v1/devices/{device_id}/effects', { params: { path: { device_id: id } } });
      effetti = JSON.stringify(r.data, null, 2);
    }
  }

  // --- comandi ---
  let capacitaComando = $state('switch');
  let valoreComando = $state('true');
  const inviaComando = (id: string) =>
    prova(
      () =>
        api.POST('/api/v1/devices/{device_id}/commands', {
          params: { path: { device_id: id } },
          body: { capability: capacitaComando, value: JSON.parse(valoreComando) },
        }),
      'Comando inviato',
    );

  const rinomina = (d: Dispositivo, name: string, room_id: string | null) =>
    prova(
      () =>
        api.PATCH('/api/v1/devices/{device_id}', { params: { path: { device_id: d.id } }, body: { name, room_id } }),
      'Dispositivo aggiornato',
    );

  const salvaEffetti = (id: string) =>
    prova(
      () =>
        api.PUT('/api/v1/devices/{device_id}/effects', {
          params: { path: { device_id: id } },
          body: JSON.parse(effetti),
        }),
      'Effetti salvati',
    );

  // --- stanze ---
  let nuovaStanza = $state('');
  const aggiungiStanza = () =>
    prova(() => api.POST('/api/v1/rooms', { body: { name: nuovaStanza } }), 'Stanza aggiunta').then(
      () => (nuovaStanza = ''),
    );
  const rinominaStanza = (id: string, name: string) =>
    prova(
      () => api.PATCH('/api/v1/rooms/{room_id}', { params: { path: { room_id: id } }, body: { name } }),
      'Stanza rinominata',
    );
  const togliStanza = (id: string) =>
    prova(() => api.DELETE('/api/v1/rooms/{room_id}', { params: { path: { room_id: id } } }), 'Stanza tolta');
  const dettaglioStanza = (id: string) =>
    prova(async () => {
      dettaglio = (await api.GET('/api/v1/rooms/{room_id}', { params: { path: { room_id: id } } })).data;
    }, 'Stanza letta');

  // --- storico ---
  let serie = $state<S<'SeriesInfo'>[]>([]);
  let punti = $state<S<'Point'>[]>([]);
  let sceltaSerie = $state('');
  async function caricaSerie() {
    serie = (await api.GET('/api/v1/history/series')).data!;
  }
  async function leggiStorico() {
    const [device_id, metric] = sceltaSerie.split('|');
    const a = new Date();
    const da = new Date(a.getTime() - 24 * 3600 * 1000);
    const r = await api.GET('/api/v1/history', {
      params: { query: { device_id, metric, from: da.toISOString(), to: a.toISOString(), resolution: '15m' } },
    });
    punti = r.data!.points;
  }

  const comando = async (id: string) =>
    prova(async () => {
      dettaglio = (await api.GET('/api/v1/commands/{command_id}', { params: { path: { command_id: id } } })).data;
    }, 'Comando letto');

  $effect(() => {
    carica().catch(errore);
    if (ruolo !== 'guest') caricaSerie().catch(errore);
  });
</script>

<h1>Casa</h1>
<Esito {esito} />

<section class="scheda">
  <h2>Dispositivi</h2>
  <table>
    <thead><tr><th>Nome</th><th>Tipo</th><th>Stanza</th><th>In linea</th><th>Stato</th></tr></thead>
    <tbody>
      {#each dispositivi as d (d.id)}
        <tr>
          <td><button onclick={() => apri(d.id).catch(errore)}>{d.name}</button></td>
          <td>{d.kind}</td>
          <td>{stanze.find((s) => s.id === d.room_id)?.name ?? '—'}</td>
          <td>{d.online ? 'sì' : 'no'}</td>
          <td><pre>{JSON.stringify(d.state)}</pre></td>
        </tr>
      {:else}
        <tr><td colspan="5" class="nota">Nessun dispositivo. I nodi abbinati e la striscia LED compaiono qui.</td></tr>
      {/each}
    </tbody>
  </table>
</section>

{#if scelto}
  {@const d = scelto}
  <section class="scheda">
    <h2>{d.name}</h2>
    <p class="nota">Capacità: {d.capabilities.join(', ')}</p>
    {#if ruolo === 'admin'}
      <div class="riga">
        <label class="campo">
          Nome<input value={d.name} onchange={(e) => rinomina(d, e.currentTarget.value, d.room_id ?? null)} />
        </label>
        <label class="campo">
          Stanza
          <select value={d.room_id ?? ''} onchange={(e) => rinomina(d, d.name, e.currentTarget.value || null)}>
            <option value="">Nessuna</option>
            {#each stanze as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
          </select>
        </label>
      </div>
    {/if}
    <div class="riga">
      <label class="campo">
        Capacità
        <select bind:value={capacitaComando}>
          {#each d.capabilities as c (c)}<option value={c}>{c}</option>{/each}
        </select>
      </label>
      <label class="campo">Valore (JSON)<input bind:value={valoreComando} /></label>
      <button class="primario" onclick={() => inviaComando(d.id)}>Invia comando</button>
    </div>
    {#if ruolo === 'admin' && d.capabilities.includes('effect')}
      <label class="campo">Effetti (nome → id WLED)<textarea bind:value={effetti}></textarea></label>
      <button onclick={() => salvaEffetti(d.id)}>Salva effetti</button>
    {/if}
  </section>
{/if}

{#if ruolo === 'admin'}
  <section class="scheda">
    <h2>Stanze</h2>
    {#each stanze as s (s.id)}
      <div class="riga">
        <input value={s.name} onchange={(e) => rinominaStanza(s.id, e.currentTarget.value)} />
        <button onclick={() => dettaglioStanza(s.id)}>Dettagli</button>
        <button class="pericolo" onclick={() => togliStanza(s.id)}>Togli</button>
      </div>
    {/each}
    <div class="riga">
      <input placeholder="Nuova stanza" bind:value={nuovaStanza} />
      <button onclick={aggiungiStanza} disabled={!nuovaStanza.trim()}>Aggiungi</button>
    </div>
  </section>
{/if}
{#if ruolo !== 'guest'}
  <section class="scheda">
    <h2>Storico</h2>
    <div class="riga">
      <select bind:value={sceltaSerie}>
        <option value="">Scegli una serie</option>
        {#each serie as s (s.device_id + s.metric)}<option value="{s.device_id}|{s.metric}">
            {s.device_id} · {s.metric}
          </option>{/each}
      </select>
      <button onclick={() => leggiStorico().catch(errore)} disabled={!sceltaSerie}>Ultime 24 ore</button>
    </div>
    {#if punti.length}
      <table>
        <thead><tr><th>Ora</th><th>Valore</th><th>Min</th><th>Max</th></tr></thead>
        <tbody>
          {#each punti as p (p.ts)}
            <tr>
              <td>{new Date(p.ts).toLocaleString('it-IT')}</td><td>{p.value}</td><td>{p.min ?? ''}</td><td>
                {p.max ?? ''}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    {/if}
  </section>
{/if}
<section class="scheda">
  <h2>Ultimi comandi</h2>
  <table>
    <thead><tr><th>Quando</th><th>Destinazione</th><th>Comando</th><th>Esito</th></tr></thead>
    <tbody>
      {#each comandi as c (c.command_id)}
        <tr>
          <td>{new Date(c.created_at).toLocaleString('it-IT')}</td>
          <td>{c.target_type} {c.target_id}</td>
          <td><button onclick={() => comando(c.command_id)}>{c.name}</button></td>
          <td>{c.status}</td>
        </tr>
      {/each}
    </tbody>
  </table>
  <p class="nota">Capacità conosciute: {capacita.map((c) => c.name).join(', ')}</p>
</section>

{#if dettaglio}
  <section class="scheda">
    <h2>Dettagli</h2>
    <pre>{JSON.stringify(dettaglio, null, 2)}</pre>
    <button onclick={() => (dettaglio = undefined)}>Chiudi</button>
  </section>
{/if}

<style>
  .riga {
    display: flex;
    gap: 8px;
    align-items: end;
    flex-wrap: wrap;
    margin-bottom: 8px;
  }
</style>
