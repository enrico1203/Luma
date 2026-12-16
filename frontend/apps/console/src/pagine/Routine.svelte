<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  const gruppi = [
    {
      key: 'triggers',
      titolo: 'Se',
      tipi: {
        sensor_value: 'Sensore',
        motion: 'Movimento',
        time: 'Orario',
        sun: 'Alba o tramonto',
        calendar_event: 'Calendario',
        telegram_message: 'Telegram',
        device_unreachable: 'Dispositivo irraggiungibile',
        device_state: 'Stato dispositivo',
      },
    },
    {
      key: 'conditions',
      titolo: 'Condizioni',
      tipi: {
        time_range: 'Fascia oraria',
        device_state: 'Stato dispositivo',
        presence: 'Presenza',
        sensor_value: 'Sensore',
      },
    },
    {
      key: 'actions',
      titolo: 'Allora',
      tipi: {
        device_command: 'Comando',
        notify: 'Notifica',
        telegram: 'Telegram',
        music: 'Musica',
        record: 'Registra',
        wait: 'Attendi',
        node_command: 'Comando nodo',
      },
    },
  ] as const;
  type Gruppo = (typeof gruppi)[number]['key'];
  type Blocco = { type: string; testo: string };
  let elenco = $state<S<'RoutineOut'>[]>([]),
    obiettivi = $state<S<'GoalOut'>[]>([]);
  let motore = $state(false),
    risultato = $state<unknown>();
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
  }
  function apri(r?: S<'RoutineOut'>) {
    risultato = undefined;
    id = r?.id ?? '';
    nome = r?.name ?? '';
    attiva = r?.enabled ?? true;
    pausa = r?.definition.options?.cooldown_s ?? 60;
    margine = r?.definition.options?.hysteresis ?? undefined;
    obiettivo = r?.definition.goal ?? null;
    for (const { key } of gruppi)
      blocchi[key] = (r?.definition[key] ?? []).map((b) => ({
        type: b.type,
        testo: JSON.stringify(b.params ?? {}, null, 2),
      }));
  }
  function leggi(k: Gruppo) {
    return blocchi[k].map((b) => {
      const params = JSON.parse(b.testo);
      if (!params || typeof params !== 'object' || Array.isArray(params))
        throw Error('Ogni blocco richiede un oggetto JSON.');
      return { type: b.type, params };
    });
  }
  async function salva() {
    const definition = {
      triggers: leggi('triggers'),
      conditions: leggi('conditions'),
      actions: leggi('actions'),
      goal: obiettivo,
      options: { cooldown_s: pausa, hysteresis: margine },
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
      {#each obiettivi as g}<p>{g.name} · {g.description}</p>
        {#if g.missing.length}Manca {g.missing.join(', ')}{/if}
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
            <label class="campo">
              Tipo<select bind:value={b.type}>
                {#each Object.entries(g.tipi) as [k, v]}<option value={k}>{v}</option>{/each}
                {#if !(b.type in g.tipi)}<option value={b.type}>{b.type}</option>{/if}
              </select>
            </label>
            <label class="campo">Parametri (JSON)<textarea bind:value={b.testo}></textarea></label>
            <button onclick={() => blocchi[g.key].splice(i, 1)}>Togli</button>
          {/each}
          <button onclick={() => blocchi[g.key].push({ type: Object.keys(g.tipi)[0], testo: '{}' })}>
            Aggiungi {g.key === 'actions' ? 'azione' : g.key === 'conditions' ? 'condizione' : 'evento'}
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
              risultato = (await api.POST('/api/v1/routines/{routine_id}/test', { params })).data;
            })}
        >
          Prova
        </button>
        <button
          onclick={() =>
            esegui(async () => {
              risultato = (await api.GET('/api/v1/routines/{routine_id}/runs', { params })).data;
            })}
        >
          Cronologia
        </button>
        <button class="pericolo" onclick={() => confirm('Eliminare la routine?') && esegui(elimina)}>
          Elimina routine
        </button>
      {/if}
    </div>
    {#if risultato}<pre>{JSON.stringify(risultato, null, 2)}</pre>{/if}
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
  .blocchi button {
    margin: 4px 0;
  }
</style>
