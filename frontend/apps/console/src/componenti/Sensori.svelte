<script lang="ts">
  // Sensori della casa: valore di adesso e andamento di ogni misura, più la conservazione delle letture.
  import type { S } from '@luma/api-client';
  import { Icon, PERIODI, type NomeIcona, type Periodo, type Punto } from '@luma/ui';
  import { api, stato as diretta } from '../lib/api.svelte';
  import { operazione } from '../lib/operazione.svelte';
  import Andamento from './Andamento.svelte';
  import Avviso from './Avviso.svelte';

  let { capacita, admin }: { capacita: S<'CapabilityOut'>[]; admin: boolean } = $props();

  const ICONE: Record<string, NomeIcona> = {
    temperature: 'climate',
    humidity: 'humidity',
    pressure: 'pressure',
    illuminance: 'light',
    uv_index: 'sun',
    voc_index: 'air',
  };
  const RINFRESCO_MS = 60_000;

  const dispositivi = $derived(
    Object.values(diretta.valore?.devices ?? {}).filter((d) => d.capabilities.some((c) => c in ICONE)),
  );
  const misure = (d: { capabilities: string[] }) => d.capabilities.filter((c) => c in ICONE);
  const info = (nome: string) => capacita.find((c) => c.name === nome);
  // cambia solo se cambiano i sensori, non a ogni lettura
  const richieste = $derived(dispositivi.flatMap((d) => misure(d).map((m) => `${d.id}|${m}`)).join());

  let periodo = $state<Periodo>('24h');
  let punti = $state<Record<string, Punto[]>>({});
  let adesso = $state(Date.now());
  let errore = $state('');

  async function leggi(chiavi: string[], p: Periodo, valido: () => boolean) {
    const a = Date.now();
    const da = new Date(a - PERIODI[p].ore * 3600e3).toISOString();
    try {
      const serie = await Promise.all(
        chiavi.map(async (chiave) => {
          const [device_id, metric] = chiave.split('|');
          const query = { device_id, metric, from: da, to: new Date(a).toISOString(), resolution: PERIODI[p].risoluzione };
          return [chiave, (await api.GET('/api/v1/history', { params: { query } })).data!.points] as const;
        }),
      );
      if (!valido()) return;
      punti = Object.fromEntries(serie);
      adesso = a;
      errore = '';
    } catch (e) {
      if (valido()) errore = (e as Error).message;
    }
  }
  $effect(() => {
    if (!richieste) return;
    const chiavi = richieste.split(',');
    const p = periodo;
    let valido = true;
    const aggiorna = () => leggi(chiavi, p, () => valido);
    void aggiorna();
    const t = setInterval(aggiorna, RINFRESCO_MS);
    return () => {
      valido = false;
      clearInterval(t);
    };
  });

  const testo = (v: unknown, unita?: string | null) =>
    typeof v === 'number' ? `${v.toLocaleString('it', { maximumFractionDigits: 1 })}${unita ? ` ${unita}` : ''}` : '–';
  const estremi = (p: Punto[]) => ({
    min: Math.min(...p.map((x) => x.min ?? x.value)),
    max: Math.max(...p.map((x) => x.max ?? x.value)),
  });

  // --- conservazione ---
  let giorni = $state(180);
  let letture = $state(0);
  const { stato, esegui } = operazione(async () => {
    giorni = (await api.GET('/api/v1/settings')).data!.history_keep_days;
    letture = (await api.GET('/api/v1/history/series')).data!.reduce((somma, s) => somma + s.count, 0);
  });
</script>

{#if dispositivi.length}
  <div class="barra">
    <h2>Sensori</h2>
    <div class="scelte" role="group" aria-label="Periodo">
      {#each Object.entries(PERIODI) as [id, p] (id)}
        <button aria-pressed={periodo === id} onclick={() => (periodo = id as Periodo)}>{p.nome}</button>
      {/each}
    </div>
  </div>
  {#if errore}<p class="errore" role="alert">{errore}</p>{/if}

  {#each dispositivi as d (d.id)}
    <section class="scheda" aria-label="Sensori di {d.name}">
      <div class="testa-scheda">
        <h2 class="titolo">{d.name}</h2>
        <span class="etichetta" class:accesa={d.online}>{d.online ? 'In linea' : 'Non risponde'}</span>
      </div>
      <div class="misure">
        {#each misure(d) as m (m)}
          {@const serie = punti[`${d.id}|${m}`]}
          {@const nome = info(m)?.label ?? m}
          {@const unita = info(m)?.unit}
          <article>
            <header>
              <span class="nome"><Icon name={ICONE[m]} size={18} />{nome}</span>
              {#if serie?.length}
                {@const e = estremi(serie)}
                <span class="estremi">min {testo(e.min)} · max {testo(e.max)}</span>
              {/if}
            </header>
            <strong class="adesso">{testo(d.state[m], unita)}</strong>
            {#if serie?.length}
              <Andamento {nome} {unita} punti={serie} {periodo} a={adesso} />
              <details>
                <summary>Valori</summary>
                <div class="tabella">
                  <table>
                    <thead><tr><th>Quando</th><th>Valore</th><th>Min</th><th>Max</th></tr></thead>
                    <tbody>
                      {#each serie.toReversed() as p (p.ts)}
                        <tr>
                          <td>{new Date(p.ts).toLocaleString('it', { dateStyle: 'short', timeStyle: 'short' })}</td>
                          <td>{testo(p.value)}</td>
                          <td>{testo(p.min)}</td>
                          <td>{testo(p.max)}</td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                </div>
              </details>
            {:else}
              <p class="nota">{serie ? 'Nessuna lettura in questo periodo.' : 'Carico le letture…'}</p>
            {/if}
          </article>
        {/each}
      </div>
    </section>
  {/each}

  {#if admin}
    <section class="scheda conserva">
      <div>
        <h2>Conservazione</h2>
        <p class="nota">
          Ogni lettura resta per i giorni scelti. Le medie di 15 minuti restano almeno un anno, quelle giornaliere sempre.
          {#if letture}Finora {letture.toLocaleString('it')} letture.{/if}
        </p>
        <Avviso {stato} />
      </div>
      <form
        onsubmit={(e) => {
          e.preventDefault();
          void esegui(() => api.PATCH('/api/v1/settings', { body: { history_keep_days: giorni } }), 'Salvato.');
        }}
      >
        <label>Conserva per <input type="number" min="7" max="3650" required bind:value={giorni} /> giorni</label>
        <button disabled={stato.occupato}>Salva</button>
      </form>
    </section>
  {/if}
{/if}

<style>
  .barra {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 16px;
    margin-bottom: 12px;
  }
  .barra > h2,
  .barra > .scelte {
    margin: 0;
  }
  .misure {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr));
    gap: 28px 32px;
  }
  article {
    min-width: 0;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
  }
  .nome {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .nome :global(.icona) {
    color: var(--luma-accent-light);
  }
  .estremi {
    font-size: 12px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
    white-space: nowrap;
  }
  .adesso {
    display: block;
    margin: 2px 0 8px;
    font-size: 28px;
    line-height: 34px;
  }
  .tabella {
    max-height: 240px;
    overflow: auto;
  }
  .conserva,
  .conserva form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }
  .conserva {
    justify-content: space-between;
  }
  .conserva > div {
    flex: 1 1 320px;
  }
  .conserva input {
    width: 5.5em;
  }
</style>
