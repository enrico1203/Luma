<script lang="ts">
  // Nodi: richieste di abbinamento, elenco, configurazione a revisioni,
  // pagina e-ink, comandi, diagnostica (piano, sezione 10).
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { Icon, type NomeIcona } from '@luma/ui';
  import Esito from '../componenti/Esito.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import ModuloSchema, { type Schema } from '../componenti/ModuloSchema.svelte';
  import schemaNodo from '../../../../../contracts/schemas/node-config.schema.json';

  // La revisione la assegna l'hub: nel modulo non compare.
  const { rev: _rev, ...campiConfig } = schemaNodo.properties;
  const schemaConfig: Schema = { type: 'object', properties: campiConfig as Record<string, Schema> };

  // Pagine dell'e-ink, nell'ordine dello schema: servono al campo "page" e ai comandi
  const pagine = [
    { id: 'normal', nome: 'Normale' },
    { id: 'status', nome: 'Stato' },
    { id: 'debug', nome: 'Debug' },
    { id: 'pairing', nome: 'Abbinamento' },
    { id: 'error', nome: 'Errore' },
  ] as const;

  // Nomi italiani e pulsanti per i campi dello schema, che resta in inglese.
  const campi: Record<string, Partial<Schema>> = {
    name: { title: 'Nome' },
    gateway: { title: 'Nodo che fa da ponte' },
    channel: { title: 'Canale' },
    power_dbm: { title: 'Potenza (dBm)', pulsanti: true },
    air_rate_kbps: { title: 'Velocità in aria (kbps)' },
    network: { title: 'Rete' },
    enabled: { title: 'Attivo' },
    interval_s: { title: 'Lettura ogni (secondi)' },
    temperature_offset_c: { title: 'Correzione della temperatura (°C)' },
    page: { title: 'Pagina', pulsanti: true, nomi: pagine.map((p) => p.nome) },
    refresh_s: { title: 'Aggiornamento ogni (secondi)' },
    resolution: { title: 'Risoluzione', pulsanti: true },
    motion: { title: 'Rileva il movimento' },
    motion_sensitivity: { title: 'Sensibilità al movimento (1–100)' },
    ignore_zones: { title: 'Zone da ignorare', description: 'Rettangoli x1, y1, x2, y2, con valori da 0 a 1.' },
    pre_roll_s: { title: 'Secondi tenuti prima del movimento' },
    record_motion: { title: 'Registra quando c’è movimento' },
  };
  campi.uplink = { title: 'Collegamento' };
  const nomiSensori = ['Temperatura', 'Umidità', 'Pressione', 'Luce', 'Raggi UV', 'Qualità aria'];
  function traduci(nome: string, s: Schema): Schema {
    const t: Schema = { ...s, ...campi[nome] };
    if (s.properties)
      t.properties = Object.fromEntries(Object.entries(s.properties).map(([k, v]) => [k, traduci(k, v)]));
    if (nome === 'uplink') t.oneOf = s.oneOf!.map((f, i) => ({ ...traduci('', f), title: ['WiFi', 'LoRa'][i] }));
    if (nome === 'sensors') Object.assign(t, { title: 'Sensori', pulsanti: true, items: { ...s.items, nomi: nomiSensori } });
    return t;
  }

  // La configurazione divisa in blocchi: ognuno modifica una parte dell'oggetto.
  const proprieta = traduci('', schemaConfig).properties!;
  const moduli = proprieta.modules.properties!;
  const blocchiConfig: { titolo: string; icona: NomeIcona; percorso: string[]; schema: Schema }[] = [
    {
      titolo: 'Nome e collegamento',
      icona: 'wifi',
      percorso: [],
      schema: { type: 'object', properties: { name: proprieta.name, uplink: proprieta.uplink } },
    },
    { titolo: 'Sensori ambientali', icona: 'climate', percorso: ['modules', 'env_hat'], schema: moduli.env_hat },
    { titolo: 'Schermo e-ink', icona: 'settings', percorso: ['modules', 'eink'], schema: moduli.eink },
    { titolo: 'Telecamera', icona: 'camera', percorso: ['modules', 'camera'], schema: moduli.camera },
    { titolo: 'Radio LoRa', icona: 'radio', percorso: ['radio'], schema: proprieta.radio },
    { titolo: 'Ponte LoRa per gli altri nodi', icona: 'radio', percorso: ['modules', 'lora_gateway'], schema: moduli.lora_gateway },
  ];
  type Oggetto = Record<string, unknown>;
  const leggi = (o: Oggetto, percorso: string[]): unknown =>
    percorso.reduce<unknown>((x, k) => (x as Oggetto | undefined)?.[k], o);
  function scrivi(o: Oggetto, [k, ...resto]: string[], v: unknown): Oggetto {
    if (k === undefined) return v as Oggetto;
    return { ...o, [k]: scrivi((o[k] ?? {}) as Oggetto, resto, v) };
  }

  let { admin }: { admin: boolean } = $props();
  let richieste = $state<S<'ClaimOut'>[]>([]);
  let nodi = $state<S<'NodeOut'>[]>([]);
  let scelto = $state<S<'NodeDetail'> | null>(null);
  let revisioni = $state<S<'RevisionOut'>[]>([]);
  let esito = $state<{ ok: boolean; testo: string } | null>(null);

  async function carica() {
    if (admin) richieste = (await api.GET('/api/v1/nodes/enrollments')).data!.items;
    nodi = (await api.GET('/api/v1/nodes')).data!.items;
  }

  async function prova(azione: () => Promise<unknown>, ok: string) {
    try {
      await azione();
      esito = { ok: true, testo: ok };
      await carica();
      if (scelto) await apri(scelto.id);
    } catch (e) {
      esito = { ok: false, testo: (e as Error).message };
    }
  }

  // --- abbinamento ---
  let codici = $state<Record<string, string>>({});
  const iniziale = {
    name: 'Nuovo nodo',
    uplink: { type: 'mqtt' },
    modules: { eink: { enabled: true, page: 'status', refresh_s: 1800 } },
  };
  let bozze = $state<Record<string, Record<string, unknown>>>({});

  const approva = (claim: string) =>
    prova(
      () =>
        api.POST('/api/v1/nodes/enrollments/{claim_id}/approve', {
          params: { path: { claim_id: claim } },
          body: { ...((bozze[claim] ?? iniziale) as S<'ApproveIn'>), code: codici[claim] ?? '' },
        }),
      'Nodo abbinato',
    );
  const rifiuta = (claim: string) =>
    prova(
      () => api.POST('/api/v1/nodes/enrollments/{claim_id}/reject', { params: { path: { claim_id: claim } } }),
      'Richiesta rifiutata',
    );

  // --- nodo scelto ---
  let config = $state<Record<string, unknown>>({});

  async function apri(id: string) {
    scelto = (await api.GET('/api/v1/nodes/{node_id}', { params: { path: { node_id: id } } })).data!;
    config = $state.snapshot(scelto.desired_config ?? {}) as Record<string, unknown>;
    delete config.rev;
    revisioni = (
      await api.GET('/api/v1/nodes/{node_id}/config/revisions', {
        params: { path: { node_id: id }, query: { limit: 10 } },
      })
    ).data!.items;
  }

  const salvaConfig = (id: string) =>
    prova(
      () =>
        api.PUT('/api/v1/nodes/{node_id}/config', {
          params: { path: { node_id: id } },
          body: config as S<'NodeConfigBody'>,
        }),
      'Configurazione inviata: resta "in attesa" finché il nodo non la conferma',
    );

  let paginaEink = $state<'normal' | 'status' | 'debug' | 'pairing' | 'error'>('debug');
  const cambiaEink = (id: string) =>
    prova(
      () => api.POST('/api/v1/nodes/{node_id}/eink', { params: { path: { node_id: id } }, body: { page: paginaEink } }),
      'Pagina e-ink cambiata',
    );

  const comandoNodo = (id: string, name: S<'NodeCommandIn'>['name'], args: Record<string, unknown> = {}) =>
    prova(
      () => api.POST('/api/v1/nodes/{node_id}/commands', { params: { path: { node_id: id } }, body: { name, args } }),
      `Comando ${name} inviato`,
    );

  // --- elenco e dettaglio ---
  // A destra si vede il nodo scelto, oppure la richiesta di abbinamento scelta;
  // senza scelta, la prima richiesta in attesa.
  let idRichiesta = $state<string | null>(null);
  const richiesta = $derived(
    richieste.find((r) => r.claim_id === idRichiesta) ?? (scelto || idRichiesta ? undefined : richieste[0]),
  );

  const scegliNodo = (id: string) => {
    idRichiesta = null;
    apri(id)
      .then(mostraDettaglio)
      .catch((e) => (esito = { ok: false, testo: e.message }));
  };
  const scegliRichiesta = (claim: string) => {
    scelto = null;
    idRichiesta = claim;
    void mostraDettaglio();
  };

  const ora = (t: string) => new Date(t).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });
  const quando = (t: string | null | undefined) => (t ? new Date(t).toLocaleString('it-IT', { dateStyle: 'short', timeStyle: 'short' }) : '—');
  const collegamento = (n: S<'NodeOut'>) => (n.uplink === 'lora' ? `LoRa via ${n.gateway ?? 'gateway'}` : 'WiFi');
  const statoConfig: Record<string, string> = { pending: 'In attesa', applied: 'Applicata', rejected: 'Rifiutata' };
  const durata = (s: number | null | undefined) => {
    if (!s) return '—';
    const minuti = Math.round(s / 60);
    if (minuti < 60) return `${minuti} min`;
    const ore = Math.floor(minuti / 60);
    return ore < 48 ? `${ore} h ${minuti % 60} min` : `${Math.floor(ore / 24)} giorni`;
  };
  const togli = (id: string) =>
    confirm('Togliere il nodo? Dovrà essere abbinato di nuovo.') &&
    prova(async () => {
      await api.DELETE('/api/v1/nodes/{node_id}', { params: { path: { node_id: id } } });
      scelto = null;
    }, 'Nodo tolto');

  $effect(() => {
    const aggiorna = () => carica().catch((e) => (esito = { ok: false, testo: e.message }));
    aggiorna();
    const t = setInterval(aggiorna, 5000);
    return () => clearInterval(t);
  });
