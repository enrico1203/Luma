<script lang="ts">
  // Casa: dispositivi con stato e comandi, stanze, sensori con i grafici, ultimi comandi.
  import type { S } from '@luma/api-client';
  import { Icon } from '@luma/ui';
  import { api } from '../lib/api.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import Esito from '../componenti/Esito.svelte';
  import Sensori from '../componenti/Sensori.svelte';

  let { ruolo }: { ruolo: S<'MeOut'>['role'] } = $props();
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

  // --- come si mostrano dispositivi e valori ---
  const icone: Record<string, 'light' | 'camera' | 'climate'> = { light: 'light', camera: 'camera', sensor: 'climate' };
  const nomeStanza = (id: string | null | undefined) => stanze.find((s) => s.id === id)?.name;
  const nomeDispositivo = (id: string) => dispositivi.find((d) => d.id === id)?.name ?? id;
  const infoCapacita = (nome: string) => capacita.find((c) => c.name === nome || c.state_key === nome);
  const etichetta = (nome: string) => infoCapacita(nome)?.label ?? nome;

  function testoValore(v: unknown, unita?: string | null) {
    if (typeof v === 'boolean') return v ? 'sì' : 'no';
    if (typeof v === 'number') return `${v.toLocaleString('it-IT')}${unita ? ` ${unita}` : ''}`;
    if (typeof v === 'string') return v;
    return JSON.stringify(v);
  }

  // dispositivi divisi per stanza, poi quelli senza stanza
  const gruppi = $derived([
    ...stanze.map((s) => ({ nome: s.name, voci: dispositivi.filter((d) => d.room_id === s.id) })),
    { nome: 'Senza stanza', voci: dispositivi.filter((d) => !nomeStanza(d.room_id)) },
  ].filter((g) => g.voci.length));

  async function apri(id: string) {
    scelto = (await api.GET('/api/v1/devices/{device_id}', { params: { path: { device_id: id } } })).data!;
    scegliCapacita(comandabili(scelto)[0] ?? '');
    void mostraDettaglio();
    if (scelto.capabilities.includes('effect')) {
      const r = await api.GET('/api/v1/devices/{device_id}/effects', { params: { path: { device_id: id } } });
      effetti = JSON.stringify(r.data, null, 2);
    }
  }

  // --- comandi ---
  // si possono comandare le capacità non segnate come sola lettura
  const comandabili = (d: Dispositivo) => d.capabilities.filter((c) => infoCapacita(c)?.writable !== false);
  let capacitaComando = $state('switch');
  let valoreComando = $state('true');
  const booleana = $derived(infoCapacita(capacitaComando)?.value_type === 'boolean');
  function scegliCapacita(c: string) {
    capacitaComando = c;
    valoreComando = infoCapacita(c)?.value_type === 'boolean' ? 'true' : '';
  }
  function suggerimento(c: string) {
    const i = infoCapacita(c);
    if (i?.minimum != null && i.maximum != null) return `Da ${i.minimum} a ${i.maximum}${i.unit ? ` ${i.unit}` : ''}`;
    return 'Un numero, un testo o un valore JSON';
  }
  // il valore è JSON; un testo semplice si manda così com'è
  function leggiValore(testo: string) {
    try {
      return JSON.parse(testo);
    } catch {
      return testo;
    }
  }
  const inviaComando = (id: string) =>
    prova(
      () =>
        api.POST('/api/v1/devices/{device_id}/commands', {
          params: { path: { device_id: id } },
          body: { capability: capacitaComando, value: leggiValore(valoreComando) },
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
      'Animazioni salvate',
    );

  // --- stanze ---
  let nuovaStanza = $state('');
  let stanzaAperta = $state<S<'RoomOut'> | null>(null);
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
  // aprire i dettagli legge e basta: niente esito e niente ricarica
  const dettaglioStanza = (id: string) =>
    api
      .GET('/api/v1/rooms/{room_id}', { params: { path: { room_id: id } } })
      .then((r) => (stanzaAperta = r.data!))
      .catch(errore);

  const ora = (ts: string) => new Date(ts).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });

  // --- ultimi comandi ---
  const statiComando: Record<string, string> = {
    sent: 'Inviato',
    confirmed: 'Confermato',
    expired: 'Scaduto',
    failed: 'Non riuscito',
  };
  let comandoAperto = $state<S<'CommandOut'> | null>(null);
  const comando = async (id: string) => {
    if (comandoAperto?.command_id === id) return (comandoAperto = null);
    await api
      .GET('/api/v1/commands/{command_id}', { params: { path: { command_id: id } } })
      .then((r) => (comandoAperto = r.data!))
      .catch(errore);
  };
  const quando = (ts: string) =>
    new Date(ts).toLocaleString('it-IT', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

  $effect(() => {
    carica().catch(errore);
  });
</script>

<h1>Casa</h1>
<Esito {esito} />

{#if ruolo !== 'guest'}<Sensori {capacita} admin={ruolo === 'admin'} />{/if}

<div class="due-colonne">
  <aside class="colonna" aria-label="Dispositivi">
    {#each gruppi as g (g.nome)}
      <h2>{g.nome}</h2>
      {#each g.voci as d (d.id)}
        <button class="voce" class:scelta={scelto?.id === d.id} aria-current={scelto?.id === d.id} onclick={() => apri(d.id).catch(errore)}>
          <strong>{d.name}</strong>
          <span><span class="punto" class:acceso={d.online}></span>{d.online ? 'In linea' : 'Non in linea'}</span>
        </button>
      {/each}
    {:else}
      <p class="nota">Nessun dispositivo. I nodi abbinati e la striscia LED compaiono qui.</p>
    {/each}
  </aside>

  <section class="scheda">
    {#if scelto}
      {@const d = scelto}
      <div class="testa-scheda">
        <span class="icona-tonda"><Icon name={icone[d.kind] ?? 'radio'} size={22} /></span>
        <h2 class="titolo">{d.name}</h2>
        <span class="linea"><span class="punto" class:acceso={d.online}></span>{d.online ? 'In linea' : 'Non in linea'}</span>
      </div>

      <h2 class="sezione">Stato</h2>
      <p class="nota">
        {nomeStanza(d.room_id) ?? 'Senza stanza'}{d.updated_at ? ` · aggiornato alle ${ora(d.updated_at)}` : ''}
      </p>
      <div class="valori">
        {#each Object.entries(d.state) as [chiave, valore] (chiave)}
          <div class="valore">
            <span>{etichetta(chiave)}</span>
            <strong>{testoValore(valore, infoCapacita(chiave)?.unit)}</strong>
          </div>
        {:else}
          <p class="nota">Nessun valore letto.</p>
        {/each}
      </div>

      {#if comandabili(d).length}
        <h2 class="sezione">Comando</h2>
        <p class="nota">Scegli cosa cambiare e il valore da mandare.</p>
        <div class="blocco">
          <fieldset class="scelte">
            <legend>Capacità</legend>
            {#each comandabili(d) as c (c)}
              <button aria-pressed={capacitaComando === c} onclick={() => scegliCapacita(c)}>{etichetta(c)}</button>
            {/each}
          </fieldset>
          <div class="invio">
            {#if booleana}
              <fieldset class="scelte">
                <legend>Valore</legend>
                <button aria-pressed={valoreComando === 'true'} onclick={() => (valoreComando = 'true')}>Acceso</button>
                <button aria-pressed={valoreComando === 'false'} onclick={() => (valoreComando = 'false')}>Spento</button>
              </fieldset>
            {:else}
              <label class="campo">
                Valore<input bind:value={valoreComando} placeholder={suggerimento(capacitaComando)} />
              </label>
            {/if}
          </div>
          <div class="azioni piede">
            <button class="primario" disabled={!valoreComando.trim()} onclick={() => inviaComando(d.id)}>
              <Icon name="play" size={18} />Invia comando
            </button>
          </div>
        </div>
      {/if}

      {#if ruolo === 'admin'}
        <h2 class="sezione">Nome e stanza</h2>
        <p class="nota">Le modifiche si salvano appena lasci il campo.</p>
        <div class="griglia-campi">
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
        {#if d.capabilities.includes('effect')}
          <h2 class="sezione">Animazioni</h2>
          <p class="nota">Nome dell'animazione e numero dell'effetto in WLED, in JSON.</p>
          <label class="campo">Animazioni<textarea bind:value={effetti}></textarea></label>
          <div class="azioni piede">
            <button class="primario" onclick={() => salvaEffetti(d.id)}><Icon name="check" size={18} />Salva animazioni</button>
          </div>
        {/if}
      {/if}
      <p class="nota tecnico">Identificativo {d.id} · tipo {d.kind} · capacità {d.capabilities.join(', ')}</p>
    {:else}
      <div class="vuoto">
        <span class="icona-tonda"><Icon name="home" size={26} /></span>
        <p>{dispositivi.length ? 'Scegli un dispositivo per vederne lo stato e mandargli un comando.' : 'Qui compariranno lo stato e i comandi dei dispositivi.'}</p>
      </div>
    {/if}
  </section>
</div>

<div class="affiancate">
  {#if ruolo === 'admin'}
    <section class="scheda">
      <h2>Stanze</h2>
      {#each stanze as s (s.id)}
        <div class="stanza">
          <input aria-label="Nome della stanza" value={s.name} onchange={(e) => rinominaStanza(s.id, e.currentTarget.value)} />
          <button
            class="leggero"
            aria-expanded={stanzaAperta?.id === s.id}
            onclick={() => (stanzaAperta?.id === s.id ? (stanzaAperta = null) : dettaglioStanza(s.id))}
          >
            Dettagli
          </button>
          <button class="leggero pericolo" onclick={() => confirm(`Togliere la stanza ${s.name}?`) && togliStanza(s.id)}>Togli</button>
        </div>
        {#if stanzaAperta?.id === s.id}
          {@const dentro = dispositivi.filter((d) => d.room_id === s.id)}
          <div class="blocco dettaglio">
            <p>Posizione {stanzaAperta.position + 1}{stanzaAperta.icon ? ` · icona ${stanzaAperta.icon}` : ''}</p>
            <p>{dentro.length ? dentro.map((d) => d.name).join(', ') : 'Nessun dispositivo in questa stanza.'}</p>
          </div>
        {/if}
      {:else}
        <p class="nota">Nessuna stanza.</p>
      {/each}
      <form
        class="stanza nuova"
        onsubmit={(e) => {
          e.preventDefault();
          aggiungiStanza();
        }}
      >
        <input aria-label="Nuova stanza" placeholder="Nuova stanza" bind:value={nuovaStanza} />
        <button type="submit" disabled={!nuovaStanza.trim()}><Icon name="plus" size={18} />Aggiungi</button>
      </form>
    </section>
  {/if}

  <section class="scheda">
    <h2>Ultimi comandi</h2>
    {#each comandi as c (c.command_id)}
      <button class="riga comando" aria-expanded={comandoAperto?.command_id === c.command_id} onclick={() => comando(c.command_id)}>
        <span class="testo">
          <strong>{etichetta(c.name)}</strong>
          <span>{c.target_type === 'device' ? nomeDispositivo(c.target_id) : `${c.target_type} ${c.target_id}`} · {quando(c.created_at)}</span>
        </span>
        <span class="etichetta" class:accesa={c.status === 'confirmed'} class:errore={c.status === 'failed'}>{statiComando[c.status] ?? c.status}</span>
      </button>
      {#if comandoAperto?.command_id === c.command_id}
        {@const a = comandoAperto}
        <div class="blocco dettaglio">
          <p>Valore: {testoValore(a.value)}</p>
          {#if a.detail}<p>{a.detail}</p>{/if}
          <p class="nota">Aggiornato {quando(a.updated_at)} · scade {quando(a.expires_at)}</p>
        </div>
      {/if}
    {:else}
      <p class="nota">Nessun comando inviato.</p>
    {/each}
    <p class="nota capacita">Capacità conosciute: {capacita.map((c) => c.label).join(', ')}</p>
  </section>
</div>

<style>
  .due-colonne > .scheda {
    /* sotto la barra in alto del telefono */
    scroll-margin-top: 84px;
  }
  .linea {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-alpha-text-60);
    white-space: nowrap;
  }
  .invio {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: 12px;
  }
  .invio > .campo {
    flex: 1 1 200px;
  }
  .blocco > .piede {
    margin: 0 0 8px;
  }
  .tecnico {
    margin: 22px 0 0;
  }
  .stanza {
    display: flex;
    align-items: center;
    gap: 4px;
    margin-bottom: 8px;
  }
  .stanza > input {
    flex: 1;
  }
  .nuova {
    gap: 8px;
    margin-top: 14px;
  }
  .dettaglio {
    font-size: 14px;
  }
  .dettaglio p {
    margin: 0 0 4px;
  }
  .comando {
    width: 100%;
    text-align: left;
    background: none;
    border-radius: 0;
  }
  .capacita {
    margin: 14px 0 0;
  }
</style>
