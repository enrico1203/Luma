<script lang="ts">
  // Calendario dell'hub: eventi locali e dei calendari collegati (Google, Microsoft, iCal).
  // Si collega un calendario esterno dalla pagina Connettori.
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import { Icon } from '@luma/ui';
  import { untrack } from 'svelte';

  type Evento = S<'CalendarEventOut'>;
  let calendari = $state<S<'CalendarOut'>[]>([]);
  let eventi = $state<Evento[]>([]);
  let corrente = $state<Evento | null>(null);
  let titolo = $state(''),
    luogo = $state(''),
    note = $state(''),
    inizio = $state(''),
    fine = $state(''),
    tuttoIlGiorno = $state(false),
    calendario = $state('local');
  const { stato, esegui } = operazione(carica);

  async function carica() {
    const r = (await api.GET('/api/v1/calendar/events')).data!;
    calendari = r.calendars;
    eventi = r.items;
  }
  // gli eventi cambiano anche dal display o dai calendari collegati;
  // untrack: senza, l'effetto seguirebbe anche lo stato di esegui e ricaricherebbe all'infinito
  $effect(() => {
    void diretta.valore?.calendar?.events;
    untrack(() => esegui(carica));
  });

  const nome = (id: string) => calendari.find((c) => c.id === id)?.name ?? id;
  const orario = (e: Evento) =>
    e.all_day
      ? 'tutto il giorno'
      : `${new Date(e.start).toLocaleTimeString('it', { hour: '2-digit', minute: '2-digit' })}–${new Date(e.end).toLocaleTimeString('it', { hour: '2-digit', minute: '2-digit' })}`;
  // valore per <input type="datetime-local"> o "date", nell'ora locale
  const locale = (d: Date, soloData: boolean) => {
    const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString();
    return soloData ? z.slice(0, 10) : z.slice(0, 16);
  };
  const daOggi = $derived(eventi.filter((e) => new Date(e.end).getTime() >= Date.now() - 86400000));
  // gli eventi divisi per giorno di inizio, in ordine
  const perGiorno = $derived.by(() => {
    const gruppi = new Map<string, Evento[]>();
    for (const e of [...daOggi].sort((a, b) => a.start.localeCompare(b.start))) {
      const chiave = new Date(e.start).toDateString();
      gruppi.set(chiave, [...(gruppi.get(chiave) ?? []), e]);
    }
    return [...gruppi.values()];
  });
  function titoloGiorno(d: string) {
    const oggi = new Date();
    oggi.setHours(0, 0, 0, 0);
    const giorni = Math.round((new Date(d).setHours(0, 0, 0, 0) - oggi.getTime()) / 86400000);
    if (giorni === 0) return 'Oggi';
    if (giorni === 1) return 'Domani';
    if (giorni === -1) return 'Ieri';
    return new Date(d).toLocaleDateString('it', { weekday: 'long', day: 'numeric', month: 'long' });
  }
  const dettaglio = (e: Evento) => [orario(e), e.location, nome(e.calendar)].filter(Boolean).join(' · ');
  const scrivibili = $derived(calendari.filter((c) => c.writable));
  function scegliTipo(giorno: boolean) {
    tuttoIlGiorno = giorno;
    cambiaTipo();
  }

  function nuovo() {
    corrente = null;
    titolo = luogo = note = '';
    tuttoIlGiorno = false;
    calendario = 'local';
    const a = new Date();
    a.setMinutes(0, 0, 0);
    a.setHours(a.getHours() + 1);
    inizio = locale(a, false);
    fine = locale(new Date(a.getTime() + 3600000), false);
  }
  function apri(e: Evento) {
    corrente = e;
    titolo = e.title;
    luogo = e.location ?? '';
    note = e.notes ?? '';
    tuttoIlGiorno = e.all_day ?? false;
    calendario = e.calendar;
    const a = new Date(e.start);
    const b = new Date(e.end);
    // per i giorni interi il modulo mostra l'ultimo giorno compreso
    inizio = locale(a, tuttoIlGiorno);
    fine = locale(tuttoIlGiorno ? new Date(b.getTime() - 86400000) : b, tuttoIlGiorno);
    void mostraDettaglio();
  }
  function cambiaTipo() {
    inizio = inizio ? locale(new Date(inizio), tuttoIlGiorno) : '';
    fine = fine ? locale(new Date(fine), tuttoIlGiorno) : '';
  }
  function periodo() {
    if (!tuttoIlGiorno) return { start: new Date(inizio).toISOString(), end: new Date(fine).toISOString() };
    const [a, b] = [inizio, fine || inizio].map((v) => {
      const [y, m, d] = v.split('-').map(Number);
      return new Date(y, m - 1, d);
    });
    return { start: a.toISOString(), end: new Date(b.getFullYear(), b.getMonth(), b.getDate() + 1).toISOString() };
  }
  function salva() {
    esegui(async () => {
      const campi = { title: titolo.trim(), location: luogo.trim() || null, notes: note.trim() || null, all_day: tuttoIlGiorno, ...periodo() };
      if (corrente)
        await api.PATCH('/api/v1/calendar/{calendar_id}/events/{event_id}', {
          params: { path: { calendar_id: corrente.calendar, event_id: corrente.id } },
          body: campi,
        });
      else await api.POST('/api/v1/calendar/events', { body: { ...campi, calendar: calendario } });
      nuovo();
      await carica();
    });
  }
  function elimina(e: Evento) {
    if (!confirm('Eliminare l’evento?')) return;
    esegui(async () => {
      await api.DELETE('/api/v1/calendar/{calendar_id}/events/{event_id}', {
        params: { path: { calendar_id: e.calendar, event_id: e.id } },
      });
      if (corrente?.id === e.id) nuovo();
      await carica();
    });
  }
  nuovo();
