<script lang="ts">
  import { Icon } from '@luma/ui';
  import Rete from '../componenti/Rete.svelte';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import { mostraDettaglio } from '../lib/dettaglio';
  import type { S } from '@luma/api-client';

  type Parte = 'casa' | 'rete' | 'accesso' | 'backup' | 'manutenzione' | 'registro';

  let info = $state<S<'InfoOut'>>(),
    tunnel = $state<S<'TunnelOut'>>();
  let dati = $state<S<'SettingsOut'>>(),
    lingua = $state<'it' | 'en'>('it');
  let token = $state(''),
    frase = $state(''),
    file = $state<FileList>();
  let risultato = $state<unknown>(),
    registro = $state<S<'AuditOut'>[]>([]);
  let parte = $state<Parte>('casa');
  const servizi = [
    { name: 'backend', nota: 'API, routine, connettori e Luma Agent' },
    { name: 'web', nota: 'Console, display e proxy dell’API' },
    { name: 'mqtt', nota: 'Messaggi dei nodi e della striscia LED' },
    { name: 'media', nota: 'Diretta delle telecamere' },
    { name: 'voice', nota: 'Parola di attivazione e trascrizione' },
    { name: 'cloudflared', nota: 'Accesso da fuori casa' },
  ] as const;
  const { stato, esegui } = operazione(carica);

  const statoTunnel = $derived(
    !tunnel ? '' : tunnel.connected ? 'Tunnel connesso' : tunnel.configured ? 'Tunnel disconnesso' : 'Tunnel da configurare',
  );
  const rete = $derived(info?.network as { primary?: string; wifi?: { ssid?: string } } | undefined);
  const parti = $derived<{ id: Parte; titolo: string; nota: string }[]>([
    {
      id: 'casa',
      titolo: 'Casa',
      nota: [dati?.home_name || 'Senza nome', lingua === 'en' ? 'Inglese' : 'Italiano'].join(' · '),
    },
    {
      id: 'rete',
      titolo: 'Rete dell’hub',
      nota: rete?.primary === 'ethernet' ? 'Ethernet' : rete?.wifi?.ssid ? 'WiFi · ' + rete.wifi.ssid : 'WiFi ed Ethernet',
    },
    { id: 'accesso', titolo: 'Accesso da fuori casa', nota: statoTunnel },
    { id: 'backup', titolo: 'Backup cifrato', nota: 'Scarica o ripristina i dati' },
    {
      id: 'manutenzione',
      titolo: 'Manutenzione',
      nota: info ? 'Versione ' + info.version.version : 'Servizi, aggiornamenti, riavvio',
    },
    { id: 'registro', titolo: 'Registro delle attività', nota: 'Chi ha cambiato cosa' },
  ]);
  const scelta = $derived(parti.find((p) => p.id === parte)!);

  async function carica() {
    dati = (await api.GET('/api/v1/settings')).data!;
    lingua = dati.language === 'en' ? 'en' : 'it';
    info = (await api.GET('/api/v1/system/info')).data!;
    tunnel = (await api.GET('/api/v1/system/tunnel')).data!;
    await leggiRegistro();
  }
  async function leggiRegistro() {
    registro = (await api.GET('/api/v1/system/audit')).data!.items;
  }
  async function salva() {
    const { home_name, location } = dati!;
    dati = (await api.PATCH('/api/v1/settings', { body: { home_name, language: lingua, location } })).data!;
  }
  async function configura() {
    await api.PUT('/api/v1/system/tunnel', { body: { token: token.trim() } });
    token = '';
    tunnel = (await api.GET('/api/v1/system/tunnel')).data!;
  }
  async function scarica() {
    const { data } = await api.POST('/api/v1/system/backup', { body: { passphrase: frase }, parseAs: 'blob' });
    frase = '';
    const a = document.createElement('a');
    a.href = URL.createObjectURL(data!);
    a.download = 'luma-' + new Date().toISOString().slice(0, 10) + '.lumabackup';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
  async function ripristina() {
    const archivio = file![0];
    const { data } = await api.POST('/api/v1/system/restore', {
      params: { header: { 'X-Luma-Backup-Passphrase': frase } },
      headers: { 'Content-Type': 'application/octet-stream' },
      // OpenAPI descrive il binario come stringa. Il serializzatore invia il file intatto.
      body: archivio.name,
      bodySerializer: () => archivio,
    });
    frase = '';
    risultato = data;
  }
  function mostra(leggi: () => Promise<{ data?: unknown }>, domanda?: string) {
    if (domanda && !confirm(domanda)) return;
    esegui(async () => {
      risultato = undefined;
      risultato = (await leggi()).data ?? 'Richiesta inviata.';
    });
  }
  function apri(p: Parte) {
    parte = p;
    risultato = undefined;
    void mostraDettaglio();
  }
  // 90061 secondi diventano "1 g 1 h 1 min"
  function durata(s: number) {
    const g = Math.floor(s / 86400),
      h = Math.floor((s % 86400) / 3600),
      m = Math.floor((s % 3600) / 60);
    return [g && g + ' g', h && h + ' h', m + ' min'].filter(Boolean).join(' ');
  }
</script>

<h1>Sistema</h1>
<Avviso {stato} />
<fieldset class="moduli due-colonne" disabled={stato.occupato}>
  <aside class="colonna">
    {#each parti as p (p.id)}
      <button class="voce" class:scelta={parte === p.id} aria-current={parte === p.id} onclick={() => apri(p.id)}>
        <strong>{p.titolo}</strong>
        <span>{p.nota}</span>
      </button>
    {/each}
  </aside>

  <section class="scheda">
    <div class="testa-scheda">
      <h2 class="titolo">{scelta.titolo}</h2>
      {#if parte === 'registro'}
        <button class="leggero" onclick={() => esegui(leggiRegistro)}>Aggiorna registro</button>
      {/if}
    </div>

    {#if parte === 'casa' && dati}
      <label class="campo">Nome della casa<input bind:value={dati.home_name} /></label>
      <fieldset class="scelte">
        <legend>Lingua</legend>
        <button aria-pressed={lingua === 'it'} onclick={() => (lingua = 'it')}>Italiano</button>
        <button aria-pressed={lingua === 'en'} onclick={() => (lingua = 'en')}>Inglese</button>
      </fieldset>
      <h2 class="sezione">Posizione</h2>
      <p class="nota">Serve al meteo e all’ora del tramonto.</p>
      {#if dati.location}
        <div class="blocco">
          <div class="blocco-titolo">
            <Icon name="sun" size={22} />
            <strong>{dati.location.name || 'Posizione della casa'}</strong>
            <button class="leggero" aria-label="Togli posizione" onclick={() => (dati!.location = null)}>Togli</button>
          </div>
          <div class="griglia-campi">
            <label class="campo">Comune<input bind:value={dati.location.name} /></label>
            <label class="campo">Latitudine<input type="number" step="any" bind:value={dati.location.latitude} /></label>
            <label class="campo">Longitudine<input type="number" step="any" bind:value={dati.location.longitude} /></label>
          </div>
        </div>
      {:else}
        <button class="tratteggio" onclick={() => (dati!.location = { latitude: 0, longitude: 0 })}>
          <Icon name="plus" size={20} />Aggiungi posizione
        </button>
      {/if}
      <div class="azioni piede">
        <button class="primario" onclick={() => esegui(salva, 'Impostazioni salvate.')}>
          <Icon name="check" size={18} />Salva impostazioni
        </button>
      </div>
    {:else if parte === 'rete'}
      <Rete />
    {:else if parte === 'accesso'}
      <p class="nota">
        La console si apre da fuori casa attraverso un tunnel Cloudflare. Il token si copia dal pannello di Cloudflare.
      </p>
      {#if tunnel}
        <p class="fascia" class:neutra={!tunnel.connected}>
          <span class="punto" class:acceso={tunnel.connected} aria-hidden="true"></span><span class="testo">{statoTunnel}</span>
          {#if tunnel.connected}<span class="connessioni">{tunnel.connections} connessioni</span>{/if}
        </p>
      {/if}
      <label class="campo">Nuovo token Cloudflare<input type="password" autocomplete="off" bind:value={token} /></label>
      <div class="azioni piede">
        {#if tunnel?.configured}
          <button
            class="pericolo"
            onclick={() =>
              confirm('Disattivare l’accesso da fuori casa? La connessione potrebbe interrompersi.') &&
              esegui(async () => {
                await api.DELETE('/api/v1/system/tunnel');
                await carica();
              })}
          >
            Disattiva tunnel
          </button>
        {/if}
        <button
          class="primario"
          disabled={!token.trim()}
          onclick={() => confirm('Configurare il tunnel con il nuovo token?') && esegui(configura)}
        >
          Salva token
        </button>
      </div>
    {:else if parte === 'backup'}
      <p class="nota">I dati dell’hub vengono cifrati con una frase scelta da te. Senza la frase il backup non si può ripristinare.</p>
      <label class="campo">
        Frase di protezione (almeno 8 caratteri)<input type="password" autocomplete="new-password" bind:value={frase} />
      </label>
      <div class="blocco">
        <div class="blocco-titolo"><Icon name="package" size={22} /><strong>Scarica un backup</strong></div>
        <p class="nota">Salva un file .lumabackup su questo dispositivo.</p>
        <button disabled={frase.length < 8} onclick={() => esegui(scarica)}>Scarica backup</button>
      </div>
      <div class="blocco">
        <div class="blocco-titolo"><Icon name="repeat" size={22} /><strong>Ripristina da un file</strong></div>
        <p class="nota">Sostituisce i dati dell’hub con quelli del file e riavvia il backend.</p>
        <div class="azioni">
          <input type="file" aria-label="Archivio di backup" accept=".lumabackup" bind:files={file} />
          <button
            class="pericolo"
            disabled={!file?.length || frase.length < 8}
            onclick={() =>
              confirm('Sostituire i dati dell’hub con quelli del backup e riavviare il backend?') && esegui(ripristina)}
          >
            Ripristina backup
          </button>
        </div>
      </div>
    {:else if parte === 'manutenzione'}
      {#if info}
        <dl class="valori">
          <div class="valore"><dt>Versione</dt><dd>{info.version.version}</dd></div>
          <div class="valore"><dt>Acceso da</dt><dd>{durata(info.version.uptime_s)}</dd></div>
          <div class="valore"><dt>MQTT</dt><dd>{info.mqtt_connected ? 'Connesso' : 'Disconnesso'}</dd></div>
          <div class="valore"><dt>Servizio host</dt><dd>{info.hostd_available ? 'Disponibile' : 'Assente'}</dd></div>
          <div class="valore"><dt>Client collegati</dt><dd>{info.websocket_clients}</dd></div>
        </dl>
      {/if}
      <h2 class="sezione">Controlli</h2>
      <p class="nota">La risposta dell’hub compare in fondo alla scheda.</p>
      <div class="azioni">
        <button onclick={() => mostra(() => api.GET('/api/v1/system/host'))}>Risorse</button>
        <button onclick={() => mostra(() => api.GET('/api/v1/system/version'))}>Versione</button>
        <button onclick={() => mostra(() => api.GET('/api/v1/health'))}>Diagnostica</button>
      </div>
      <h2 class="sezione">Aggiornamenti</h2>
      <div class="azioni">
        <button onclick={() => mostra(() => api.GET('/api/v1/system/updates'))}>Cerca aggiornamenti</button>
        <button onclick={() => mostra(() => api.POST('/api/v1/system/updates/apply'), 'Installare gli aggiornamenti?')}>
          Installa aggiornamenti
        </button>
      </div>
      <h2 class="sezione">Servizi</h2>
      <p class="nota">Riavvia un servizio se non risponde.</p>
      <ul class="righe">
        {#each servizi as s (s.name)}
          <li class="riga">
            <div class="testo"><strong>{s.name}</strong><span class="nota">{s.nota}</span></div>
            <button
              class="leggero"
              aria-label="Riavvia {s.name}"
              onclick={() =>
                mostra(
                  () => api.POST('/api/v1/system/services/{name}/restart', { params: { path: { name: s.name } } }),
                  'Riavviare ' + s.name + '?',
                )}
            >
              Riavvia
            </button>
          </li>
        {/each}
      </ul>
      <div class="azioni piede">
        <button
          class="pericolo"
          onclick={() =>
            mostra(() => api.POST('/api/v1/system/shutdown'), 'Spegnere l’hub? Per riaccenderlo servirà accesso fisico.')}
        >
          Spegni hub
        </button>
        <button onclick={() => mostra(() => api.POST('/api/v1/system/reboot'), 'Riavviare l’hub?')}>Riavvia hub</button>
      </div>
    {:else if parte === 'registro'}
      {#each registro as r (r.id)}
        <details class="attivita">
          <summary>
            <Icon name="chevronRight" size={18} />
            <strong>{r.action}</strong>
            <span class="nota">
              {new Date(r.ts).toLocaleString('it')} · {r.actor}{r.target ? ' · ' + r.target : ''}
            </span>
          </summary>
          <pre>{JSON.stringify(r.details, null, 2)}</pre>
        </details>
      {:else}
        <p class="nota">Nessuna attività registrata.</p>
      {/each}
    {/if}

    {#if risultato}
      <div class="blocco risposta">
        <div class="blocco-titolo">
          <strong>Risposta dell’hub</strong>
          <button class="leggero" onclick={() => (risultato = undefined)}>Chiudi</button>
        </div>
        <pre>{JSON.stringify(risultato, null, 2)}</pre>
      </div>
    {/if}
  </section>
</fieldset>

<style>
  .connessioni {
    margin-left: auto;
    font-size: 13px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .attivita {
    padding: 10px 0;
    border-bottom: 1px solid var(--luma-alpha-text-8);
  }
  .attivita > summary {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 10px;
    list-style: none;
  }
  .attivita > summary::-webkit-details-marker {
    display: none;
  }
  .attivita > summary > :global(.icona) {
    align-self: center;
    color: var(--luma-alpha-text-60);
    transition: transform 150ms ease-out;
  }
  .attivita[open] > summary > :global(.icona) {
    transform: rotate(90deg);
  }
  .attivita pre {
    margin-top: 8px;
  }
  .risposta {
    margin-top: 22px;
  }
  .risposta pre {
    max-height: 360px;
    overflow: auto;
  }
</style>
