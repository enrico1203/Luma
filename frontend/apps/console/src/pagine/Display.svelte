<script lang="ts">
  import type { S, LayoutCard } from '@luma/api-client';
  import { Icon, Interruttore, type NomeIcona } from '@luma/ui';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  const tipi: Record<string, { nome: string; icona: NomeIcona }> = {
    device: { nome: 'Dispositivo', icona: 'light' },
    sensor: { nome: 'Sensore', icona: 'climate' },
    camera: { nome: 'Telecamera', icona: 'camera' },
    calendar: { nome: 'Calendario', icona: 'calendar' },
    media: { nome: 'Musica', icona: 'music' },
    waste: { nome: 'Raccolta', icona: 'recycle' },
    parcels: { nome: 'Pacchi', icona: 'package' },
    weather: { nome: 'Meteo', icona: 'sun' },
    alarm: { nome: 'Sveglia', icona: 'clock' },
    routines: { nome: 'Routine', icona: 'routine' },
    nodes: { nome: 'Nodi', icona: 'radio' },
  };
  const temi = { light: 'Chiaro', dark: 'Scuro', auto: 'Automatico' } as const;
  const dimensioni = { small: 'Piccola', medium: 'Media', large: 'Grande' } as const;
  let parte = $state<'schermo' | 'aspetto' | 'pin' | 'disposizione'>('schermo');
  let impostazioni = $state<S<'SettingsOut'>>();
  let inizio = $state(''),
    fine = $state(''),
    pin = $state('');
  let percent = $state<number>(),
    acceso = $state<boolean>();
  let elenco = $state<S<'LayoutOut'>[]>([]),
    dispositivi = $state<S<'DeviceOut'>[]>([]);
  let layout = $state<S<'LayoutOut'>>();
  let id = $state('kiosk'),
    nome = $state(''),
    schede = $state<LayoutCard[]>([]);
  const { stato, esegui } = operazione(carica);

  async function carica() {
    impostazioni = (await api.GET('/api/v1/settings')).data!;
    inizio = impostazioni.display.quiet_hours?.from ?? '';
    fine = impostazioni.display.quiet_hours?.to ?? '';
    dispositivi = (await api.GET('/api/v1/devices')).data!.items;
    await leggiLayout('kiosk');
    await Promise.all([leggiLuce(), leggiStato()]);
  }
  async function leggiLuce() {
    percent = ((await api.GET('/api/v1/system/display/brightness')).data!.result as { percent: number }).percent;
  }
  async function leggiStato() {
    acceso = ((await api.GET('/api/v1/system/display/power')).data!.result as { on: boolean }).on;
  }
  async function salva() {
    if (!!inizio !== !!fine) throw Error('Indica entrambi gli orari di riposo.');
    const display = { ...impostazioni!.display, quiet_hours: inizio ? { from: inizio, to: fine } : null };
    impostazioni = (await api.PATCH('/api/v1/settings', { body: { display } })).data!;
  }
  async function cambiaPin(rimuovi = false) {
    if (rimuovi) await api.DELETE('/api/v1/settings/display-pin');
    else await api.PUT('/api/v1/settings/display-pin', { body: { pin } });
    pin = '';
    impostazioni!.display_pin_set = !rimuovi;
  }
  async function leggiLayout(layout_id: string) {
    elenco = (await api.GET('/api/v1/layouts')).data!.items;
    const dati = elenco.some((l) => l.id === layout_id)
      ? (await api.GET('/api/v1/layouts/{layout_id}', { params: { path: { layout_id } } })).data
      : undefined;
    layout = dati;
    id = layout_id;
    nome = dati?.name ?? '';
    schede = Array.isArray(dati?.data.cards) ? (dati.data.cards as LayoutCard[]) : [];
  }
  async function salvaLayout() {
    if (!layout && elenco.some((l) => l.id === id)) throw Error('Apri la disposizione esistente prima di modificarla.');
    const body = { data: { ...layout?.data, cards: schede }, name: nome || id, version: layout?.version ?? 0 };
    await api.PUT('/api/v1/layouts/{layout_id}', { params: { path: { layout_id: id } }, body });
    await leggiLayout(id);
  }
  // su un hub nuovo la prima disposizione da creare è quella del display
  const nuovoId = $derived(elenco.some((l) => l.id === 'kiosk') ? '' : 'kiosk');
  function scegli(p: typeof parte) {
    parte = p;
    void mostraDettaglio();
  }
  async function apriLayout(layout_id: string) {
    parte = 'disposizione';
    await esegui(() => leggiLayout(layout_id));
    void mostraDettaglio();
  }
  function quante(l: S<'LayoutOut'>) {
    const n = Array.isArray(l.data.cards) ? l.data.cards.length : 0;
    return n === 1 ? '1 scheda' : n + ' schede';
  }
  async function elimina() {
    await api.DELETE('/api/v1/layouts/{layout_id}', { params: { path: { layout_id: id } } });
    await leggiLayout('kiosk');
  }
