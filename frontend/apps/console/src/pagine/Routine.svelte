<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import { Icon, type NomeIcona } from '@luma/ui';
  import Avviso from '../componenti/Avviso.svelte';
  import ModuloSchema, { type Schema } from '../componenti/ModuloSchema.svelte';

  const gruppi = [
    { key: 'triggers', titolo: 'Se', nota: 'Basta uno di questi eventi.', aggiungi: 'evento' },
    { key: 'conditions', titolo: 'Solo se', nota: 'Facoltative: devono essere vere tutte.', aggiungi: 'condizione' },
    { key: 'actions', titolo: 'Allora', nota: 'Le azioni, una dopo l’altra.', aggiungi: 'azione' },
  ] as const;
  type Gruppo = (typeof gruppi)[number]['key'];
  type Blocco = { type: string; params: Record<string, unknown> };
  const GIORNI = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'];
  const GESTI = ['pollice in su', 'pollice in giù', 'mano aperta', 'pugno', 'indice in su', 'segno di vittoria', 'segno “ti amo”'];
  const icone: Record<string, NomeIcona> = {
    sensor_value: 'climate',
    device_state: 'check',
    motion: 'motion',
    camera_detection: 'camera',
    gesture: 'camera',
    time: 'clock',
    time_range: 'clock',
    sun: 'sun',
    calendar_event: 'calendar',
    waste: 'recycle',
    telegram_message: 'chat',
    telegram: 'chat',
    device_unreachable: 'wifi',
    presence: 'motion',
    device_command: 'light',
    notify: 'bell',
    music: 'music',
    record: 'camera',
    wait: 'clock',
    node_command: 'radio',
  };
  const esiti: Record<string, string> = {
    done: 'eseguita',
    failed: 'non riuscita',
    skipped: 'condizioni non soddisfatte',
    test: 'prova',
  };

  let elenco = $state<S<'RoutineOut'>[]>([]),
    obiettivi = $state<S<'GoalOut'>[]>([]);
  let tipi = $state<S<'BlocksOut'>>({ triggers: [], conditions: [], actions: [] });
  let dispositivi = $state<S<'DeviceOut'>[]>([]),
    nodi = $state<S<'NodeOut'>[]>([]),
    capacita = $state<S<'CapabilityOut'>[]>([]),
    bot = $state<S<'ConnectorOut'>[]>([]);
  let motore = $state(false),
    prova = $state<S<'TestOut'>>(),
    cronologia = $state<S<'RunOut'>[]>();
  let id = $state(''),
    nome = $state(''),
    attiva = $state(true),
    pausa = $state(60),
    margine = $state<number>();
  let obiettivo = $state<string | null>(null);
  /** gruppo di cui è aperto il catalogo dei blocchi da aggiungere */
  let catalogo = $state<Gruppo | null>(null);
  let blocchi = $state<Record<Gruppo, Blocco[]>>({ triggers: [], conditions: [], actions: [] });
  const params = $derived({ path: { routine_id: id } });
  const { stato, esegui } = operazione(carica);

  async function carica() {
    elenco = (await api.GET('/api/v1/routines')).data!.items;
    motore = (await api.GET('/api/v1/routines/engine')).data!.available;
    obiettivi = (await api.GET('/api/v1/routines/goals')).data!;
    tipi = (await api.GET('/api/v1/routines/blocks')).data!;
    dispositivi = (await api.GET('/api/v1/devices')).data!.items;
    nodi = (await api.GET('/api/v1/nodes')).data!.items;
    capacita = (await api.GET('/api/v1/capabilities')).data!;
    bot = (await api.GET('/api/v1/connectors')).data!.items.filter((c) => c.type === 'telegram');
  }
  // chat collegate a un bot Telegram, dallo stato in diretta
  const chatDi = (id: string) =>
    ((diretta.valore?.connectors[id]?.data as { chats?: Array<{ id: number; name: string }> } | undefined)?.chats ?? []);
  // Gli schemi dei blocchi non sanno cosa c'è in casa: qui si aggiungono gli elenchi.
  function adatta(nome: string, schema: Schema, oggetto: Record<string, unknown>): Schema {
    const scelto = dispositivi.find((d) => d.id === oggetto.device_id);
    const tra = (valori: string[], nomi: string[]) => ({ ...schema, type: 'string', enum: valori, nomi });
    if (nome === 'device_id')
      return tra(
        dispositivi.map((d) => d.id),
        dispositivi.map((d) => d.name),
      );
    if (nome === 'node_id')
      return tra(
        nodi.map((n) => n.id),
        nodi.map((n) => n.name),
      );
    if (nome === 'connector_id')
      return tra(
        bot.map((c) => c.id),
        bot.map((c) => c.name),
      );
    if (nome === 'chat_id') {
      const chats = (oggetto.connector_id ? [oggetto.connector_id as string] : bot.map((c) => c.id)).flatMap(chatDi);
      const uniche = [...new Map(chats.map((c) => [c.id, c])).values()];
      return { ...schema, enum: uniche.map((c) => c.id), nomi: uniche.map((c) => c.name) };
    }
    if (nome === 'object') return { ...schema, pulsanti: true, nomi: ['persona', 'mano qualsiasi', ...GESTI] };
    if (nome === 'gesture') return { ...schema, pulsanti: true, nomi: GESTI };
    if (nome === 'camera_id') {
      const telecamere = dispositivi.filter((d) => d.capabilities.includes('camera'));
      return tra(
        telecamere.map((d) => d.id),
        telecamere.map((d) => d.name),
      );
    }
    if (nome === 'days')
      return {
        ...schema,
        pulsanti: true,
        description: 'Nessuno scelto: ogni giorno.',
        items: { type: 'integer', enum: [0, 1, 2, 3, 4, 5, 6], nomi: GIORNI },
      };
    if (nome === 'capability') {
      const ammesse = capacita.filter(
        (c) => (!schema.enum || schema.enum.includes(c.name)) && (!scelto || scelto.capabilities.includes(c.name)),
      );
      return tra(
        ammesse.map((c) => c.name),
        ammesse.map((c) => c.label),
      );
    }
    if (nome === 'op') return { ...schema, pulsanti: true, nomi: ['sotto la soglia', 'sopra la soglia'] };
    if (nome === 'event') return { ...schema, pulsanti: true, nomi: ['alba', 'tramonto'] };
    if (nome === 'action') return { ...schema, pulsanti: true, nomi: ['riprendi', 'metti in pausa'] };
    if (nome === 'value' && !schema.type) {
      const c = capacita.find((x) => x.name === (oggetto.capability ?? 'switch'));
      const animazioni = scelto?.options?.effects;
      if (c?.name === 'effect' && Array.isArray(animazioni)) return { type: 'string', title: 'Valore', enum: animazioni };
      if (c?.value_type === 'boolean')
        return { title: 'Valore', default: schema.default, enum: [true, false], nomi: ['acceso', 'spento'] };
      if (c && ['integer', 'number', 'string'].includes(c.value_type))
        return { type: c.value_type, minimum: c.minimum ?? undefined, maximum: c.maximum ?? undefined };
    }
    return schema;
  }
  const schemaDi = (g: Gruppo, tipo: string) => tipi[g].find((t) => t.type === tipo)?.params_schema as Schema | undefined;
  const nomeDi = (g: Gruppo, tipo: string) => tipi[g].find((t) => t.type === tipo)?.name ?? tipo;
  // "Movimento · Orario" per l'elenco delle routine
  const riassunto = (r: S<'RoutineOut'>) => r.definition.triggers.map((b) => nomeDi('triggers', b.type)).join(' · ');
  function aggiungi(g: Gruppo, tipo: string) {
    blocchi[g].push({ type: tipo, params: {} });
    catalogo = null;
  }
  function apri(r?: S<'RoutineOut'>) {
    prova = cronologia = undefined;
    catalogo = null;
    id = r?.id ?? '';
    nome = r?.name ?? '';
    attiva = r?.enabled ?? true;
    pausa = r?.definition.options?.cooldown_s ?? 60;
    margine = r?.definition.options?.hysteresis ?? undefined;
    obiettivo = r?.definition.goal ?? null;
    riempi(r?.definition);
  }
  function riempi(d?: Partial<Pick<S<'RoutineDefinition'>, Gruppo>> | null) {
    for (const { key } of gruppi) blocchi[key] = (d?.[key] ?? []).map((b) => ({ type: b.type, params: b.params ?? {} }));
  }
  async function daObiettivo(g: S<'GoalOut'>) {
    const params = { path: { goal_id: g.id } };
    const bozza = (await api.POST('/api/v1/routines/goals/{goal_id}/draft', { params })).data!;
    apri();
    nome = bozza.name;
    obiettivo = g.id;
    riempi(bozza.definition);
  }
  async function salva() {
    const definition = {
      ...$state.snapshot(blocchi),
      goal: obiettivo,
      options: { cooldown_s: pausa, hysteresis: margine ?? null },
    };
    const body = { name: nome.trim(), enabled: attiva, definition };
    const r = id
      ? await api.PATCH('/api/v1/routines/{routine_id}', { params, body })
      : await api.POST('/api/v1/routines', { body });
    apri(r.data);
    await carica();
  }
  async function elimina() {
    await api.DELETE('/api/v1/routines/{routine_id}', { params });
    apri();
    await carica();
  }
