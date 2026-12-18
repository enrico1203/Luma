<script lang="ts">
  // Calendario: il mese a sinistra, la giornata scelta a destra. Gli eventi sono
  // quelli del calendario dell'hub più quelli di Google, Microsoft e iCal, se collegati.
  // Si crea un evento con «Nuovo» e si modifica toccandolo.
  import { Campo, Foglio, Interruttore, Pulsante, SelettorePassi, SelettoreSegmenti, Tastiera } from '@luma/ui';
  import type { CalendarEvent, CalendarInfo } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { maiuscola, ora } from '../lib/formato';
  import { settimaneMese } from '../lib/widget';
  import { coloreCalendario, eventiDelGiorno, stessoGiorno } from '../lib/calendario';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  const oggi = $derived(orologio.adesso);
  let scelto = $state(new Date());
  let mese = $state({ anno: new Date().getFullYear(), mese: new Date().getMonth() });

  // tornando sulla schermata si riparte da oggi
  $effect(() => {
    if (!attiva) return;
    const d = new Date();
    scelto = d;
    mese = { anno: d.getFullYear(), mese: d.getMonth() };
  });

  const calendari = $derived<CalendarInfo[]>(luma.stato?.calendar?.calendars ?? []);
  const eventi = $derived<CalendarEvent[]>(luma.stato?.calendar?.events ?? []);
  const nomeCalendario = (id: string | undefined) => calendari.find((c) => c.id === (id ?? 'local'))?.name ?? '';
  const settimane = $derived(settimaneMese(mese.anno, mese.mese));
  const titoloMese = $derived(maiuscola(new Date(mese.anno, mese.mese, 1).toLocaleDateString('it-IT', { month: 'long', year: 'numeric' })));
  const delGiorno = $derived(eventiDelGiorno(eventi, scelto));

  // calendari con eventi in ciascun giorno del mese mostrato: un punto per calendario
  const punti = $derived.by(() => {
    const out = new Map<number, Set<string>>();
    for (let g = 1; g <= 31; g++) {
      const d = new Date(mese.anno, mese.mese, g);
      if (d.getMonth() !== mese.mese) break;
      const cal = new Set(eventiDelGiorno(eventi, d).map((e) => e.calendar ?? 'local'));
      if (cal.size) out.set(g, cal);
    }
    return out;
  });

  function spostaMese(delta: number) {
    const d = new Date(mese.anno, mese.mese + delta, 1);
    mese = { anno: d.getFullYear(), mese: d.getMonth() };
  }
  function vaiAOggi() {
    const d = new Date();
    scelto = d;
    mese = { anno: d.getFullYear(), mese: d.getMonth() };
  }

  const titoloGiorno = $derived(maiuscola(scelto.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' })));

  function orario(e: CalendarEvent): string {
    if (e.all_day) return 'Tutto il giorno';
    const inizio = new Date(e.start);
    const fine = new Date(e.end ?? e.start);
    if (!stessoGiorno(inizio, scelto)) return `Fino alle ${ora(fine)}`;
    return fine.getTime() > inizio.getTime() ? `${ora(inizio)}–${ora(fine)}` : ora(inizio);
  }

  // --- foglio dell'evento ---
  const scrivibili = $derived(calendari.filter((c) => c.writable));
  let aperto = $state(false);
  let modifica = $state<CalendarEvent | null>(null);
  let titolo = $state('');
  let luogo = $state('');
  let giorno = $state(new Date());
  let tuttoIlGiorno = $state(false);
  let inizioMin = $state(9 * 60);
  let durataMin = $state(60);
  let giorni = $state(1);
  let calendario = $state('local');
  let attesa = $state(false);
  let testo = $state<'titolo' | 'luogo' | null>(null);
  let bozzaTesto = $state('');

  function nuovo() {
    modifica = null;
    titolo = '';
    luogo = '';
    giorno = new Date(scelto);
    tuttoIlGiorno = false;
    const adesso = new Date();
    // la prossima ora piena, se il giorno è oggi
    inizioMin = stessoGiorno(scelto, adesso) ? Math.min(23 * 60, (adesso.getHours() + 1) * 60) : 9 * 60;
    durataMin = 60;
    giorni = 1;
    calendario = 'local';
    aperto = true;
    apriTesto('titolo');
  }

  function apri(e: CalendarEvent) {
    if (!e.editable) {
      luma.avviso(`Il calendario ${nomeCalendario(e.calendar)} si può solo leggere`);
      return;
    }
    const inizio = new Date(e.start);
    const fine = new Date(e.end ?? e.start);
    modifica = e;
    titolo = e.title;
    luogo = e.location ?? '';
    giorno = new Date(inizio.getFullYear(), inizio.getMonth(), inizio.getDate());
    tuttoIlGiorno = !!e.all_day;
    inizioMin = inizio.getHours() * 60 + inizio.getMinutes();
    durataMin = Math.max(15, Math.round((fine.getTime() - inizio.getTime()) / 60000));
    giorni = Math.max(1, Math.round((fine.getTime() - inizio.getTime()) / 86400000));
    calendario = e.calendar ?? 'local';
    aperto = true;
  }

  function apriTesto(campo: 'titolo' | 'luogo') {
    bozzaTesto = campo === 'titolo' ? titolo : luogo;
    testo = campo;
  }
  function confermaTesto() {
    if (testo === 'titolo') titolo = bozzaTesto.trim();
    else luogo = bozzaTesto.trim();
    testo = null;
  }

  function spostaGiorno(delta: number) {
    giorno = new Date(giorno.getFullYear(), giorno.getMonth(), giorno.getDate() + delta);
  }

  function periodo(): { start: string; end: string } {
    const base = new Date(giorno.getFullYear(), giorno.getMonth(), giorno.getDate());
    if (tuttoIlGiorno) {
      const fine = new Date(base.getFullYear(), base.getMonth(), base.getDate() + giorni);
      return { start: base.toISOString(), end: fine.toISOString() };
    }
    const inizio = new Date(base.getTime() + inizioMin * 60000);
    return { start: inizio.toISOString(), end: new Date(inizio.getTime() + durataMin * 60000).toISOString() };
  }

  async function salva() {
    if (!titolo.trim()) return apriTesto('titolo');
    attesa = true;
    const campi = { title: titolo.trim(), location: luogo || null, all_day: tuttoIlGiorno, ...periodo() };
    try {
      if (modifica) await luma.client.calendar.update(modifica.calendar ?? 'local', modifica.id, campi);
      else await luma.client.calendar.create({ ...campi, calendar: calendario });
      scelto = new Date(giorno);
      aperto = false;
    } catch {
      luma.avviso('Evento non salvato', 'errore');
    } finally {
      attesa = false;
    }
  }

  async function elimina() {
    if (!modifica) return;
    attesa = true;
    try {
      await luma.client.calendar.remove(modifica.calendar ?? 'local', modifica.id);
      aperto = false;
    } catch {
      luma.avviso('Evento non eliminato', 'errore');
    } finally {
      attesa = false;
    }
  }

  const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  const durata = (m: number) => (m < 60 ? `${m} min` : m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`);
  const iniziali = ['L', 'M', 'M', 'G', 'V', 'S', 'D'];
</script>

<section class="calendario" aria-hidden={!attiva} inert={!attiva}>
  <div class="mese">
    <div class="testa">
      <button class="freccia" aria-label="Mese precedente" onclick={() => spostaMese(-1)}><span class="chevron sx"></span></button>
      <h1 class="luma-titolo">{titoloMese}</h1>
      <button class="freccia" aria-label="Mese successivo" onclick={() => spostaMese(1)}><span class="chevron dx"></span></button>
    </div>
    <div class="griglia" style="--righe:{settimane.length}">
      {#each iniziali as g, i (i)}<span class="intestazione">{g}</span>{/each}
      {#each settimane.flat() as d, i (i)}
        {#if d}
          {@const data = new Date(mese.anno, mese.mese, d)}
          <button
            class="giorno"
            class:oggi={stessoGiorno(data, oggi)}
            class:scelto={stessoGiorno(data, scelto)}
            class:festivo={i % 7 === 6}
            aria-label={data.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' })}
            onclick={() => (scelto = data)}
          >
            <span class="num">{d}</span>
            <span class="punti">
              {#each [...(punti.get(d) ?? [])].slice(0, 3) as c (c)}
                <span class="punto" style="background:{coloreCalendario(calendari, c)}"></span>
              {/each}
            </span>
          </button>
        {:else}
          <span></span>
        {/if}
      {/each}
    </div>
    <div class="legenda">
      {#each calendari as c (c.id)}
        <span><span class="punto" style="background:{coloreCalendario(calendari, c.id)}"></span>{c.name}</span>
      {/each}
    </div>
  </div>

  <div class="giornata">
    <div class="testa">
      <h2>{titoloGiorno}</h2>
      <div class="azioni">
        {#if !stessoGiorno(scelto, oggi) || mese.mese !== oggi.getMonth()}
          <Pulsante onclick={vaiAOggi}>Oggi</Pulsante>
        {/if}
        <Pulsante variante="primario" icona="plus" onclick={nuovo}>Nuovo</Pulsante>
      </div>
    </div>
    {#if delGiorno.length}
      <ul>
        {#each delGiorno as e (`${e.calendar}:${e.id}`)}
          <li>
            <button class="evento" onclick={() => apri(e)}>
              <span class="barra" style="background:{coloreCalendario(calendari, e.calendar ?? 'local')}"></span>
              <span class="testo">
                <strong>{e.title}</strong>
                <span>{orario(e)}{e.location ? ` · ${e.location}` : ''}</span>
              </span>
              <span class="fonte">{nomeCalendario(e.calendar)}</span>
            </button>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="vuoto">Niente in programma.</p>
    {/if}
  </div>
</section>

<Foglio aperto={aperto && !testo} titolo={modifica ? 'Modifica evento' : 'Nuovo evento'} onchiudi={() => (aperto = false)} altezza={540}>
  {#snippet azioni()}
    {#if modifica}<Pulsante variante="pericolo" onclick={elimina} disabled={attesa}>Elimina</Pulsante>{/if}
    <Pulsante variante="primario" onclick={salva} {attesa} disabled={!titolo.trim()}>Salva</Pulsante>
  {/snippet}
  <div class="foglio-corpo">
    <div class="due">
      <Campo etichetta="Titolo" valore={titolo} segnaposto="Per esempio: dentista" onclick={() => apriTesto('titolo')} />
      <Campo etichetta="Luogo" valore={luogo} segnaposto="Facoltativo" onclick={() => apriTesto('luogo')} />
    </div>
    <div class="riga-giorno">
      <button class="freccia" aria-label="Giorno precedente" onclick={() => spostaGiorno(-1)}><span class="chevron sx"></span></button>
      <span>{maiuscola(giorno.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }))}</span>
      <button class="freccia" aria-label="Giorno successivo" onclick={() => spostaGiorno(1)}><span class="chevron dx"></span></button>
    </div>
    <div class="riga-scelta">
      <span>Tutto il giorno</span>
      <Interruttore label="Tutto il giorno" checked={tuttoIlGiorno} onchange={(v) => (tuttoIlGiorno = v)} />
    </div>
    {#if tuttoIlGiorno}
      <div class="etichettato">
        <span>Quanti giorni</span>
        <SelettorePassi label="Giorni" valore={giorni} min={1} max={30} onchange={(v) => (giorni = v)} formato={(v) => (v === 1 ? '1 giorno' : `${v} giorni`)} />
      </div>
    {:else}
      <div class="due">
        <div class="etichettato">
          <span>Inizio</span>
          <SelettorePassi label="Inizio" valore={inizioMin} min={0} max={23 * 60 + 45} passo={15} onchange={(v) => (inizioMin = v)} formato={hhmm} />
        </div>
        <div class="etichettato">
          <span>Durata</span>
          <SelettorePassi label="Durata" valore={durataMin} min={15} max={12 * 60} passo={15} onchange={(v) => (durataMin = v)} formato={durata} />
        </div>
      </div>
    {/if}
    {#if !modifica && scrivibili.length > 1}
      <SelettoreSegmenti label="Calendario" segmenti={scrivibili.map((c) => ({ id: c.id, label: c.name }))} valore={calendario} onchange={(v) => (calendario = v)} />
    {:else if modifica}
      <p class="nota">Calendario: {nomeCalendario(modifica.calendar)}</p>
    {/if}
  </div>
</Foglio>

<Foglio aperto={aperto && !!testo} titolo={testo === 'titolo' ? 'Titolo dell’evento' : 'Luogo'} onchiudi={() => (testo = null)} altezza={430}>
  <div class="foglio-corpo">
    <Campo etichetta={testo === 'titolo' ? 'Titolo' : 'Luogo'} valore={bozzaTesto} attivo />
    <Tastiera bind:valore={bozzaTesto} lunghezzaMax={200} invio="Fatto" invioAttivo={testo === 'luogo' || !!bozzaTesto.trim()} oninvio={confermaTesto} />
  </div>
</Foglio>

<style>
  .calendario {
    position: absolute;
    inset: 0;
    padding: 20px 32px 24px;
    display: grid;
    grid-template-columns: 400px 1fr;
    gap: 24px;
  }
  .mese,
  .giornata {
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .testa {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-height: 48px;
  }
  .mese .testa h1 {
    font-size: 24px;
  }
  .freccia {
    width: 48px;
    height: 48px;
    display: grid;
    place-items: center;
    border: 0;
    border-radius: 50%;
    background: var(--luma-surface);
    color: var(--luma-text);
  }
  /* freccia disegnata con due bordi: la ruota una trasformazione fissa */
  .chevron {
    width: 11px;
    height: 11px;
    border-top: 2.5px solid currentColor;
    border-left: 2.5px solid currentColor;
  }
  .chevron.sx {
    transform: translateX(2px) rotate(-45deg);
  }
  .chevron.dx {
    transform: translateX(-2px) rotate(135deg);
  }
  .freccia:active {
    transform: scale(0.94);
  }
  .griglia {
    flex: 1;
    margin-top: 12px;
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    grid-template-rows: 24px repeat(var(--righe), 1fr);
    gap: 4px;
    padding: 12px;
    border-radius: var(--luma-raggio-scheda);
    background: var(--luma-surface);
  }
  .intestazione {
    display: grid;
    place-items: center;
    font-size: 13px;
    font-weight: 700;
    color: var(--luma-alpha-text-55);
  }
  .giorno {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    border: 0;
    border-radius: 14px;
    background: none;
    color: var(--luma-text);
    font: inherit;
    font-size: 17px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }
  .giorno.festivo {
    color: var(--luma-accent-light);
  }
  .giorno.scelto {
    background: var(--luma-alpha-accent-18);
  }
  .num {
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: 50%;
  }
  .giorno.oggi .num {
    background: var(--luma-accent);
    color: var(--luma-text);
    font-weight: 800;
  }
  .punti {
    display: flex;
    gap: 3px;
    height: 6px;
  }
  .punto {
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
  }
  .legenda {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 16px;
    margin-top: 12px;
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-alpha-text-60);
  }
  .legenda > span {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  h2 {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
  }
  .azioni {
    display: flex;
    gap: 8px;
  }
  ul {
    list-style: none;
    margin: 12px 0 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;
    overflow-y: auto;
  }
  .evento {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 14px;
    min-height: 68px;
    padding: 12px 16px 12px 12px;
    border: 0;
    border-radius: var(--luma-raggio-scheda);
    background: var(--luma-surface);
    color: var(--luma-text);
    font: inherit;
    text-align: left;
  }
  .evento:active {
    transform: scale(0.98);
  }
  .barra {
    align-self: stretch;
    width: 5px;
    flex: none;
    border-radius: 3px;
  }
  .testo {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .testo strong {
    font-size: 18px;
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .testo span,
  .fonte,
  .vuoto,
  .nota {
    font-size: 15px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .fonte {
    flex: none;
    font-size: 13px;
    font-weight: 600;
  }
  .vuoto {
    margin-top: 24px;
  }
  .foglio-corpo {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .due {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .riga-giorno {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    font-size: 18px;
    font-weight: 700;
  }
  .riga-giorno .freccia {
    background: var(--luma-alpha-text-8);
  }
  .nota {
    margin: 0;
  }
  .riga-scelta {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 17px;
    font-weight: 600;
  }
  .etichettato {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .etichettato > span {
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-alpha-text-60);
  }
</style>