</script>

<h1>Display</h1>
<Avviso {stato} />
<fieldset class="moduli due-colonne" disabled={stato.occupato}>
  <aside class="colonna">
    <button class="voce" class:scelta={parte === 'schermo'} aria-current={parte === 'schermo'} onclick={() => scegli('schermo')}>
      <strong>Schermo</strong>
      <span>
        {percent === undefined ? 'Luminosità e accensione' : `Luminosità ${percent}%`}{acceso === undefined
          ? ''
          : acceso
            ? ' · acceso'
            : ' · spento'}
      </span>
    </button>
    <button class="voce" class:scelta={parte === 'aspetto'} aria-current={parte === 'aspetto'} onclick={() => scegli('aspetto')}>
      <strong>Aspetto e riposo</strong>
      <span>{impostazioni ? 'Tema ' + temi[impostazioni.display.theme ?? 'auto'].toLowerCase() : 'Tema e schermo a riposo'}</span>
    </button>
    <button class="voce" class:scelta={parte === 'pin'} aria-current={parte === 'pin'} onclick={() => scegli('pin')}>
      <strong>PIN delle impostazioni</strong>
      <span>{impostazioni?.display_pin_set ? 'Impostato' : 'Nessun PIN'}</span>
    </button>

    <h2>Disposizioni</h2>
    {#each elenco as l (l.id)}
      <button
        class="voce"
        class:scelta={parte === 'disposizione' && layout?.id === l.id}
        aria-current={parte === 'disposizione' && layout?.id === l.id}
        onclick={() => apriLayout(l.id)}
      >
        <strong>{l.name || l.id}</strong>
        <span>{l.id === 'kiosk' ? 'Sul display' : l.id} · {quante(l)}</span>
      </button>
    {/each}
    <button class="tratteggio" class:scelta={parte === 'disposizione' && !layout} onclick={() => apriLayout(nuovoId)}>
      <Icon name="plus" size={20} />Nuova disposizione
    </button>
  </aside>

  <section class="scheda">
    {#if parte === 'schermo'}
      <div class="testa-scheda">
        <h2 class="titolo">Schermo</h2>
        {#if acceso !== undefined}
          <Interruttore
            label="Schermo acceso"
            checked={acceso}
            disabled={stato.occupato}
            onchange={(on) =>
              esegui(async () => {
                await api.PUT('/api/v1/system/display/power', { body: { on } });
                await leggiStato();
              })}
          />
        {/if}
      </div>
      <h2 class="sezione">Luminosità</h2>
      <div class="luminosita">
        <input type="range" min="0" max="100" aria-label="Luminosità" style:--pieno="{percent ?? 0}%" bind:value={percent} />
        <strong>{percent ?? '–'}%</strong>
        <button
          disabled={percent === undefined}
          onclick={() =>
            esegui(
              () => api.PUT('/api/v1/system/display/brightness', { body: { percent: percent! } }),
              'Luminosità aggiornata.',
            )}
        >
          Applica
        </button>
      </div>
      <h2 class="sezione">Browser del display</h2>
      <p class="nota">Se il display non risponde o mostra una pagina vecchia, riavvia il browser.</p>
      <button
        onclick={() =>
          confirm('Riavviare il browser del display?') &&
          esegui(() => api.POST('/api/v1/system/display/kiosk/restart'), 'Riavvio richiesto.')}
      >
        <Icon name="repeat" size={18} />Riavvia browser
      </button>
    {:else if parte === 'aspetto' && impostazioni}
      <h2 class="titolo">Aspetto e riposo</h2>
      <h2 class="sezione">Tema</h2>
      <p class="nota">
        Con il tema automatico il display diventa scuro quando la webcam dell’hub vede la stanza buia; senza webcam, dopo il
        tramonto.
      </p>
      <fieldset class="scelte" aria-label="Tema">
        {#each Object.entries(temi) as [valore, nome] (valore)}
          <button
            aria-pressed={impostazioni.display.theme === valore}
            onclick={() => (impostazioni!.display.theme = valore as keyof typeof temi)}
          >
            {nome}
          </button>
        {/each}
      </fieldset>
      <h2 class="sezione">Riposo</h2>
      <p class="nota">Senza tocchi lo schermo passa a riposo e abbassa la luminosità.</p>
      <div class="griglia-campi">
        <label class="campo">
          Riposo dopo (secondi, 0 per disattivare)<input
            type="number"
            min="0"
            max="3600"
            bind:value={impostazioni.display.idle_s}
          />
        </label>
        <label class="campo">
          Luminosità a riposo (%)<input type="number" min="0" max="100" bind:value={impostazioni.display.idle_brightness} />
        </label>
      </div>
      <label class="spunta">
        <input type="checkbox" bind:checked={impostazioni.display.wake_on_presence} />
        Esci dal riposo quando la webcam dell’hub vede qualcuno
      </label>
      <h2 class="sezione">Fascia di riposo</h2>
      <p class="nota">Facoltativa. Lascia vuoti entrambi gli orari per non usarla.</p>
      <div class="griglia-campi">
        <label class="campo">Dalle<input type="time" bind:value={inizio} /></label>
        <label class="campo">Alle<input type="time" bind:value={fine} /></label>
      </div>
      <div class="azioni piede">
        <button class="primario" onclick={() => esegui(salva, 'Preferenze salvate.')}>
          <Icon name="check" size={18} />Salva preferenze
        </button>
      </div>
    {:else if parte === 'pin' && impostazioni}
      <h2 class="titolo">PIN delle impostazioni</h2>
      <p class="nota">
        {impostazioni.display_pin_set
          ? 'Il display chiede il PIN prima di aprire le impostazioni. Puoi cambiarlo o toglierlo.'
          : 'Nessun PIN: chiunque tocchi il display può aprire le impostazioni.'}
      </p>
      <label class="campo pin">
        {impostazioni.display_pin_set ? 'Nuovo PIN' : 'PIN'}<input
          type="password"
          inputmode="numeric"
          placeholder="Da 4 a 8 cifre"
          maxlength="8"
          bind:value={pin}
        />
      </label>
      <div class="azioni piede">
        {#if impostazioni.display_pin_set}
          <button class="pericolo" onclick={() => confirm('Rimuovere il PIN?') && esegui(() => cambiaPin(true), 'PIN rimosso.')}>
            Rimuovi PIN
          </button>
        {/if}
        <button class="primario" disabled={!/^\d{4,8}$/.test(pin)} onclick={() => esegui(() => cambiaPin(), 'PIN aggiornato.')}>
          Imposta PIN
        </button>
      </div>
    {:else if parte === 'disposizione'}
      <div class="testa-scheda">
        <input class="nome" aria-label="Nome disposizione" placeholder="Nome della disposizione" bind:value={nome} />
      </div>
      <label class="campo">Identificatore (kiosk per il display)<input bind:value={id} disabled={!!layout} /></label>
      <h2 class="sezione">Schede</h2>
      <p class="nota">Nell’ordine in cui compaiono sul display.</p>
      {#each schede as s, i (s)}
        <div class="blocco">
          <div class="blocco-titolo">
            <Icon name={tipi[s.kind]?.icona ?? 'home'} size={22} />
            <strong>{tipi[s.kind]?.nome ?? s.kind}</strong>
            <button
              class="leggero"
              aria-label="Sposta su"
              disabled={!i}
              onclick={() => {
                const [spostata] = schede.splice(i, 1);
                schede.splice(i - 1, 0, spostata);
              }}
            >
              Su
            </button>
            <button class="leggero" onclick={() => schede.splice(i, 1)}>Togli</button>
          </div>
          <div class="griglia-campi">
            <label class="campo">
              Scheda<select aria-label="Scheda" bind:value={s.kind}>
                {#each Object.entries(tipi) as [k, v] (k)}<option value={k}>{v.nome}</option>{/each}
              </select>
            </label>
            <label class="campo">
              Dispositivo o nodo<input placeholder="Facoltativo" list="dispositivi" bind:value={s.ref} />
            </label>
          </div>
          <fieldset class="scelte" aria-label="Dimensione">
            {#each Object.entries(dimensioni) as [valore, testo] (valore)}
              <button aria-pressed={s.size === valore} onclick={() => (s.size = valore as keyof typeof dimensioni)}>
                {testo}
              </button>
            {/each}
          </fieldset>
        </div>
      {/each}
      <datalist id="dispositivi">
        {#each dispositivi as d (d.id)}<option value={d.id}>{d.name}</option>{/each}
      </datalist>
      <button
        class="tratteggio"
        onclick={() => schede.push({ id: Date.now().toString(36), kind: 'weather', size: 'small' })}
      >
        <Icon name="plus" size={20} />Aggiungi scheda
      </button>
      <div class="azioni piede">
        {#if layout}
          <button class="pericolo" onclick={() => confirm('Eliminare la disposizione?') && esegui(elimina)}>
            Elimina disposizione
          </button>
        {/if}
        <button class="primario" disabled={!id.trim()} onclick={() => esegui(salvaLayout, 'Disposizione salvata.')}>
          <Icon name="check" size={18} />Salva disposizione
        </button>
      </div>
    {/if}
  </section>
</fieldset>

<style>
  .luminosita {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .luminosita input {
    flex: 1;
  }
  .luminosita strong {
    min-width: 3.5em;
    text-align: right;
  }
  .pin input {
    max-width: 240px;
  }
  .blocco .scelte {
    margin-bottom: 4px;
  }
</style>