</script>

<h1>Routine</h1>
<Avviso {stato} />
{#if !motore}<p class="nota">Motore non disponibile. Puoi salvare le routine, ma non verranno eseguite.</p>{/if}
<fieldset class="moduli pagina" disabled={stato.occupato}>
  <aside>
    {#each elenco as r (r.id)}
      <button
        class="voce"
        class:scelta={id === r.id}
        onclick={() =>
          esegui(async () =>
            apri((await api.GET('/api/v1/routines/{routine_id}', { params: { path: { routine_id: r.id } } })).data),
          )}
      >
        <strong>{r.name}</strong>
        <span>{r.enabled ? riassunto(r) : 'Disattivata'}</span>
      </button>
    {/each}
    <button class="tratteggio" class:scelta={!id} onclick={() => apri()}><Icon name="plus" size={20} />Nuova routine</button>
    {#if obiettivi.length}
      <h2>Da un obiettivo</h2>
      {#each obiettivi as g (g.id)}
        <button class="voce" disabled={!!g.missing.length} onclick={() => esegui(() => daObiettivo(g))}>
          <strong>{g.name}</strong>
          <span>{g.missing.length ? `Serve ${g.missing.join(' e ')}.` : g.description}</span>
        </button>
      {/each}
    {/if}
  </aside>

  <section class="scheda editor">
    <div class="testa">
      <input class="nome" aria-label="Nome routine" placeholder="Nome della routine" bind:value={nome} />
      <label class="attiva"><input type="checkbox" bind:checked={attiva} />Attiva</label>
    </div>

    {#each gruppi as g (g.key)}
      <div class="gruppo">
        <h2>{g.titolo}</h2>
        <p class="nota">{g.nota}</p>
        {#each blocchi[g.key] as b, i (b)}
          <div class="blocco">
            <div class="titolo">
              <Icon name={icone[b.type] ?? 'routine'} size={22} />
              <strong>{nomeDi(g.key, b.type)}</strong>
              <button class="togli" aria-label="Togli {nomeDi(g.key, b.type)}" onclick={() => blocchi[g.key].splice(i, 1)}>
                Togli
              </button>
            </div>
            {#if schemaDi(g.key, b.type)}
              <ModuloSchema
                schema={schemaDi(g.key, b.type)!}
                valore={b.params}
                {adatta}
                onchange={(v) => (b.params = v as Record<string, unknown>)}
              />
            {/if}
          </div>
        {/each}
        {#if catalogo === g.key}
          <div class="catalogo" role="group" aria-label="Scegli {g.aggiungi === 'azione' ? 'l’azione' : `l’${g.aggiungi}`}">
            {#each tipi[g.key] as t (t.type)}
              <button onclick={() => aggiungi(g.key, t.type)}><Icon name={icone[t.type] ?? 'routine'} size={20} />{t.name}</button>
            {/each}
            <button class="annulla" onclick={() => (catalogo = null)}>Annulla</button>
          </div>
        {:else}
          <button class="tratteggio" disabled={!tipi[g.key].length} onclick={() => (catalogo = g.key)}>
            <Icon name="plus" size={20} />Aggiungi {g.aggiungi}
          </button>
        {/if}
      </div>
    {/each}

    <details>
      <summary>Opzioni</summary>
      <div class="azioni">
        <label>Pausa minima (s)<input type="number" min="0" max="86400" bind:value={pausa} /></label>
        <label>Margine della soglia<input type="number" min="0" step="any" bind:value={margine} /></label>
      </div>
      <p class="nota">La pausa evita che la routine riparta subito. Il margine evita che una misura vicina alla soglia la faccia scattare a ripetizione.</p>
    </details>

    <div class="azioni piede">
      {#if id}
        <button class="pericolo" onclick={() => confirm('Eliminare la routine?') && esegui(elimina)}>Elimina routine</button>
        <button
          onclick={() =>
            esegui(async () => {
              cronologia = (await api.GET('/api/v1/routines/{routine_id}/runs', { params })).data;
            })}
        >
          Cronologia
        </button>
        <button
          disabled={!motore}
          onclick={() =>
            confirm('Eseguire subito le azioni della versione salvata?') &&
            esegui(async () => {
              prova = (await api.POST('/api/v1/routines/{routine_id}/test', { params })).data;
            })}
        >
          <Icon name="play" size={18} />Prova
        </button>
      {/if}
      <button
        class="primario"
        disabled={!nome.trim() || !blocchi.triggers.length || !blocchi.actions.length}
        onclick={() => esegui(salva, 'Routine salvata.')}
      >
        <Icon name="check" size={18} />Salva routine
      </button>
    </div>
    {#if prova}
      <h2>Esito della prova</h2>
      {#each prova.conditions as c}<p>Condizione {c.type}: {c.met ? 'vera' : 'falsa'}</p>{/each}
      {#each prova.actions as a}<p class:errore={a.status === 'failed'}>{a.type}: {esiti[String(a.status)]} {a.detail ?? ''}</p>{/each}
    {/if}
    {#if cronologia}
      <h2>Cronologia</h2>
      <table>
        <tbody>
          {#each cronologia as r (r.id)}
            <tr>
              <td>{new Date(r.ts).toLocaleString('it')}</td>
              <td>{esiti[r.status]}</td>
              <td>{r.actions.filter((a) => a.status === 'failed').map((a) => a.detail ?? a.type).join(', ')}</td>
            </tr>
          {:else}<tr><td>La routine non è ancora partita.</td></tr>{/each}
        </tbody>
      </table>
    {/if}
  </section>
</fieldset>

<style>
  .pagina {
    display: grid;
    grid-template-columns: minmax(220px, 300px) minmax(0, 1fr);
    gap: var(--luma-gap);
    align-items: start;
  }
  @media (max-width: 760px) {
    .pagina {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  aside {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  aside h2 {
    margin: 14px 0 0;
  }
  .voce {
    display: flex;
    flex-direction: column;
    align-items: start;
    gap: 2px;
    text-align: left;
    padding: 14px 18px;
    border-radius: 18px;
    background: var(--luma-surface);
  }
  .voce span {
    font-size: 13px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .voce.scelta {
    background: var(--luma-alpha-accent-18);
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .tratteggio {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 14px 18px;
    border-radius: 18px;
    background: none;
    border: 2px dashed var(--luma-alpha-text-14);
  }
  .tratteggio.scelta {
    border-color: var(--luma-accent);
  }
  .testa {
    display: flex;
    align-items: center;
    gap: 16px;
    margin-bottom: 8px;
  }
  .nome {
    flex: 1;
    font-size: 24px;
    font-weight: 800;
    border-color: transparent;
    background: none;
    padding-inline: 0;
  }
  .nome:focus {
    border-color: var(--luma-alpha-text-14);
    padding-inline: 10px;
  }
  .attiva {
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 600;
  }
  .gruppo {
    margin-top: 22px;
  }
  .gruppo h2 {
    margin: 0;
    color: var(--luma-accent-light);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .gruppo > .nota {
    margin: 2px 0 10px;
  }
  .blocco {
    padding: 14px 16px 4px;
    margin-bottom: 10px;
    border-radius: 18px;
    background: var(--luma-alpha-text-8);
  }
  .titolo {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
    color: var(--luma-accent-light);
  }
  .titolo strong {
    flex: 1;
    color: var(--luma-text);
  }
  .togli {
    background: none;
    color: var(--luma-alpha-text-60);
    font-weight: 500;
  }
  /* i campi del blocco affiancati, senza la cornice del modulo esterno */
  .blocco > :global(fieldset) {
    border: 0;
    padding: 0;
    margin: 0;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(220px, 100%), 1fr));
    column-gap: 14px;
    align-items: start;
  }
  .blocco > :global(fieldset > .scelte),
  .blocco > :global(fieldset > fieldset) {
    grid-column: 1 / -1;
    margin-bottom: 12px;
  }
  .catalogo {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(240px, 100%), 1fr));
    gap: 8px;
    padding: 12px;
    border-radius: 18px;
    border: 2px dashed var(--luma-accent);
  }
  .catalogo button {
    display: flex;
    align-items: center;
    gap: 10px;
    text-align: left;
    font-weight: 500;
  }
  .catalogo :global(.icona) {
    flex: none;
    color: var(--luma-accent-light);
  }
  .catalogo .annulla {
    background: none;
    justify-content: center;
  }
  details {
    margin-top: 22px;
  }
  summary {
    cursor: pointer;
    font-weight: 600;
  }
  .piede {
    justify-content: end;
    margin-top: 22px;
  }
  .piede button {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .piede .pericolo {
    margin-right: auto;
  }
</style>
