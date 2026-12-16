<script lang="ts">
  // Nodi: richieste di abbinamento, elenco, configurazione a revisioni,
  // pagina e-ink, comandi, diagnostica (piano, sezione 10).
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import Esito from '../componenti/Esito.svelte';
  import ModuloSchema, { type Schema } from '../componenti/ModuloSchema.svelte';
  import schemaNodo from '../../../../../contracts/schemas/node-config.schema.json';

  // La revisione la assegna l'hub: nel modulo non compare.
  const { rev: _rev, ...campiConfig } = schemaNodo.properties;
  const schemaConfig: Schema = { type: 'object', properties: campiConfig as Record<string, Schema> };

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
    modules: { eink: { enabled: true, page: 'normal' } },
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

  let paginaEink = $state<'normal' | 'debug' | 'pairing' | 'error'>('debug');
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

<h1>Nodi</h1>
<Esito {esito} />

{#if admin}
  <section class="scheda">
    <h2>Richieste di abbinamento</h2>
    {#each richieste as r (r.claim_id)}
      <form
        class="richiesta"
        onsubmit={(e) => {
          e.preventDefault();
          approva(r.claim_id);
        }}
      >
        <p>
          <strong>{r.hardware}</strong> · versione {r.version} · scade alle {new Date(r.expires_at).toLocaleTimeString(
            'it-IT',
          )}
        </p>
        <label class="campo">
          Codice mostrato sull'e-ink del nodo<input inputmode="numeric" maxlength="6" bind:value={codici[r.claim_id]} />
        </label>
        <ModuloSchema
          schema={schemaConfig}
          valore={bozze[r.claim_id] ?? iniziale}
          onchange={(v) => (bozze[r.claim_id] = v as Record<string, unknown>)}
        />
        <div class="azioni">
          <button class="primario" type="submit" disabled={(codici[r.claim_id] ?? '').length !== 6}> Abbina </button>
          <button type="button" class="pericolo" onclick={() => rifiuta(r.claim_id)}>Rifiuta</button>
        </div>
      </form>
    {:else}
      <p class="nota">
        Nessuna richiesta. Un nodo nuovo, acceso in casa, compare qui e mostra un codice sul suo e-ink.
      </p>
    {/each}
  </section>
{/if}
<section class="scheda">
  <h2>Nodi abbinati</h2>
  <table>
    <thead><tr><th>Nome</th><th>Uplink</th><th>In linea</th><th>Configurazione</th><th>Ultimo contatto</th></tr></thead>
    <tbody>
      {#each nodi as n (n.id)}
        <tr>
          <td>
            <button onclick={() => apri(n.id).catch((e) => (esito = { ok: false, testo: e.message }))}>{n.name}</button>
          </td>
          <td>{n.uplink}{n.gateway ? ` via ${n.gateway}` : ''}</td>
          <td>{n.online ? 'sì' : 'no'}</td>
          <td>
            {n.config_status === 'pending' ? 'In attesa' : n.config_status === 'applied' ? 'Applicata' : 'Rifiutata'} (rev
            {n.applied_rev ?? '—'} di {n.desired_rev})
          </td>
          <td>{n.last_seen ? new Date(n.last_seen).toLocaleString('it-IT') : '—'}</td>
        </tr>
      {:else}
        <tr><td colspan="5" class="nota">Nessun nodo abbinato.</td></tr>
      {/each}
    </tbody>
  </table>
</section>

{#if scelto}
  {@const n = scelto}
  <section class="scheda">
    <h2>{n.name}</h2>
    <p class="nota">
      {n.hardware} · versione {n.version ?? '—'} · IP {n.ip ?? 'solo LoRa'} · segnale {n.rssi ?? '—'} dBm · acceso da
      {n.uptime_s ? Math.round(n.uptime_s / 60) : '—'} minuti{n.last_error ? ` · ultimo errore: ${n.last_error}` : ''}
    </p>
    {#if n.config_error}<p class="errore">Configurazione rifiutata dal nodo: {n.config_error}</p>{/if}

    {#if admin}
      <h2>Configurazione</h2>
      <form
        onsubmit={(e) => {
          e.preventDefault();
          salvaConfig(n.id);
        }}
      >
        <ModuloSchema schema={schemaConfig} valore={config} onchange={(v) => (config = v as Record<string, unknown>)} />
        <button class="primario" type="submit">Invia la configurazione</button>
      </form>

      <h2>E-ink e comandi</h2>
      <div class="azioni">
        <select bind:value={paginaEink}>
          <option value="normal">Normale</option><option value="debug">Debug</option>
          <option value="pairing">Abbinamento</option><option value="error">Errore</option>
        </select>
        <button onclick={() => cambiaEink(n.id)}>Mostra sull'e-ink</button>
        <button onclick={() => comandoNodo(n.id, 'read_now')}>Leggi i sensori adesso</button>
        <button onclick={() => comandoNodo(n.id, 'eink_refresh')}>Aggiorna l'e-ink</button>
        {#if n.uplink === 'lora'}
          <button onclick={() => comandoNodo(n.id, 'wifi_window', { minutes: 15 })}>
            Accendi il WiFi per 15 minuti
          </button>
        {/if}
        <button onclick={() => comandoNodo(n.id, 'reboot')}>Riavvia</button>
        <button class="pericolo" onclick={() => togli(n.id)}>Togli il nodo</button>
      </div>
    {/if}
    <h2>Revisioni</h2>
    <table>
      <thead><tr><th>Rev</th><th>Stato</th><th>Creata</th><th>Errore</th></tr></thead>
      <tbody>
        {#each revisioni as r (r.rev)}
          <tr>
            <td>{r.rev}</td><td>{r.status}</td><td>
              {r.created_at ? new Date(r.created_at).toLocaleString('it-IT') : '—'}
            </td><td>{r.error ?? ''}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>
{/if}

<style>
  .richiesta {
    border-bottom: 1px solid var(--luma-alpha-text-8);
    padding-bottom: 12px;
    margin-bottom: 12px;
  }
  h2 {
    margin-top: 16px;
  }
</style>