</script>

{#snippet editor(valore: Oggetto, cambia: (v: Oggetto) => void)}
  {#each blocchiConfig as b (b.titolo)}
    <div class="blocco modulo-piatto">
      <div class="blocco-titolo"><Icon name={b.icona} size={22} /><strong>{b.titolo}</strong></div>
      <ModuloSchema
        schema={b.schema}
        valore={leggi(valore, b.percorso)}
        onchange={(v) => cambia(scrivi(valore, b.percorso, v))}
      />
    </div>
  {/each}
{/snippet}

<h1>Nodi</h1>
<Esito {esito} />

<div class="due-colonne">
  <aside class="colonna">
    {#each nodi as n (n.id)}
      <button class="voce" class:scelta={scelto?.id === n.id} aria-current={scelto?.id === n.id} onclick={() => scegliNodo(n.id)}>
        <strong>{n.name}</strong>
        <span>
          <span class="punto" class:acceso={n.online}></span>{n.online ? 'In linea' : 'Non in linea'} · {collegamento(n)}
        </span>
      </button>
    {:else}
      <p class="nota">Nessun nodo abbinato.</p>
    {/each}

    {#if admin}
      <h2>Da abbinare</h2>
      {#each richieste as r (r.claim_id)}
        <button
          class="voce"
          class:scelta={richiesta?.claim_id === r.claim_id}
          aria-current={richiesta?.claim_id === r.claim_id}
          onclick={() => scegliRichiesta(r.claim_id)}
        >
          <strong>{r.hardware}</strong>
          <span>Versione {r.version} · scade alle {ora(r.expires_at)}</span>
        </button>
      {:else}
        <p class="nota">Nessuna richiesta. Un nodo nuovo, acceso in casa, compare qui e mostra un codice sul suo e-ink.</p>
      {/each}
    {/if}
  </aside>

  {#if admin && richiesta}
    {@const r = richiesta}
    <form
      class="scheda"
      onsubmit={(e) => {
        e.preventDefault();
        approva(r.claim_id);
      }}
    >
      <div class="testa-scheda">
        <span class="icona-tonda"><Icon name="radio" size={22} /></span>
        <h2>Nodo trovato</h2>
      </div>
      <p class="nota">
        {r.hardware} · versione {r.version} · la richiesta scade alle {ora(r.expires_at)}
      </p>

      <h2 class="sezione">Codice</h2>
      <p class="nota">Le 6 cifre che il nodo mostra sul suo e-ink.</p>
      <label class="campo codice">
        Codice
        <input
          inputmode="numeric"
          maxlength="6"
          autocomplete="off"
          placeholder="000000"
          bind:value={codici[r.claim_id]}
        />
      </label>

      <h2 class="sezione">Configurazione iniziale</h2>
      <p class="nota">Nome, collegamento e sensori da attivare. Si possono cambiare anche dopo.</p>
      {@render editor(bozze[r.claim_id] ?? iniziale, (v) => (bozze[r.claim_id] = v))}

      <div class="azioni piede">
        <button type="button" class="pericolo" onclick={() => rifiuta(r.claim_id)}>Rifiuta</button>
        <button class="primario" type="submit" disabled={(codici[r.claim_id] ?? '').length !== 6}>
          <Icon name="check" size={18} />Abbina
        </button>
      </div>
    </form>
  {:else if scelto}
    {@const n = scelto}
    <section class="scheda">
      <div class="testa-scheda">
        <h2 class="titolo">{n.name}</h2>
        <span class="etichetta" class:accesa={n.online}>
          <span class="punto" class:acceso={n.online}></span>{n.online ? 'In linea' : 'Non in linea'}
        </span>
      </div>
      <p class="nota">{n.hardware} · versione {n.version ?? '—'}</p>

      <div class="valori">
        <div class="valore">
          <span><Icon name={n.uplink === 'lora' ? 'radio' : 'wifi'} size={20} />Collegamento</span>
          <strong>{collegamento(n)}</strong>
          <small>IP {n.ip ?? 'solo LoRa'}</small>
        </div>
        <div class="valore">
          <span><Icon name="radio" size={20} />Segnale</span>
          <strong>{n.rssi ?? '—'} dBm</strong>
          <small>{n.snr != null ? `SNR ${n.snr} dB` : ' '}</small>
        </div>
        <div class="valore">
          <span><Icon name="clock" size={20} />Acceso da</span>
          <strong>{durata(n.uptime_s)}</strong>
          <small>Ultimo contatto {quando(n.last_seen)}</small>
        </div>
        <div class="valore">
          <span><Icon name="settings" size={20} />Configurazione</span>
          <strong>{statoConfig[n.config_status] ?? n.config_status}</strong>
          <small>Revisione {n.applied_rev ?? '—'} di {n.desired_rev}</small>
        </div>
      </div>
      {#if n.last_error}<p class="errore">Ultimo errore: {n.last_error}</p>{/if}
      {#if n.config_error}<p class="errore">Configurazione rifiutata dal nodo: {n.config_error}</p>{/if}

      {#if admin}
        <h2 class="sezione">Configurazione</h2>
        <p class="nota">Resta "in attesa" finché il nodo non la conferma.</p>
        <form
          onsubmit={(e) => {
            e.preventDefault();
            salvaConfig(n.id);
          }}
        >
          {@render editor(config, (v) => (config = v))}
          <div class="azioni piede">
            <button class="primario" type="submit"><Icon name="check" size={18} />Invia la configurazione</button>
          </div>
        </form>

        <h2 class="sezione">Comandi</h2>
        <p class="nota">Il nodo li esegue al prossimo contatto.</p>
        <fieldset class="scelte">
          <legend>Pagina da mostrare sull'e-ink</legend>
          {#each pagine as p (p.id)}
            <button aria-pressed={paginaEink === p.id} onclick={() => (paginaEink = p.id)}>{p.nome}</button>
          {/each}
        </fieldset>
        <div class="azioni">
          <button onclick={() => cambiaEink(n.id)}>Mostra sull'e-ink</button>
          <button onclick={() => comandoNodo(n.id, 'eink_refresh')}>Aggiorna l'e-ink</button>
        </div>
        <div class="azioni comandi">
          <button onclick={() => comandoNodo(n.id, 'read_now')}><Icon name="climate" size={18} />Leggi i sensori adesso</button>
          {#if n.uplink === 'lora'}
            <button onclick={() => comandoNodo(n.id, 'wifi_window', { minutes: 15 })}>
              <Icon name="wifi" size={18} />Accendi il WiFi per 15 minuti
            </button>
          {/if}
          <button onclick={() => comandoNodo(n.id, 'reboot')}><Icon name="repeat" size={18} />Riavvia</button>
        </div>
      {/if}

      <h2 class="sezione">Revisioni</h2>
      <p class="nota">Le ultime configurazioni inviate al nodo.</p>
      <table>
        <thead><tr><th>Rev</th><th>Stato</th><th>Creata</th><th>Errore</th></tr></thead>
        <tbody>
          {#each revisioni as r (r.rev)}
            <tr>
              <td>{r.rev}</td>
              <td>{statoConfig[r.status] ?? r.status}</td>
              <td>{quando(r.created_at)}</td>
              <td>{r.error ?? ''}</td>
            </tr>
          {:else}
            <tr><td colspan="4" class="nota">Nessuna revisione.</td></tr>
          {/each}
        </tbody>
      </table>

      {#if admin}
        <div class="azioni piede">
          <button class="pericolo" onclick={() => togli(n.id)}>Togli il nodo</button>
        </div>
      {/if}
    </section>
  {:else}
    <section class="scheda vuoto">
      <span class="icona-tonda"><Icon name="radio" size={26} /></span>
      {#if nodi.length}
        <p class="nota">Scegli un nodo per vedere segnale, configurazione e comandi.</p>
      {:else}
        <h2>Nessun nodo in casa</h2>
        <p class="nota">Accendi un nodo nuovo vicino all'hub: compare in "Da abbinare" con un codice sul suo e-ink.</p>
      {/if}
    </section>
  {/if}
</div>

<style>
  /* i quattro valori del nodo, due per riga */
  .valori {
    grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));
  }
  .codice input {
    max-width: 220px;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: 0.3em;
  }
  .comandi {
    margin-top: 10px;
  }
</style>
