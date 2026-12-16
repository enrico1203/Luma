<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

  let liste = $state<S<'ListOut'>[]>([]);
  let lista = $state('');
  let voci = $state<S<'ItemOut'>[]>([]);
  let nome = $state(''),
    testo = $state(''),
    spesa = $state(false);
  let promemoria = $state<S<'ReminderOut'>[]>([]);
  let ricorda = $state(''),
    quando = $state('');
  let sveglie = $state<S<'AlarmOut'>[]>([]);
  let suona = $state<S<'RingingOut'>['ringing']>(null);
  $effect(() => {
    const attiva = diretta.valore?.alarms?.ringing;
    if (attiva !== undefined) suona = attiva;
  });
  let id = $state(''),
    ora = $state(''),
    titolo = $state(''),
    giorni = $state<number[]>([]);
  const { stato, esegui } = operazione(carica);

  async function carica() {
    await Promise.all([leggiListe(), leggiSveglie(), leggiPromemoria()]);
  }
  async function leggiListe() {
    liste = (await api.GET('/api/v1/lists')).data!.items;
    if (!liste.some((l) => l.id === lista)) lista = liste[0]?.id ?? '';
    voci = lista
      ? (await api.GET('/api/v1/lists/{list_id}/items', { params: { path: { list_id: lista } } })).data!.items
      : [];
  }
  function modifica(azione: () => Promise<unknown>, aggiorna = leggiListe) {
    return esegui(async () => {
      await azione();
      await aggiorna();
    });
  }
  async function nuova() {
    lista = (await api.POST('/api/v1/lists', { body: { name: nome.trim(), kind: spesa ? 'shopping' : 'todo' } })).data!
      .id;
    nome = '';
  }
  function spunta(v: S<'ItemOut'>) {
    v.done = !v.done;
    esegui(async () => {
      try {
        await api.PATCH('/api/v1/lists/{list_id}/items/{item_id}', {
          params: { path: { list_id: v.list_id, item_id: v.id } },
          body: { done: v.done },
        });
      } catch (e) {
        v.done = !v.done;
        throw e;
      }
      await leggiListe();
    });
  }
  async function aggiungi() {
    await api.POST('/api/v1/lists/{list_id}/items', {
      params: { path: { list_id: lista } },
      body: { text: testo.trim() },
    });
    testo = '';
  }
  async function leggiPromemoria() {
    promemoria = (await api.GET('/api/v1/reminders', { params: { query: { include_done: true } } })).data!.items;
  }
  async function creaPromemoria() {
    await api.POST('/api/v1/reminders', {
      body: { text: ricorda.trim(), due_at: quando ? new Date(quando).toISOString() : null },
    });
    ricorda = quando = '';
  }
  async function leggiSveglie() {
    sveglie = (await api.GET('/api/v1/alarms')).data!.items;
    suona = (await api.GET('/api/v1/alarms/ringing')).data!.ringing;
  }
  function apri(s?: S<'AlarmOut'>) {
    id = s?.id ?? '';
    titolo = s?.label ?? '';
    ora = s?.time ?? '';
    giorni = s?.days ?? [];
  }
  async function salva() {
    const body = { time: ora, label: titolo, days: giorni };
    if (id) await api.PATCH('/api/v1/alarms/{alarm_id}', { params: { path: { alarm_id: id } }, body });
    else await api.POST('/api/v1/alarms', { body });
    apri();
  }
</script>