</script>

<h1>Calendario</h1>
<Avviso {stato} />
<fieldset class="moduli due-colonne" disabled={stato.occupato}>
  <aside class="colonna">
    <button
      class="tratteggio"
      class:scelta={!corrente}
      onclick={() => {
        nuovo();
        void mostraDettaglio();
      }}
    >
      <Icon name="plus" size={20} />Nuovo evento
    </button>
    {#each perGiorno as gruppo (gruppo[0].start)}
      <h2 class="sezione">{titoloGiorno(gruppo[0].start)}</h2>
      {#each gruppo as e (`${e.calendar}:${e.id}`)}
        {#if e.editable}
          <button
            class="voce"
            class:scelta={corrente?.id === e.id && corrente.calendar === e.calendar}
            aria-current={corrente?.id === e.id && corrente.calendar === e.calendar}
            onclick={() => apri(e)}
          >
            <strong>{e.title}</strong>
            <span>{dettaglio(e)}</span>
          </button>
        {:else}
          <div class="voce">
            <strong>{e.title}</strong>
            <span>{dettaglio(e)} · solo lettura</span>
          </div>
        {/if}
      {/each}
    {:else}
      <p class="nota">Nessun evento in programma.</p>
    {/each}
    <h2>Calendari</h2>
    <p class="nota calendari">
      {calendari.map((c) => `${c.name}${c.writable ? '' : ' (solo lettura)'}`).join(', ')}.
      Google e Microsoft si collegano dalla pagina <a href="#/connettori">Connettori</a>; si possono avere tutti e due insieme.
    </p>
  </aside>

  <section class="scheda">
    <input class="nome" placeholder="Titolo dell’evento" aria-label="Titolo" maxlength="200" bind:value={titolo} />

    <h2 class="sezione">Quando</h2>
    <p class="nota">{tuttoIlGiorno ? 'Il primo e l’ultimo giorno, compresi.' : 'Inizio e fine.'}</p>
    <div class="scelte" role="group" aria-label="Durata">
      <button aria-pressed={!tuttoIlGiorno} onclick={() => scegliTipo(false)}><Icon name="clock" size={18} />Con orario</button>
      <button aria-pressed={tuttoIlGiorno} onclick={() => scegliTipo(true)}><Icon name="calendar" size={18} />Tutto il giorno</button>
    </div>
    <div class="griglia-campi">
      <label class="campo">Dal<input type={tuttoIlGiorno ? 'date' : 'datetime-local'} bind:value={inizio} /></label>
      <label class="campo">Al<input type={tuttoIlGiorno ? 'date' : 'datetime-local'} bind:value={fine} /></label>
    </div>

    <h2 class="sezione">Dettagli</h2>
    <p class="nota">Facoltativi.</p>
    <div class="griglia-campi">
      <label class="campo">Luogo<input maxlength="200" bind:value={luogo} /></label>
      <label class="campo">Note<input maxlength="2000" bind:value={note} /></label>
    </div>

    <h2 class="sezione">Calendario</h2>
    {#if !corrente}
      <p class="nota">Dove salvare l’evento.</p>
      <div class="scelte" role="group" aria-label="Calendario">
        {#each scrivibili as c (c.id)}
          <button aria-pressed={calendario === c.id} onclick={() => (calendario = c.id)}>{c.name}</button>
        {/each}
      </div>
    {:else}
      <p class="nota">L’evento resta in {nome(corrente.calendar)}.</p>
    {/if}

    <div class="azioni piede">
      {#if corrente}
        {@const e = corrente}
        <button class="pericolo" onclick={() => elimina(e)}>Elimina evento</button>
        <button onclick={nuovo}>Annulla</button>
      {/if}
      <button class="primario" disabled={!titolo.trim() || !inizio || (!tuttoIlGiorno && !fine)} onclick={salva}>
        <Icon name="check" size={18} />{corrente ? 'Salva le modifiche' : 'Crea evento'}
      </button>
    </div>
  </section>
</fieldset>

<style>
  .nome {
    margin-bottom: 8px;
  }
  .colonna > h2.sezione {
    margin: 8px 0 0;
    font-size: 14px;
  }
  .calendari {
    margin: 0;
  }
  .calendari a {
    color: var(--luma-accent-light);
    font-weight: 600;
  }
</style>
