<script lang="ts">
  // Notifiche dell'hub e pacchi in arrivo.
  import type { S } from '@luma/api-client';
  import { api } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Avviso from '../componenti/Avviso.svelte';

  const stati = {
    in_transito: 'In viaggio',
    in_consegna: 'In consegna',
    consegnato: 'Consegnato',
    problema: 'Problema con la consegna',
  } as const;
  const vuoto = (): S<'ParcelIn'> => ({ code: '', label: '', carrier: '', status: 'in_transito', eta: null });

  let notifiche = $state<S<'NotificationOut'>[]>([]);
  let pacchi = $state<S<'ParcelOut'>[]>([]);
  let pacco = $state(vuoto());
  const { stato, esegui } = operazione(carica);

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
  }
</script>

<h1>Notifiche e pacchi</h1>
<Avviso {stato} />
<fieldset class="moduli" disabled={stato.occupato}>
  <section class="scheda">
    <h2>Notifiche</h2>
    {#if notifiche.length}
      <div class="azioni">
        <button onclick={() => modifica(() => api.POST('/api/v1/notifications/read'))}>Segna tutte come lette</button>
        <button
          class="pericolo"
          onclick={() => confirm('Cancellare tutte le notifiche?') && modifica(() => api.DELETE('/api/v1/notifications'))}
        >
          Cancella tutte
        </button>
      </div>
    {/if}
    <table>
      <tbody>
        {#each notifiche as n (n.id)}
          <tr class:nuova={!n.read}>
            <td>{new Date(n.ts).toLocaleString('it')}</td>
            <td>{n.title}</td>
            <td class:errore={n.level === 'warning'}>{n.text}</td>
          </tr>
        {:else}<tr><td>Nessuna notifica.</td></tr>{/each}
      </tbody>
    </table>
  </section>
  <section class="scheda">
    <h2>Pacchi</h2>
    {#each pacchi as p (p.id)}
      {@const params = { path: { parcel_id: p.id } }}
      <div class="azioni">
        <strong>{p.label || p.code}</strong>
        <span>{p.carrier} {p.label ? p.code : ''}</span>
        <select
          aria-label="Stato di {p.label || p.code}"
          value={p.status}
          onchange={(e) => {
            const status = e.currentTarget.value as S<'ParcelOut'>['status'];
            modifica(() => api.PATCH('/api/v1/parcels/{parcel_id}', { params, body: { status } }));
          }}
        >
          {#each Object.entries(stati) as [k, v]}<option value={k}>{v}</option>{/each}
        </select>
        <button onclick={() => modifica(() => api.DELETE('/api/v1/parcels/{parcel_id}', { params }))}>Elimina</button>
      </div>
    {:else}<p>Nessun pacco.</p>{/each}
    <form
      class="azioni"
      onsubmit={(e) => {
        e.preventDefault();
        modifica(aggiungi);
      }}
    >
      <input aria-label="Codice di tracciamento" placeholder="Codice di tracciamento" bind:value={pacco.code} required minlength="3" />
      <input aria-label="Descrizione" placeholder="Descrizione" bind:value={pacco.label} />
      <input aria-label="Corriere" placeholder="Corriere" bind:value={pacco.carrier} />
      <label>Previsto <input type="date" bind:value={pacco.eta} /></label>
      <button type="submit">Aggiungi pacco</button>
    </form>
  </section>
</fieldset>

<style>
  .nuova {
    font-weight: 700;
  }
</style>