<h1>Liste e sveglie</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <h2>Liste</h2>
    <div class="azioni">
      <input aria-label="Nome lista" placeholder="Nome lista" bind:value={nome} />
      <label><input type="checkbox" bind:checked={spesa} />Spesa</label>
      <button disabled={!nome.trim()} onclick={() => modifica(nuova)}>Crea lista</button>
    </div>
    <div class="azioni">
      {#each liste as l}
        <button
          class:primario={l.id === lista}
          onclick={() =>
            esegui(async () => {
              lista = l.id;
              testo = '';
              await leggiListe();
            })}
        >
          {l.name} · {l.open_items}
        </button>
      {/each}
    </div>
    {#each liste.filter((l) => l.id === lista) as l}
      {@const params = { path: { list_id: l.id } }}
      <div class="azioni">
        <button
          onclick={() => {
            const name = prompt('Nome lista', l.name)?.trim();
            if (name) modifica(() => api.PATCH('/api/v1/lists/{list_id}', { params, body: { name } }));
          }}
        >
          Rinomina
        </button>
        <button
          class="pericolo"
          onclick={() =>
            confirm('Eliminare la lista e tutte le voci?') &&
            modifica(() => api.DELETE('/api/v1/lists/{list_id}', { params }))}
        >
          Elimina lista
        </button>
      </div>
      {#each voci as v}
        {@const voce = { path: { list_id: l.id, item_id: v.id } }}
        <div class="azioni">
          <label>
            <input type="checkbox" checked={v.done} disabled={stato.occupato} onchange={() => spunta(v)} />{v.text}
          </label>
          <button
            onclick={() => modifica(() => api.DELETE('/api/v1/lists/{list_id}/items/{item_id}', { params: voce }))}
          >
            Togli
          </button>
        </div>
      {/each}
      <div class="azioni">
        <input aria-label="Nuova voce" placeholder="Nuova voce" bind:value={testo} /><button
          class="primario"
          disabled={!testo.trim()}
          onclick={() => modifica(aggiungi)}
        >
          Aggiungi voce
        </button>
      </div>
    {/each}
  </section>
  <section class="scheda">
    <h2>Promemoria</h2>
    {#each promemoria as p}
      {@const params = { path: { reminder_id: p.id } }}
      <div class="azioni">
        {p.text}
        {p.due_at ? new Date(p.due_at).toLocaleString('it') : ''}
        <button
          onclick={() =>
            modifica(
              () => api.PATCH('/api/v1/reminders/{reminder_id}', { params, body: { done: !p.done } }),
              leggiPromemoria,
            )}
        >
          {p.done ? 'Riapri' : 'Fatto'}
        </button>
        <button
          onclick={() => modifica(() => api.DELETE('/api/v1/reminders/{reminder_id}', { params }), leggiPromemoria)}
        >
          Elimina
        </button>
      </div>
    {/each}
    <div class="azioni">
      <input placeholder="Ricordami di…" aria-label="Testo promemoria" bind:value={ricorda} /><input
        aria-label="Scadenza"
        type="datetime-local"
        bind:value={quando}
      />
      <button disabled={!ricorda.trim()} onclick={() => modifica(creaPromemoria, leggiPromemoria)}>
        Crea promemoria
      </button>
    </div>
  </section>
  <section class="scheda">
    <h2>Sveglie</h2>
    <button onclick={() => esegui(leggiSveglie)}>Aggiorna sveglie</button>
    {#if suona}
      <div class="azioni" role="alert">
        La sveglia sta suonando
        <button
          onclick={() =>
            modifica(() => api.POST('/api/v1/alarms/ringing/snooze', { body: { minutes: 5 } }), leggiSveglie)}
        >
          Rinvia di 5 minuti
        </button>
        <button onclick={() => modifica(() => api.POST('/api/v1/alarms/ringing/dismiss'), leggiSveglie)}>Ferma</button>
      </div>
    {/if}
    {#each sveglie as s}
      {@const params = { path: { alarm_id: s.id } }}
      <div class="azioni">
        <strong>{s.time} {s.label}</strong>
        <button
          onclick={() =>
            modifica(
              () => api.PATCH('/api/v1/alarms/{alarm_id}', { params, body: { enabled: !s.enabled } }),
              leggiSveglie,
            )}
        >
          {s.enabled ? 'Disattiva' : 'Attiva'}
        </button>
        <button
          onclick={() => esegui(async () => apri((await api.GET('/api/v1/alarms/{alarm_id}', { params })).data!))}
        >
          Modifica
        </button>
        <button onclick={() => modifica(() => api.POST('/api/v1/alarms/{alarm_id}/test', { params }), leggiSveglie)}>
          Prova
        </button>
        <button
          onclick={() =>
            confirm('Eliminare la sveglia?') &&
            modifica(async () => {
              await api.DELETE('/api/v1/alarms/{alarm_id}', { params });
              if (id === s.id) apri();
            }, leggiSveglie)}
        >
          Elimina
        </button>
      </div>
    {/each}
    <div class="azioni">
      <input type="time" aria-label="Orario" bind:value={ora} /><input
        placeholder="Etichetta"
        aria-label="Etichetta"
        bind:value={titolo}
      />
    </div>
    <div class="azioni">
      {#each ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'] as g, i}
        <label><input type="checkbox" value={i} bind:group={giorni} />{g}</label>
      {/each}
    </div>
    {#if !giorni.length}<p class="nota">Suonerà una volta sola.</p>{/if}
    <button class="primario" disabled={!ora} onclick={() => modifica(salva, leggiSveglie)}>
      {id ? 'Salva modifiche' : 'Crea sveglia'}
    </button>
    {#if id}<button onclick={() => apri()}>Annulla</button>{/if}
  </section>
</fieldset>
