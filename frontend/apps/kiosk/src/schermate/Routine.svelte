<script lang="ts">
  // Routine: elenco con interruttori e creazione SE/ALLORA, da un sensore o da
  // un obiettivo. Le scelte si fanno in fogli che salgono dal basso.
  import { Scheda, Interruttore, SelettoreSegmenti, SelettorePassi, Pulsante, Icon, Foglio, Tastiera, Campo } from '@luma/ui';
  import type { Block, Capability, RoutineSummary, S } from '@luma/api-client';

  type Obiettivo = S<'GoalOut'>;
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { nomiRiconosciuti, quandoParte, voceCondizione, voceTrigger, vociAzioni, type Voce } from '../lib/routine';
  import { effetti } from '../lib/effetti';
  import { nomiSensori, unitaSensori } from '../lib/sensori';
  import { plurale } from '../lib/formato';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  interface Bozza {
    name: string;
    mode: 'sensor' | 'goal';
    goal: string | null;
    triggers: Block[];
    conditions: Block[];
    actions: Block[];
  }
  const nuova = (): Bozza => ({ name: 'Nuova routine', mode: 'sensor', goal: null, triggers: [], conditions: [], actions: [] });
  let bozza = $state<Bozza>(nuova());
  let salvataggio = $state(false);
  let prova = $state(false);

  const routine = $derived(Object.values(luma.stato?.routines ?? {}).sort((a, b) => a.name.localeCompare(b.name, 'it')));

  // Lo stato contiene solo nomi e interruttori: i trigger si leggono dall'API,
  // di nuovo quando una routine cambia.
  let trigger = $state<Record<string, Block[]>>({});
  const versioni = $derived(routine.map((r) => r.id + r.updated_at).join());
  $effect(() => {
    if (attiva && versioni) caricaTrigger();
  });
  async function caricaTrigger() {
    try {
      const { items } = await luma.client.routines.list();
      trigger = Object.fromEntries(items.map((r) => [r.id, r.definition.triggers]));
    } catch {
      // Senza trigger l'elenco dice solo se la routine è attiva.
    }
  }

  // --- interruttori delle routine esistenti (ottimistici) ---
  async function abilita(r: RoutineSummary, v: boolean) {
    const s = luma.stato;
    if (!s) return;
    s.routines[r.id].enabled = v;
    try {
      await luma.client.routines.update(r.id, { enabled: v });
    } catch {
      if (s.routines[r.id]?.enabled === v) s.routines[r.id].enabled = !v;
      luma.avviso('Routine non aggiornata', 'errore');
    }
  }

  // --- obiettivi ---
  let obiettivi = $state<Obiettivo[]>([]);
  let statoObiettivi = $state('');
  async function caricaObiettivi() {
    statoObiettivi = 'Caricamento degli obiettivi…';
    try {
      obiettivi = await luma.client.routines.goals();
      statoObiettivi = 'Non ci sono obiettivi disponibili.';
    } catch {
      obiettivi = [];
      statoObiettivi = 'Impossibile caricare gli obiettivi.';
    }
  }
  $effect(() => {
    if (attiva && bozza.mode === 'goal') caricaObiettivi();
  });
  let obiettivoScelto = $state<Obiettivo | null>(null);
  async function scegliObiettivo(g: Obiettivo) {
    try {
      const { definition: d } = await luma.client.routines.draft(g.id);
      obiettivoScelto = g;
      bozza = {
        name: g.name,
        mode: 'goal',
        goal: g.id,
        triggers: d?.triggers ?? [],
        conditions: d?.conditions ?? [],
        actions: d?.actions ?? [],
      };
    } catch (e) {
      luma.avviso((e as Error).message, 'errore');
    }
  }
  function cambiaModo(m: string) {
    if (m === bozza.mode) return;
    obiettivoScelto = null;
    bozza = { ...nuova(), mode: m as 'sensor' | 'goal' };
  }

  // --- voci della bozza ---
  const vociSe = $derived([
    ...bozza.triggers.map((t, i) => ({ ...voceTrigger(luma.stato, t), tipo: 'trigger' as const, i })),
    ...bozza.conditions.map((c, i) => ({ ...voceCondizione(luma.stato, c), tipo: 'condizione' as const, i })),
  ]);
  const vociAllora = $derived(vociAzioni(luma.stato, bozza.actions));

  function togliSe(v: { tipo: 'trigger' | 'condizione'; i: number }) {
    if (v.tipo === 'trigger') bozza.triggers = bozza.triggers.filter((_, k) => k !== v.i);
    else bozza.conditions = bozza.conditions.filter((_, k) => k !== v.i);
  }
  function togliAllora(indici: number[]) {
    bozza.actions = bozza.actions.filter((_, k) => !indici.includes(k));
  }

  // --- foglio "Aggiungi condizione" ---
  let fSe = $state(false);
  let seTipo = $state<'sensore' | 'orario' | 'movimento' | 'telecamera' | 'sole'>('sensore');
  let seOggetto = $state('persona');
  const webcamHub = $derived(!!luma.stato?.devices?.hub);
  let seDispositivo = $state<string | null>(null);
  let seCapacita = $state<Capability>('temperature');
  let seOp = $state<'lt' | 'gt'>('lt');
  let seValore = $state(20);
  let seOraModo = $state<'alle' | 'dopo' | 'prima'>('dopo');
  let seMinuti = $state(16 * 60);
  let seSole = $state<'sunset' | 'sunrise'>('sunset');

  const sensori = $derived(
    Object.values(luma.stato?.devices ?? {}).flatMap((d) =>
      d.capabilities.filter((c) => c in nomiSensori && c !== 'motion').map((c) => ({ d, c })),
    ),
  );
  const conMovimento = $derived(Object.values(luma.stato?.devices ?? {}).filter((d) => d.capabilities.includes('motion')));
  const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

  function apriSe() {
    const primo = sensori[0];
    if (primo) {
      seDispositivo = primo.d.id;
      seCapacita = primo.c;
      seValore = Math.round(Number(primo.d.state[primo.c] ?? 20));
    }
    seTipo = sensori.length ? 'sensore' : 'orario';
    fSe = true;
  }

  function aggiungiSe() {
    if (seTipo === 'sensore' && seDispositivo) {
      bozza.triggers = [...bozza.triggers, { type: 'sensor_value', params: { device_id: seDispositivo, capability: seCapacita, op: seOp, value: seValore } }];
    } else if (seTipo === 'orario') {
      if (seOraModo === 'alle') bozza.triggers = [...bozza.triggers, { type: 'time', params: { at: hhmm(seMinuti) } }];
      else bozza.conditions = [...bozza.conditions, { type: 'time_range', params: { [seOraModo === 'dopo' ? 'after' : 'before']: hhmm(seMinuti) } }];
    } else if (seTipo === 'movimento' && conMovimento[0]) {
      bozza.triggers = [...bozza.triggers, { type: 'motion', params: { device_id: seDispositivo ?? conMovimento[0].id } }];
    } else if (seTipo === 'telecamera' && webcamHub) {
      bozza.triggers = [...bozza.triggers, { type: 'camera_detection', params: { object: seOggetto } }];
    } else if (seTipo === 'sole') {
      bozza.triggers = [...bozza.triggers, { type: 'sun', params: { event: seSole } }];
    }
    fSe = false;
  }

  // --- foglio "Aggiungi azione" ---
  let fAllora = $state(false);
  let aTipo = $state<'luce' | 'musica' | 'avviso' | 'telegram'>('luce');
  let aAllegato = $state<'testo' | 'foto' | 'video'>('testo');
  // i bot Telegram si riconoscono dai dati che pubblicano: nome del bot e codice di abbinamento
  const botTelegram = $derived(
    Object.values(luma.stato?.connectors ?? {}).filter((c) => (c.data as { pair_code?: string } | undefined)?.pair_code !== undefined),
  );
  let aLuce = $state<string | null>(null);
  let aEffetto = $state<string>('onda');
  let aLuminosita = $state(70);
  let aAccendi = $state(true);
  let aMusica = $state<'play' | 'pause'>('play');
  let aTesto = $state('');
  const luci = $derived(Object.values(luma.stato?.devices ?? {}).filter((d) => d.kind === 'light'));

  function apriAllora() {
    aLuce = luci[0]?.id ?? null;
    aTipo = luci.length ? 'luce' : 'avviso';
    aTesto = '';
    fAllora = true;
  }

  function aggiungiAllora() {
    const comando = (capability: string, value: unknown): Block => ({
      type: 'device_command',
      params: { device_id: aLuce, capability, value },
    });
    const nuove: Block[] = [];
    if (aTipo === 'luce' && aLuce) {
      if (aAccendi) nuove.push(comando('effect', aEffetto), comando('brightness', aLuminosita));
      else nuove.push(comando('switch', false));
    } else if (aTipo === 'musica') nuove.push({ type: 'music', params: { action: aMusica } });
    else if (aTipo === 'avviso' && aTesto.trim()) nuove.push({ type: 'notify', params: { text: aTesto.trim() } });
    else if (aTipo === 'telegram' && aTesto.trim())
      nuove.push({ type: 'telegram', params: { text: aTesto.trim(), photo: aAllegato === 'foto', video: aAllegato === 'video' } });
    bozza.actions = [...bozza.actions, ...nuove];
    fAllora = false;
  }

  // --- nome ---
  let fNome = $state(false);
  let nomeTemp = $state('');

  // --- prova e salvataggio ---
  const completa = $derived(bozza.triggers.length > 0 && bozza.actions.length > 0 && bozza.name.trim().length > 0);

  // Il backend prova solo routine salvate: "Prova" salva la bozza disattivata,
  // "Salva" poi la aggiorna e la attiva.
  let salvataId: string | null = null;

  function corpo(enabled: boolean): S<'RoutineIn'> {
    const { name, triggers, conditions, actions, goal } = $state.snapshot(bozza);
    return { name: name.trim(), enabled, definition: { triggers, conditions, actions, goal } };
  }

  async function salvaBozza(enabled: boolean): Promise<string> {
    if (salvataId) return (await luma.client.routines.update(salvataId, corpo(enabled))).id;
    salvataId = (await luma.client.routines.create(corpo(enabled))).id;
    return salvataId;
  }

  async function esegui() {
    prova = true;
    try {
      const r = await luma.client.routines.test(await salvaBozza(false));
      const azioni = r.actions as Array<{ status?: string }>;
      const condizioni = r.conditions as Array<{ met?: boolean }>;
      const ok = azioni.filter((a) => a.status === 'done').length;
      const vere = condizioni.filter((c) => c.met).length;
      luma.avviso(
        `Prova: ${plurale(ok, 'azione eseguita', 'azioni eseguite')}${condizioni.length ? `, condizioni vere ${vere} su ${condizioni.length}` : ''}`,
        'ok',
      );
    } catch (e) {
      luma.avviso((e as Error).message || 'Prova non riuscita', 'errore');
    }
    prova = false;
  }

  async function salva() {
    salvataggio = true;
    try {
      await salvaBozza(true);
      luma.avviso('Routine salvata', 'ok');
      bozza = nuova();
      salvataId = null;
      obiettivoScelto = null;
      nav.vai('home');
    } catch (e) {
      luma.avviso((e as Error).message || 'Routine non salvata', 'errore');
    }
    salvataggio = false;
  }
