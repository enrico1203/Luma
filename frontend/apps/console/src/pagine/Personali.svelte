<script lang="ts">
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { Icon } from '@luma/ui';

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

  const GIORNI = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'];
  function quandoSuona(d: number[]) {
    const g = [...d].sort();
    if (!g.length) return 'Una volta';
    if (g.length === 7) return 'Ogni giorno';
    if (g.join() === '0,1,2,3,4') return 'Dal lunedì al venerdì';
    if (g.join() === '5,6') return 'Sabato e domenica';
    return g.map((i) => GIORNI[i]).join(', ');
  }
  function cambiaGiorno(i: number) {
    giorni = giorni.includes(i) ? giorni.filter((g) => g !== i) : [...giorni, i].sort();
  }
  const data = (d: string) =>
    new Date(d).toLocaleString('it', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
</script>

<h1>Liste e sveglie</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  {#if suona}
    <div class="fascia suona" role="alert">
      <Icon name="bell" size={24} />
      <strong class="testo">La sveglia sta suonando</strong>
      <button
        onclick={() =>
          modifica(() => api.POST('/api/v1/alarms/ringing/snooze', { body: { minutes: 5 } }), leggiSveglie)}
      >
        Rinvia di 5 minuti
      </button>
      <button class="primario" onclick={() => modifica(() => api.POST('/api/v1/alarms/ringing/dismiss'), leggiSveglie)}>
        Ferma
      </button>
    </div>
  {/if}

  <div class="affiancate">
    <div class="colonna">
      <section class="scheda">
        <h2>Liste</h2>
        {#if liste.length}
          <div class="scelte" role="group" aria-label="Liste">
            {#each liste as l (l.id)}
              <button
                aria-pressed={l.id === lista}
                onclick={() =>
                  esegui(async () => {
                    lista = l.id;
                    testo = '';
                    await leggiListe();
                  })}
              >
                {l.name} <span class="conta" aria-label="{l.open_items} da fare">{l.open_items}</span>
              </button>
            {/each}
          </div>
        {:else}
          <p class="nota">Nessuna lista. Creane una qui sotto.</p>
        {/if}

        {#each liste.filter((l) => l.id === lista) as l (l.id)}
          {@const params = { path: { list_id: l.id } }}
          <h2 class="sezione">{l.name}</h2>
          <p class="nota">
            {l.kind === 'shopping' ? 'Lista della spesa' : 'Cose da fare'} · {l.open_items ? `${l.open_items} da fare` : 'tutto fatto'}
          </p>
          {#each voci as v (v.id)}
            {@const voce = { path: { list_id: l.id, item_id: v.id } }}
            <div class="riga" class:fatta={v.done}>
              <label class="casella">
                <input type="checkbox" checked={v.done} disabled={stato.occupato} onchange={() => spunta(v)} />{v.text}
              </label>
              <button
                class="leggero"
                aria-label="Togli {v.text}"
                onclick={() => modifica(() => api.DELETE('/api/v1/lists/{list_id}/items/{item_id}', { params: voce }))}
              >
                Togli
              </button>
            </div>
          {:else}
            <p class="nota">La lista è vuota.</p>
          {/each}
          <form class="aggiungi" onsubmit={(e) => {
            e.preventDefault();
            if (testo.trim()) modifica(aggiungi);
          }}>
            <input aria-label="Nuova voce" placeholder="Nuova voce" bind:value={testo} />
            <button class="primario" disabled={!testo.trim()}><Icon name="plus" size={18} />Aggiungi voce</button>
          </form>
          <div class="azioni piede">
            <button
              class="pericolo"
              onclick={() =>
                confirm('Eliminare la lista e tutte le voci?') &&
                modifica(() => api.DELETE('/api/v1/lists/{list_id}', { params }))}
            >
              Elimina lista
            </button>
            <button
              onclick={() => {
                const name = prompt('Nome lista', l.name)?.trim();
                if (name) modifica(() => api.PATCH('/api/v1/lists/{list_id}', { params, body: { name } }));
              }}
            >
              Rinomina
            </button>
          </div>
        {/each}

        <div class="blocco nuova">
          <div class="blocco-titolo"><Icon name="plus" size={22} /><strong>Nuova lista</strong></div>
          <div class="aggiungi">
            <input aria-label="Nome lista" placeholder="Nome lista" bind:value={nome} />
            <div class="scelte" role="group" aria-label="Tipo di lista">
              <button aria-pressed={!spesa} onclick={() => (spesa = false)}>Da fare</button>
              <button aria-pressed={spesa} onclick={() => (spesa = true)}>Spesa</button>
            </div>
            <button disabled={!nome.trim()} onclick={() => modifica(nuova)}>Crea lista</button>
          </div>
        </div>
      </section>
      <section class="scheda">
        <h2>Promemoria</h2>
        {#each promemoria as p (p.id)}
          {@const params = { path: { reminder_id: p.id } }}
          <div class="riga" class:fatta={p.done}>
            <label class="casella">
              <input
                type="checkbox"
                checked={p.done}
                onchange={() =>
                  modifica(
                    () => api.PATCH('/api/v1/reminders/{reminder_id}', { params, body: { done: !p.done } }),
                    leggiPromemoria,
                  )}
              />
              <span>{p.text}{#if p.due_at}<small>{data(p.due_at)}</small>{/if}</span>
            </label>
            <button
              class="leggero pericolo"
              aria-label="Elimina {p.text}"
              onclick={() => modifica(() => api.DELETE('/api/v1/reminders/{reminder_id}', { params }), leggiPromemoria)}
            >
              Elimina
            </button>
          </div>
        {:else}
          <p class="nota">Nessun promemoria.</p>
        {/each}
        <h2 class="sezione">Nuovo promemoria</h2>
        <div class="griglia-campi">
          <label class="campo">Testo<input placeholder="Ricordami di…" aria-label="Testo promemoria" bind:value={ricorda} /></label>
          <label class="campo">Quando (facoltativo)<input aria-label="Scadenza" type="datetime-local" bind:value={quando} /></label>
        </div>
        <div class="azioni piede">
          <button class="primario" disabled={!ricorda.trim()} onclick={() => modifica(creaPromemoria, leggiPromemoria)}>
            <Icon name="check" size={18} />Crea promemoria
          </button>
        </div>
      </section>
    </div>

    <section class="scheda">
      <div class="testa-scheda">
        <h2>Sveglie</h2>
        <button class="leggero" onclick={() => esegui(leggiSveglie)}>Aggiorna sveglie</button>
      </div>
      {#each sveglie as s (s.id)}
        {@const params = { path: { alarm_id: s.id } }}
        <div class="sveglia" class:spenta={!s.enabled} class:scelta={id === s.id}>
          <div class="ora">
            <strong>{s.time}</strong>
            <span>{[s.label, quandoSuona(s.days)].filter(Boolean).join(' · ')}</span>
          </div>
          <label class="spunta">
            <input
              type="checkbox"
              aria-label="Attiva la sveglia delle {s.time}"
              checked={s.enabled}
              onchange={() =>
                modifica(
                  () => api.PATCH('/api/v1/alarms/{alarm_id}', { params, body: { enabled: !s.enabled } }),
                  leggiSveglie,
                )}
            />Attiva
          </label>
          <div class="comandi">
            <button
              class="leggero"
              onclick={() => esegui(async () => apri((await api.GET('/api/v1/alarms/{alarm_id}', { params })).data!))}
            >
              Modifica
            </button>
            <button
              class="leggero"
              onclick={() => modifica(() => api.POST('/api/v1/alarms/{alarm_id}/test', { params }), leggiSveglie)}
            >
              <Icon name="play" size={16} />Prova
            </button>
            <button
              class="leggero pericolo"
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
        </div>
      {:else}
        <p class="nota">Nessuna sveglia.</p>
      {/each}

      <h2 class="sezione">{id ? 'Modifica sveglia' : 'Nuova sveglia'}</h2>
      <p class="nota">{giorni.length ? 'Suonerà nei giorni scelti.' : 'Nessun giorno scelto: suonerà una volta sola.'}</p>
      <div class="griglia-campi">
        <label class="campo">Orario<input type="time" bind:value={ora} /></label>
        <label class="campo">Etichetta<input placeholder="Facoltativa" bind:value={titolo} /></label>
      </div>
      <div class="scelte" role="group" aria-label="Giorni">
        {#each GIORNI as g, i (g)}
          <button aria-pressed={giorni.includes(i)} onclick={() => cambiaGiorno(i)}>{g}</button>
        {/each}
      </div>
      <div class="azioni piede">
        {#if id}<button onclick={() => apri()}>Annulla</button>{/if}
        <button class="primario" disabled={!ora} onclick={() => modifica(salva, leggiSveglie)}>
          <Icon name="check" size={18} />{id ? 'Salva modifiche' : 'Crea sveglia'}
        </button>
      </div>
    </section>
  </div>
</fieldset>

<style>
  /* liste e promemoria a sinistra, sveglie a destra */
  .colonna {
    gap: var(--luma-gap);
  }
  .colonna > .scheda {
    margin: 0;
  }
  /* una voce di lista o un promemoria: casella, testo e comando a destra */
  .casella {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: var(--luma-tocco);
    font-weight: 500;
    cursor: pointer;
  }
  .casella input {
    flex: none;
  }
  .casella small {
    display: block;
    font-size: 12px;
    color: var(--luma-alpha-text-60);
  }
  .fatta .casella {
    color: var(--luma-alpha-text-50);
    text-decoration: line-through;
  }
  .aggiungi {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 12px;
  }
  .aggiungi > input {
    flex: 1 1 180px;
  }
  .aggiungi > .scelte {
    margin: 0;
  }
  .nuova {
    margin: 22px 0 0;
  }
  .nuova .aggiungi {
    margin: 0;
  }
  /* una sveglia: orario grande, interruttore e comandi */
  .sveglia {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 12px;
    padding: 12px 16px;
    margin-bottom: 10px;
    border-radius: 18px;
    background: var(--luma-alpha-text-8);
  }
  .sveglia.scelta {
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .ora {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .ora strong {
    font-size: 28px;
    font-weight: 800;
    line-height: 1.1;
  }
  .ora span {
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }
  .spenta .ora {
    opacity: 0.5;
  }
  .comandi {
    width: 100%;
    display: flex;
    flex-wrap: wrap;
    margin-left: -14px;
  }
  .suona > .testo {
    font-size: 18px;
  }
</style>
