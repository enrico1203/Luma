<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import ModuloSchema, { type Schema } from '../componenti/ModuloSchema.svelte';

  const gruppi = [
    { key: 'triggers', titolo: 'Se', aggiungi: 'evento' },
    { key: 'conditions', titolo: 'Condizioni', aggiungi: 'condizione' },
    { key: 'actions', titolo: 'Allora', aggiungi: 'azione' },
  ] as const;
  type Gruppo = (typeof gruppi)[number]['key'];
  type Blocco = { type: string; params: Record<string, unknown> };
  const GIORNI = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'];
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
    if (nome === 'object')
      return {
        ...schema,
        nomi: ['persona', 'mano qualsiasi', 'pollice in su', 'pollice in giù', 'mano aperta', 'pugno', 'indice in su', 'segno di vittoria', 'segno “ti amo”'],
      };
    if (nome === 'camera_id') {
      const telecamere = dispositivi.filter((d) => d.capabilities.includes('camera'));
      return tra(
        telecamere.map((d) => d.id),
        telecamere.map((d) => d.name),
      );
    }
    if (nome === 'days') return { ...schema, items: { type: 'integer', enum: [0, 1, 2, 3, 4, 5, 6], nomi: GIORNI } };
    if (nome === 'capability') {
      const ammesse = capacita.filter(
        (c) => (!schema.enum || schema.enum.includes(c.name)) && (!scelto || scelto.capabilities.includes(c.name)),
      );
      return tra(
        ammesse.map((c) => c.name),
        ammesse.map((c) => c.label),
      );
    }
    if (nome === 'op') return { ...schema, nomi: ['sotto la soglia', 'sopra la soglia'] };
    if (nome === 'event') return { ...schema, nomi: ['alba', 'tramonto'] };
    if (nome === 'action') return { ...schema, nomi: ['riprendi', 'metti in pausa'] };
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
  function apri(r?: S<'RoutineOut'>) {
    prova = cronologia = undefined;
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
<fieldset class="moduli" disabled={stato.occupato}>
  {#if !motore}<p>Motore non disponibile. Puoi salvare le routine, ma non verranno eseguite.</p>{/if}
  <section class="scheda">
    <div class="azioni">
      {#each elenco as r}
        <button
          class:primario={id === r.id}
          onclick={() =>
            esegui(async () =>
              apri((await api.GET('/api/v1/routines/{routine_id}', { params: { path: { routine_id: r.id } } })).data),
            )}
        >
          {r.name}{r.enabled ? '' : ' · disattivata'}
        </button>
      {/each}
      <button onclick={() => apri()}>Nuova routine</button>
    </div>
    <details>
      <summary>Obiettivi</summary>
      {#each obiettivi as g}
        <div class="azioni">
          <button disabled={!!g.missing.length} onclick={() => esegui(() => daObiettivo(g))}>{g.name}</button>
          <span>{g.missing.length ? `Serve ${g.missing.join(' e ')}.` : g.description}</span>
        </div>
      {:else}<p>Non ci sono obiettivi disponibili.</p>{/each}
    </details>
  </section>
  <section class="scheda">
    <label class="campo">Nome routine<input bind:value={nome} /></label>
    <div class="azioni">
      <label><input type="checkbox" bind:checked={attiva} />Attiva</label>
      <label>Pausa minima (s)<input type="number" min="0" max="86400" bind:value={pausa} /></label>
      <label>Margine della soglia<input type="number" min="0" step="any" bind:value={margine} /></label>
    </div>
    <div class="blocchi">
      {#each gruppi as g}
        <div>
          <h2>{g.titolo}</h2>
          {#each blocchi[g.key] as b, i}
            <div class="blocco">
              <label class="campo">
                Tipo<select bind:value={b.type} onchange={() => (b.params = {})}>
                  {#each tipi[g.key] as t}<option value={t.type}>{t.name}</option>{/each}
                </select>
              </label>
              {#if schemaDi(g.key, b.type)}
                <ModuloSchema
                  schema={schemaDi(g.key, b.type)!}
                  valore={b.params}
                  {adatta}
                  onchange={(v) => (b.params = v as Record<string, unknown>)}
                />
              {/if}
              <button onclick={() => blocchi[g.key].splice(i, 1)}>Togli</button>
            </div>
          {/each}
          <button disabled={!tipi[g.key].length} onclick={() => blocchi[g.key].push({ type: tipi[g.key][0].type, params: {} })}>
            Aggiungi {g.aggiungi}
          </button>
        </div>
      {/each}
    </div>
    <div class="azioni">
      <button
        class="primario"
        disabled={!nome.trim() || !blocchi.triggers.length || !blocchi.actions.length}
        onclick={() => esegui(salva, 'Routine salvata.')}
      >
        Salva routine
      </button>
      {#if id}
        <button
          disabled={!motore}
          onclick={() =>
            confirm('Eseguire subito le azioni della versione salvata?') &&
            esegui(async () => {
              prova = (await api.POST('/api/v1/routines/{routine_id}/test', { params })).data;
            })}
        >
          Prova
        </button>
        <button
          onclick={() =>
            esegui(async () => {
              cronologia = (await api.GET('/api/v1/routines/{routine_id}/runs', { params })).data;
            })}
        >
          Cronologia
        </button>
        <button class="pericolo" onclick={() => confirm('Eliminare la routine?') && esegui(elimina)}>
          Elimina routine
        </button>
      {/if}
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
  .blocchi {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr));
    gap: var(--luma-gap);
    margin: 20px 0;
  }
  .blocchi > div {
    min-width: 0;
  }
  .blocco {
    padding: 12px;
    margin-bottom: 12px;
    border-radius: 12px;
    background: var(--luma-alpha-text-8);
  }
</style>