</script>

{#snippet voce(v: Voce, ontogli: () => void)}
  <div class="voce">
    <span class="ic"><Icon name={v.icona} size={22} /></span>
    <span class="vt">
      <strong>{v.titolo}</strong>
      <span>{v.dettaglio}</span>
    </span>
    <button type="button" class="togli" aria-label="Togli {v.titolo}" onclick={ontogli}>
      <span aria-hidden="true"></span>
    </button>
  </div>
{/snippet}

<div class="routine">
  <div class="testata">
    <h1 class="luma-titolo">Routine</h1>
    <p class="luma-sottotitolo">{!luma.sbloccato ? 'Per modificare le routine, sblocca il display in Impostazioni.' : bozza.mode === 'goal' ? 'Nuova routine da un obiettivo' : 'Nuova routine da un sensore'}</p>
  </div>

  <div class="pannelli">
    <div class="elenco" role="list">
      {#if !routine.length}
        <Scheda pad={16} style="height:90px;display:flex;align-items:center">
          <span class="nota">Nessuna routine. Creane una qui accanto.</span>
        </Scheda>
      {/if}
      {#each routine as r (r.id)}
        <div role="listitem">
          <Scheda pad={16} style="height:90px;display:flex;align-items:center;justify-content:space-between;gap:12px">
            <div class="rt">
              <strong>{r.name}</strong>
              <span>{quandoParte(luma.stato, trigger[r.id] ?? []) || (r.enabled ? 'Attiva' : 'Disattivata')}</span>
            </div>
            <Interruttore disabled={!luma.sbloccato} checked={r.enabled} label="Attiva {r.name}" onchange={(v) => abilita(r, v)} />
          </Scheda>
        </div>
      {/each}
    </div>

    <Scheda pad={24} style="width:572px;height:396px;display:flex;flex-direction:column;justify-content:space-between">
      <div class="nome-modo">
        <button type="button" class="nome" onclick={() => ((nomeTemp = bozza.name), (fNome = true))} aria-label="Cambia il nome della routine">
          {bozza.name}
        </button>
        <SelettoreSegmenti
          label="Modalità"
          segmenti={[
            { id: 'sensor', label: 'Da un sensore' },
            { id: 'goal', label: 'Da un obiettivo' },
          ]}
          valore={bozza.mode}
          onchange={cambiaModo}
        />
      </div>

      {#if bozza.mode === 'goal' && !obiettivoScelto}
        <div class="obiettivi">
          {#each obiettivi as g (g.id)}
            <button type="button" class="obiettivo" onclick={() => scegliObiettivo(g)}>
              <strong>{g.name}</strong>
              <span>{g.missing.length ? `Manca: ${g.missing.join(', ')}` : g.description}</span>
            </button>
          {:else}
            <p class="nota">{statoObiettivi}</p>
          {/each}
        </div>
      {:else}
        <div class="se-allora">
          <div class="colonna">
            <span class="intest">SE</span>
            <div class="voci">
              {#each vociSe as v (v.tipo + v.i)}
                {@render voce(v, () => togliSe(v))}
              {/each}
            </div>
            <Pulsante variante="tratteggiato" icona="plus" largo onclick={apriSe}>{vociSe.length ? 'Aggiungi condizione' : 'Scegli quando parte'}</Pulsante>
          </div>
          <span class="freccia"><Icon name="chevronRight" size={28} /></span>
          <div class="colonna">
            <span class="intest">ALLORA</span>
            <div class="voci">
              {#each vociAllora as v (v.indici.join('-'))}
                {@render voce(v, () => togliAllora(v.indici))}
              {/each}
            </div>
            <Pulsante variante="tratteggiato" icona="plus" largo onclick={apriAllora}>Aggiungi azione</Pulsante>
          </div>
        </div>
      {/if}

      <div class="azioni">
        {#if obiettivoScelto?.missing.length}
          <span class="manca">Per questo obiettivo manca: {obiettivoScelto.missing.join(', ')}</span>
        {/if}
        <Pulsante icona="play" onclick={esegui} attesa={prova} disabled={!completa || !luma.sbloccato}>Prova</Pulsante>
        <Pulsante variante="primario" icona="check" onclick={salva} attesa={salvataggio} disabled={!completa || !luma.sbloccato}>Salva routine</Pulsante>
      </div>
    </Scheda>
  </div>
</div>

<Foglio aperto={fSe} titolo="Quando" onchiudi={() => (fSe = false)} altezza={430}>
  {#snippet azioni()}
    <Pulsante variante="primario" onclick={aggiungiSe} disabled={seTipo === 'sensore' && !seDispositivo}>Aggiungi</Pulsante>
  {/snippet}
  <div class="foglio-corpo">
    <SelettoreSegmenti
      label="Tipo"
      segmenti={[
        { id: 'sensore', label: 'Sensore' },
        { id: 'orario', label: 'Orario' },
        { id: 'movimento', label: 'Movimento' },
        ...(webcamHub ? [{ id: 'telecamera', label: 'Telecamera' }] : []),
        { id: 'sole', label: 'Alba e tramonto' },
      ]}
      valore={seTipo}
      onchange={(v) => (seTipo = v as typeof seTipo)}
    />
    {#if seTipo === 'sensore'}
      {#if !sensori.length}
        <p class="nota">Nessun sensore disponibile.</p>
      {:else}
        <div class="scelte">
          {#each sensori as { d, c } (d.id + c)}
            <button
              type="button"
              class="scelta"
              class:attiva={seDispositivo === d.id && seCapacita === c}
              onclick={() => {
                seDispositivo = d.id;
                seCapacita = c;
                seValore = Math.round(Number(d.state[c] ?? seValore));
              }}
            >
              {nomiSensori[c]} · {d.name}
            </button>
          {/each}
        </div>
        <div class="riga">
          <SelettoreSegmenti
            label="Confronto"
            segmenti={[
              { id: 'lt', label: 'Scende sotto' },
              { id: 'gt', label: 'Sale sopra' },
            ]}
            valore={seOp}
            onchange={(v) => (seOp = v as 'lt' | 'gt')}
          />
          <SelettorePassi
            label="Soglia"
            valore={seValore}
            min={-40}
            max={seCapacita === 'pressure' ? 1100 : seCapacita === 'illuminance' ? 100000 : 500}
            passo={seCapacita === 'illuminance' && seValore >= 100 ? 50 : 1}
            formato={(v) => `${v}${unitaSensori[seCapacita] ?? ''}`}
            onchange={(v) => (seValore = v)}
          />
        </div>
      {/if}
    {:else if seTipo === 'orario'}
      <div class="riga">
        <SelettoreSegmenti
          label="Quando"
          segmenti={[
            { id: 'alle', label: 'Alle' },
            { id: 'dopo', label: 'Dopo le' },
            { id: 'prima', label: 'Prima delle' },
          ]}
          valore={seOraModo}
          onchange={(v) => (seOraModo = v as typeof seOraModo)}
        />
        <SelettorePassi label="Ora" valore={seMinuti} min={0} max={23 * 60 + 45} passo={15} formato={hhmm} onchange={(v) => (seMinuti = v)} />
      </div>
      <p class="nota">{seOraModo === 'alle' ? 'La routine parte a quest’ora.' : 'Vale come condizione: la routine parte solo in questa fascia.'}</p>
    {:else if seTipo === 'movimento'}
      {#if !conMovimento.length}
        <p class="nota">Nessun dispositivo rileva il movimento.</p>
      {:else}
        <div class="scelte">
          {#each conMovimento as d (d.id)}
            <button type="button" class="scelta" class:attiva={(seDispositivo ?? conMovimento[0].id) === d.id} onclick={() => (seDispositivo = d.id)}>{d.name}</button>
          {/each}
        </div>
      {/if}
    {:else if seTipo === 'telecamera'}
      <div class="scelte">
        {#each Object.entries(nomiRiconosciuti) as [id, nome] (id)}
          <button type="button" class="scelta" class:attiva={seOggetto === id} onclick={() => (seOggetto = id)}>{nome[0].toUpperCase() + nome.slice(1)}</button>
        {/each}
      </div>
      <p class="nota">La routine parte quando la webcam dell’hub vede: {nomiRiconosciuti[seOggetto]}. Una persona conta solo dopo almeno 30 secondi senza nessuno davanti.</p>
    {:else}
      <SelettoreSegmenti
        label="Momento"
        segmenti={[
          { id: 'sunset', label: 'Al tramonto' },
          { id: 'sunrise', label: 'All’alba' },
        ]}
        valore={seSole}
        onchange={(v) => (seSole = v as typeof seSole)}
      />
    {/if}
  </div>
</Foglio>

<Foglio aperto={fAllora} titolo="Cosa fare" onchiudi={() => (fAllora = false)} altezza={aTipo === 'avviso' || aTipo === 'telegram' ? 540 : 430}>
  {#snippet azioni()}
    <Pulsante
      variante="primario"
      onclick={aggiungiAllora}
      disabled={(aTipo === 'luce' && !aLuce) || ((aTipo === 'avviso' || aTipo === 'telegram') && !aTesto.trim()) || (aTipo === 'telegram' && !botTelegram.length)}
      >Aggiungi</Pulsante
    >
  {/snippet}
  <div class="foglio-corpo">
    <SelettoreSegmenti
      label="Tipo di azione"
      segmenti={[
        { id: 'luce', label: 'Luce' },
        { id: 'musica', label: 'Musica' },
        { id: 'avviso', label: 'Avviso' },
        { id: 'telegram', label: 'Telegram' },
      ]}
      valore={aTipo}
      onchange={(v) => (aTipo = v as typeof aTipo)}
    />
    {#if aTipo === 'luce'}
      {#if !luci.length}
        <p class="nota">Nessuna luce collegata.</p>
      {:else}
        <div class="riga">
          <SelettoreSegmenti
            label="Accensione"
            segmenti={[
              { id: 'si', label: 'Accendi' },
              { id: 'no', label: 'Spegni' },
            ]}
            valore={aAccendi ? 'si' : 'no'}
            onchange={(v) => (aAccendi = v === 'si')}
          />
          {#if aAccendi}
            <SelettorePassi label="Luminosità" valore={aLuminosita} min={5} max={100} passo={5} formato={(v) => `${v}%`} onchange={(v) => (aLuminosita = v)} />
          {/if}
        </div>
        {#if aAccendi}
          <div class="scelte">
            {#each effetti as e (e.id)}
              <button type="button" class="scelta" class:attiva={aEffetto === e.id} onclick={() => (aEffetto = e.id)}>{e.nome}</button>
            {/each}
          </div>
        {/if}
      {/if}
    {:else if aTipo === 'musica'}
      <SelettoreSegmenti
        label="Musica"
        segmenti={[
          { id: 'play', label: 'Riprendi la riproduzione' },
          { id: 'pause', label: 'Metti in pausa' },
        ]}
        valore={aMusica}
        onchange={(v) => (aMusica = v as 'play' | 'pause')}
      />
    {:else if aTipo === 'telegram'}
      {#if !botTelegram.length}
        <p class="nota">Nessun bot Telegram collegato. Si collega dalla console, nella pagina Connettori.</p>
      {:else}
        <SelettoreSegmenti
          label="Cosa mandare"
          segmenti={[
            { id: 'testo', label: 'Solo il messaggio' },
            { id: 'foto', label: 'Con la foto' },
            { id: 'video', label: 'Con il video' },
          ]}
          valore={aAllegato}
          onchange={(v) => (aAllegato = v as typeof aAllegato)}
        />
        <Campo etichetta="Messaggio" valore={aTesto} segnaposto="Per esempio: c’è qualcuno in casa" attivo />
        <Tastiera bind:valore={aTesto} lunghezzaMax={200} invio="Aggiungi" invioAttivo={!!aTesto.trim()} oninvio={aggiungiAllora} />
      {/if}
    {:else}
      <Campo etichetta="Testo dell’avviso" valore={aTesto} segnaposto="Per esempio: chiudi le finestre" attivo />
      <Tastiera bind:valore={aTesto} lunghezzaMax={120} invio="Aggiungi" invioAttivo={!!aTesto.trim()} oninvio={aggiungiAllora} />
    {/if}
  </div>
</Foglio>

<Foglio aperto={fNome} titolo="Nome della routine" onchiudi={() => (fNome = false)} altezza={430}>
  <div class="foglio-corpo">
    <Campo etichetta="Nome" valore={nomeTemp} attivo />
    <Tastiera
      bind:valore={nomeTemp}
      lunghezzaMax={40}
      invio="Fatto"
      invioAttivo={!!nomeTemp.trim()}
      oninvio={() => {
        bozza.name = nomeTemp.trim();
        fNome = false;
      }}
    />
  </div>
</Foglio>

<style>
  .routine {
    position: absolute;
    inset: 0;
    padding: 20px 36px 0;
  }
  .testata {
    height: 64px;
  }
  .testata p {
    margin-top: 2px;
  }
  .pannelli {
    display: flex;
    gap: 16px;
    margin-top: 16px;
  }
  .elenco {
    width: 280px;
    height: 396px;
    display: flex;
    flex-direction: column;
    gap: 12px;
    overflow-y: auto;
    scrollbar-width: none;
    border-radius: 24px;
  }
  .rt {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .rt strong {
    font-size: 16px;
    font-weight: 700;
    line-height: 20px;
  }
  .rt span {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .nome-modo {
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 46px;
  }
  .nome {
    font-size: 22px;
    font-weight: 700;
    line-height: 28px;
    max-width: 240px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    text-align: left;
  }
  .se-allora {
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 218px;
  }
  .colonna {
    width: 240px;
    height: 218px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .intest {
    font-size: 14px;
    font-weight: 800;
    line-height: 18px;
    color: var(--luma-accent-light);
  }
  .voci {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 136px;
    overflow-y: auto;
    scrollbar-width: none;
  }
  .voce {
    position: relative;
    height: 64px;
    flex: none;
    border-radius: 16px;
    background: var(--luma-bg);
    padding: 14px;
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .voce .ic {
    color: var(--luma-accent);
  }
  .vt {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
  }
  .vt strong {
    font-size: 15px;
    font-weight: 700;
    line-height: 19px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .vt span {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .togli {
    width: 32px;
    height: 44px;
    display: grid;
    place-items: center;
    flex: none;
    opacity: 0.6;
  }
  .togli span {
    width: 12px;
    height: 2px;
    border-radius: 1px;
    background: var(--luma-text);
  }
  .colonna :global(.pulsante) {
    height: 48px;
  }
  .freccia {
    color: var(--luma-text);
  }
  .azioni {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 12px;
  }
  .manca {
    margin-right: auto;
    font-size: 13px;
    color: var(--luma-accent-red);
  }
  .obiettivi {
    height: 218px;
    overflow-y: auto;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    align-content: start;
  }
  .obiettivo {
    border-radius: 16px;
    background: var(--luma-bg);
    padding: 12px 14px;
    text-align: left;
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-height: 64px;
  }
  .obiettivo strong {
    font-size: 14px;
    font-weight: 700;
    line-height: 18px;
  }
  .obiettivo span {
    font-size: 12px;
    color: var(--luma-alpha-text-70);
  }
  .nota {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  .foglio-corpo {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .riga {
    display: flex;
    gap: 16px;
    align-items: center;
    flex-wrap: wrap;
  }
  .scelte {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .scelta {
    height: 44px;
    padding: 0 16px;
    border-radius: 22px;
    background: var(--luma-bg);
    font-size: 14px;
    font-weight: 600;
  }
  .scelta.attiva {
    background: var(--luma-alpha-accent-18);
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
</style>
