<script lang="ts">
  import type { S, LayoutCard } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  const tipi = {
    device: 'Dispositivo',
    sensor: 'Sensore',
    camera: 'Telecamera',
    calendar: 'Calendario',
    media: 'Musica',
    waste: 'Raccolta',
    parcels: 'Pacchi',
    weather: 'Meteo',
    alarm: 'Sveglia',
    routines: 'Routine',
    nodes: 'Nodi',
  };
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
  async function elimina() {
    await api.DELETE('/api/v1/layouts/{layout_id}', { params: { path: { layout_id: id } } });
    await leggiLayout('kiosk');
  }
</script>

<h1>Display</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  {#if impostazioni}
    <section class="scheda">
      <h2>Aspetto e riposo</h2>
      <label class="campo">
        Tema<select bind:value={impostazioni.display.theme}>
          <option value="light">Chiaro</option><option value="dark">Scuro</option><option value="auto">
            Automatico
          </option>
        </select>
      </label>
      <div class="azioni">
        <label class="campo">
          Riposo dopo (secondi, 0 per disattivare)<input
            type="number"
            min="0"
            max="3600"
            bind:value={impostazioni.display.idle_s}
          />
        </label>
        <label class="campo">
          Luminosità a riposo (%)<input
            type="number"
            min="0"
            max="100"
            bind:value={impostazioni.display.idle_brightness}
          />
        </label>
        <label class="campo">Dalle<input type="time" bind:value={inizio} /></label>
        <label class="campo">Alle<input type="time" bind:value={fine} /></label>
      </div>
      <label>
        <input type="checkbox" bind:checked={impostazioni.display.auto_brightness} />
        Luminosità automatica, calcolata dalla luce che vede la webcam dell'hub
      </label>
      <label>
        <input type="checkbox" bind:checked={impostazioni.display.wake_on_presence} />
        Esci dal riposo quando la webcam dell'hub vede qualcuno
      </label>
      <button class="primario" onclick={() => esegui(salva, 'Preferenze salvate.')}>Salva preferenze</button>
    </section>
    <section class="scheda">
      <h2>Schermo</h2>
      <div class="azioni">
        <label>Luminosità {percent ?? '–'}%<input type="range" min="0" max="100" bind:value={percent} /></label>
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
        <button
          disabled={acceso === undefined}
          onclick={() =>
            esegui(async () => {
              await api.PUT('/api/v1/system/display/power', { body: { on: !acceso } });
              await leggiStato();
            })}
        >
          {acceso ? 'Spegni' : 'Accendi'} schermo
        </button>
        <button
          onclick={() =>
            confirm('Riavviare il browser del display?') &&
            esegui(() => api.POST('/api/v1/system/display/kiosk/restart'), 'Riavvio richiesto.')}
        >
          Riavvia browser
        </button>
      </div>
      <h3>PIN delle impostazioni</h3>
      <div class="azioni">
        <input
          aria-label="PIN"
          type="password"
          inputmode="numeric"
          placeholder="Da 4 a 8 cifre"
          maxlength="8"
          bind:value={pin}
        />
        <button disabled={!/^\d{4,8}$/.test(pin)} onclick={() => esegui(() => cambiaPin(), 'PIN aggiornato.')}>
          Imposta PIN
        </button>
        {#if impostazioni.display_pin_set}<button
            onclick={() => confirm('Rimuovere il PIN?') && esegui(() => cambiaPin(true), 'PIN rimosso.')}
          >
            Rimuovi PIN
          </button>{/if}
      </div>
    </section>
  {/if}
  <section class="scheda">
    <h2>Disposizione delle schede</h2>
    <div class="azioni">
      {#each elenco as l}<button onclick={() => esegui(() => leggiLayout(l.id))}>{l.name || l.id}</button>{/each}
      <button onclick={() => esegui(() => leggiLayout(''))}>Nuova disposizione</button>
    </div>
    <label class="campo">Identificatore (kiosk per il display)<input bind:value={id} disabled={!!layout} /></label>
    <label class="campo">Nome disposizione<input bind:value={nome} /></label>
    {#each schede as s, i}
      <div class="azioni">
        <select aria-label="Scheda" bind:value={s.kind}>
          {#each Object.entries(tipi) as [k, v]}<option value={k}>{v}</option>{/each}
        </select>
        <select aria-label="Dimensione" bind:value={s.size}>
          <option value="small">Piccola</option><option value="medium">Media</option><option value="large">
            Grande
          </option>
        </select>
        <input aria-label="Dispositivo o nodo" placeholder="Dispositivo o nodo" list="dispositivi" bind:value={s.ref} />
        <button
          disabled={!i}
          onclick={() => {
            const [spostata] = schede.splice(i, 1);
            schede.splice(i - 1, 0, spostata);
          }}
        >
          Sposta su
        </button>
        <button onclick={() => schede.splice(i, 1)}>Togli</button>
      </div>
    {/each}
    <datalist id="dispositivi">
      {#each dispositivi as d}<option value={d.id}>{d.name}</option>{/each}
    </datalist>
    <div class="azioni">
      <button onclick={() => schede.push({ id: Date.now().toString(36), kind: 'weather', size: 'small' })}>
        Aggiungi scheda
      </button>
      <button class="primario" disabled={!id.trim()} onclick={() => esegui(salvaLayout, 'Disposizione salvata.')}>
        Salva disposizione
      </button>
      {#if layout}<button class="pericolo" onclick={() => confirm('Eliminare la disposizione?') && esegui(elimina)}>
          Elimina disposizione
        </button>{/if}
    </div>
  </section>
</fieldset>
