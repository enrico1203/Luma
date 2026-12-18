<script lang="ts">
  // Calendario dell'hub: eventi locali e dei calendari collegati (Google, Microsoft, iCal).
  // Si collega un calendario esterno dalla pagina Connettori.
  import type { S } from '@luma/api-client';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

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
  // gli eventi cambiano anche dal display o dai calendari collegati
  $effect(() => {
    void diretta.valore?.calendar?.events;
    void esegui(carica);
  });

  const nome = (id: string) => calendari.find((c) => c.id === id)?.name ?? id;
  const giorno = (d: string) => new Date(d).toLocaleDateString('it', { weekday: 'short', day: 'numeric', month: 'short' });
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
<p>
  Calendari: {calendari.map((c) => `${c.name}${c.writable ? '' : ' (solo lettura)'}`).join(', ')}. Google e Microsoft si
  collegano dalla pagina <a href="#/connettori">Connettori</a>; si possono avere tutti e due insieme.
</p>
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <h2>{corrente ? 'Modifica evento' : 'Nuovo evento'}</h2>
    <div class="azioni">
      <input placeholder="Titolo" aria-label="Titolo" maxlength="200" bind:value={titolo} />
      <input placeholder="Luogo" aria-label="Luogo" maxlength="200" bind:value={luogo} />
    </div>
    <div class="azioni">
      <label><input type="checkbox" bind:checked={tuttoIlGiorno} onchange={cambiaTipo} /> Tutto il giorno</label>
      <label>Dal <input type={tuttoIlGiorno ? 'date' : 'datetime-local'} bind:value={inizio} /></label>
      <label>al <input type={tuttoIlGiorno ? 'date' : 'datetime-local'} bind:value={fine} /></label>
    </div>
    <div class="azioni">
      <input placeholder="Note" aria-label="Note" maxlength="2000" bind:value={note} />
      {#if !corrente}
        <label>
          Calendario
          <select bind:value={calendario}>
            {#each calendari.filter((c) => c.writable) as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
          </select>
        </label>
      {:else}
        <span>Calendario: {nome(corrente.calendar)}</span>
      {/if}
    </div>
    <div class="azioni">
      <button class="primario" disabled={!titolo.trim() || !inizio || (!tuttoIlGiorno && !fine)} onclick={salva}>
        {corrente ? 'Salva le modifiche' : 'Crea evento'}
      </button>
      {#if corrente}<button onclick={nuovo}>Annulla</button>{/if}
    </div>
  </section>
  <section class="scheda">
    <h2>Prossimi eventi</h2>
    {#each daOggi as e (`${e.calendar}:${e.id}`)}
      <div class="azioni">
        <strong>{giorno(e.start)}</strong>
        {orario(e)} · {e.title}{e.location ? ` · ${e.location}` : ''} <small>({nome(e.calendar)})</small>
        {#if e.editable}
          <button onclick={() => apri(e)}>Modifica</button>
          <button class="pericolo" onclick={() => elimina(e)}>Elimina</button>
        {/if}
      </div>
    {:else}
      <p>Nessun evento in programma.</p>
    {/each}
  </section>
</fieldset>
