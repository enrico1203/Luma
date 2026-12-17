<script lang="ts">
  import Rete from '../componenti/Rete.svelte';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';
  import type { S } from '@luma/api-client';

  let info = $state<S<'InfoOut'>>(),
    tunnel = $state<S<'TunnelOut'>>();
  let dati = $state<S<'SettingsOut'>>(),
    lingua = $state<'it' | 'en'>('it');
  let token = $state(''),
    frase = $state(''),
    file = $state<FileList>();
  let risultato = $state<unknown>(),
    registro = $state<S<'AuditOut'>[]>([]);
  const servizi = ['backend', 'web', 'mqtt', 'media', 'voice', 'cloudflared'] as const;
  const { stato, esegui } = operazione(carica);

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
</script>

<h1>Sistema</h1>
<Avviso {stato} />
{#if info}
  <section class="scheda">
    <h2>Hub · {info.version.version}</h2>
    MQTT {info.mqtt_connected ? 'connesso' : 'disconnesso'} · Servizio host {info.hostd_available
      ? 'disponibile'
      : 'assente'} · {info.websocket_clients} client collegati
  </section>
{/if}
{#if dati}
  <section class="scheda">
    <h2>Casa</h2>
    <label class="campo">Nome della casa<input bind:value={dati.home_name} /></label>
    <label class="campo">
      Lingua<select bind:value={lingua}><option value="it">Italiano</option><option value="en">Inglese</option></select>
    </label>
    {#if dati.location}
      <label class="campo">Comune<input bind:value={dati.location.name} /></label>
      <div class="azioni">
        <label>Latitudine<input type="number" step="any" bind:value={dati.location.latitude} /></label>
        <label>Longitudine<input type="number" step="any" bind:value={dati.location.longitude} /></label>
        <button onclick={() => (dati!.location = null)}>Togli posizione</button>
      </div>
    {:else}
      <button onclick={() => (dati!.location = { latitude: 0, longitude: 0 })}>Aggiungi posizione</button>
    {/if}
    <button class="primario" onclick={() => esegui(salva, 'Impostazioni salvate.')}>Salva impostazioni</button>
  </section>
{/if}
<section class="scheda">
  <h2>Rete dell’hub</h2>
  <Rete />
</section>
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <h2>Accesso da fuori casa</h2>
    {#if tunnel}
      <p>{tunnel.connected ? 'Tunnel connesso' : tunnel.configured ? 'Tunnel disconnesso' : 'Tunnel da configurare'}</p>
    {/if}
    <label class="campo">Nuovo token Cloudflare<input type="password" autocomplete="off" bind:value={token} /></label>
    <div class="azioni">
      <button
        disabled={!token.trim()}
        onclick={() => confirm('Configurare il tunnel con il nuovo token?') && esegui(configura)}
      >
        Salva token
      </button>
      {#if tunnel?.configured}<button
          class="pericolo"
          onclick={() =>
            confirm('Disattivare l’accesso da fuori casa? La connessione potrebbe interrompersi.') &&
            esegui(async () => {
              await api.DELETE('/api/v1/system/tunnel');
              await carica();
            })}
        >
          Disattiva tunnel
        </button>{/if}
    </div>
  </section>
  <section class="scheda">
    <h2>Backup cifrato</h2>
    <label class="campo">
      Frase di protezione (almeno 8 caratteri)<input type="password" autocomplete="new-password" bind:value={frase} />
    </label>
    <button disabled={frase.length < 8} onclick={() => esegui(scarica)}>Scarica backup</button>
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
  </section>
  <section class="scheda">
    <h2>Manutenzione</h2>
    <div class="azioni">
      <button onclick={() => mostra(() => api.GET('/api/v1/system/host'))}>Risorse</button>
      <button onclick={() => mostra(() => api.GET('/api/v1/system/version'))}>Versione</button>
      <button onclick={() => mostra(() => api.GET('/api/v1/health'))}>Diagnostica</button>
      <button onclick={() => mostra(() => api.GET('/api/v1/system/updates'))}>Cerca aggiornamenti</button>
      <button onclick={() => mostra(() => api.POST('/api/v1/system/updates/apply'), 'Installare gli aggiornamenti?')}>
        Installa aggiornamenti
      </button>
    </div>
    <div class="azioni">
      {#each servizi as name}
        <button
          onclick={() =>
            mostra(
              () => api.POST('/api/v1/system/services/{name}/restart', { params: { path: { name } } }),
              'Riavviare ' + name + '?',
            )}
        >
          Riavvia {name}
        </button>
      {/each}
    </div>
    <div class="azioni">
      <button onclick={() => mostra(() => api.POST('/api/v1/system/reboot'), 'Riavviare l’hub?')}>Riavvia hub</button>
      <button
        class="pericolo"
        onclick={() =>
          mostra(() => api.POST('/api/v1/system/shutdown'), 'Spegnere l’hub? Per riaccenderlo servirà accesso fisico.')}
      >
        Spegni hub
      </button>
    </div>
    {#if risultato}<pre>{JSON.stringify(risultato, null, 2)}</pre>{/if}
  </section>
  <section class="scheda">
    <h2>Registro delle attività</h2>
    <button onclick={() => esegui(leggiRegistro)}>Aggiorna registro</button>
    {#each registro as r}
      <details>
        <summary>{new Date(r.ts).toLocaleString('it')} · {r.actor} · {r.action} · {r.target ?? ''}</summary>
        <pre>{JSON.stringify(r.details, null, 2)}</pre>
      </details>
    {/each}
  </section>
</fieldset>
