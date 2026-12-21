<script lang="ts">
  // Notifiche dell'hub e pacchi in arrivo.
  import type { S } from '@luma/api-client';
  import { Icon } from '@luma/ui';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

  const stati = {
    in_transito: 'In viaggio',
    in_consegna: 'In consegna',
    consegnato: 'Consegnato',
    problema: 'Problema',
  } as const;
  const vuoto = (): S<'ParcelIn'> => ({ code: '', label: '', carrier: '', status: 'in_transito', eta: null });

  let notifiche = $state<S<'NotificationOut'>[]>([]);
  let pacchi = $state<S<'ParcelOut'>[]>([]);
  let pacco = $state(vuoto());
  let nuovo = $state(false);
  const daLeggere = $derived(notifiche.filter((n) => !n.read).length);
  const { stato, esegui } = operazione(carica);

  // "21 dic, 17:46"
  const quando = (ts: string) =>
    new Date(ts).toLocaleString('it', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  // "lun 22 dic"; a mezzogiorno per non cambiare giorno col fuso
  const giorno = (d: string) =>
    new Date(`${d}T12:00`).toLocaleDateString('it', { weekday: 'short', day: 'numeric', month: 'short' });

  async function carica() {
    notifiche = (await api.GET('/api/v1/notifications')).data!.items;
    pacchi = (await api.GET('/api/v1/parcels')).data!.items;
  }
  function modifica(azione: () => Promise<unknown>) {
    return esegui(async () => {
      await azione();
      await carica();
    });
  }
  async function aggiungi() {
    await api.POST('/api/v1/parcels', { body: { ...pacco, eta: pacco.eta || null } });
    pacco = vuoto();
    nuovo = false;
  }
</script>

<h1>Notifiche e pacchi</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <div class="testa-scheda">
      <h2>Notifiche{#if daLeggere}<span class="etichetta accesa">{daLeggere} da leggere</span>{/if}</h2>
      {#if daLeggere}
        <button class="leggero" onclick={() => modifica(() => api.POST('/api/v1/notifications/read'))}>
          Segna tutte come lette
        </button>
      {/if}
    </div>
    {#each notifiche as n (n.id)}
      <div class="riga notifica" class:nuova={!n.read}>
        <span class="icona-tonda" class:attenzione={n.level === 'warning'}><Icon name="bell" size={20} /></span>
        <div class="testo">
          <strong>{n.title}</strong>
          <span class:errore={n.level === 'warning'}>{n.text}</span>
        </div>
        <time datetime={n.ts}>{quando(n.ts)}</time>
      </div>
    {:else}
      <p class="nota">Nessuna notifica.</p>
    {/each}
    {#if notifiche.length}
      <div class="azioni piede">
        <button
          class="pericolo"
          onclick={() => confirm('Cancellare tutte le notifiche?') && modifica(() => api.DELETE('/api/v1/notifications'))}
        >
          Cancella tutte
        </button>
      </div>
    {/if}
  </section>

  <section class="scheda">
    <div class="testa-scheda"><h2>Pacchi</h2></div>
    {#each pacchi as p (p.id)}
      {@const params = { path: { parcel_id: p.id } }}
      {@const nome = p.label || p.code}
      <div class="blocco">
        <div class="blocco-titolo">
          <Icon name="package" size={22} />
          <strong>{nome}</strong>
          <button class="leggero pericolo" aria-label="Elimina {nome}" onclick={() => modifica(() => api.DELETE('/api/v1/parcels/{parcel_id}', { params }))}>
            Elimina
          </button>
        </div>
        <p class="dettagli nota">
          {[p.carrier, p.label ? p.code : '', p.eta ? `Previsto ${giorno(p.eta)}` : ''].filter(Boolean).join(' · ')}
        </p>
        <div class="scelte" role="group" aria-label="Stato di {nome}">
          {#each Object.entries(stati) as [k, v]}
            <button
              aria-pressed={p.status === k}
              onclick={() =>
                modifica(() =>
                  api.PATCH('/api/v1/parcels/{parcel_id}', { params, body: { status: k as S<'ParcelOut'>['status'] } }),
                )}
            >
              {v}
            </button>
          {/each}
        </div>
      </div>
    {:else}
      <p class="nota">Nessun pacco in arrivo.</p>
    {/each}

    {#if nuovo}
      <form
        class="blocco"
        onsubmit={(e) => {
          e.preventDefault();
          modifica(aggiungi);
        }}
      >
        <div class="blocco-titolo">
          <Icon name="plus" size={22} />
          <strong>Nuovo pacco</strong>
        </div>
        <div class="griglia-campi">
          <label class="campo">Codice di tracciamento<input bind:value={pacco.code} required minlength="3" /></label>
          <label class="campo">Descrizione<input placeholder="Facoltativa" bind:value={pacco.label} /></label>
          <label class="campo">Corriere<input bind:value={pacco.carrier} /></label>
          <label class="campo">Previsto<input type="date" bind:value={pacco.eta} /></label>
        </div>
        <div class="azioni piede">
          <button type="button" onclick={() => ((nuovo = false), (pacco = vuoto()))}>Annulla</button>
          <button class="primario" type="submit"><Icon name="check" size={18} />Aggiungi pacco</button>
        </div>
      </form>
    {:else}
      <button class="tratteggio" onclick={() => (nuovo = true)}><Icon name="plus" size={20} />Aggiungi pacco</button>
    {/if}
  </section>
</fieldset>

<style>
  .testa-scheda > h2 {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
  }
  .notifica {
    align-items: start;
  }
  /* letta: icona grigia; da leggere: arancio con un pallino; avviso: rossa */
  .icona-tonda {
    position: relative;
    background: var(--luma-alpha-text-8);
    color: var(--luma-alpha-text-60);
  }
  .nuova .icona-tonda {
    background: var(--luma-alpha-accent-18);
    color: var(--luma-accent-light);
  }
  .icona-tonda.attenzione {
    background: var(--luma-alpha-accent-red-25);
    color: var(--luma-accent-red);
  }
  .nuova .icona-tonda::after {
    content: '';
    position: absolute;
    top: 0;
    right: 0;
    width: 10px;
    height: 10px;
    border-radius: 999px;
    background: var(--luma-accent);
    box-shadow: 0 0 0 2px var(--luma-surface);
  }
  .testo > strong {
    font-weight: 600;
  }
  .nuova .testo > strong {
    font-weight: 800;
  }
  .testo > span.errore {
    color: var(--luma-accent-red);
  }
  time {
    flex: none;
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }
  .dettagli {
    margin: -6px 0 12px;
  }
  .blocco-titolo > strong {
    overflow-wrap: anywhere;
  }
  form.blocco .piede {
    margin-top: 4px;
  }
  @media (max-width: 500px) {
    .notifica {
      flex-wrap: wrap;
    }
    time {
      width: 100%;
      padding-left: 56px;
    }
  }
</style>
