<script lang="ts">
  // Clima: dati del nodo con i sensori (di solito il nodo in giardino).
  // La misura scelta sta nella scheda grande con il suo grafico; toccandone un'altra si scambiano.
  import { PERIODI, Scheda, Icon, SelettoreSegmenti, type NomeIcona, type Periodo } from '@luma/ui';
  import type { Device, HistoryPoint } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { orologio } from '../lib/orologio.svelte';
  import { fa, gradi, numero } from '../lib/formato';
  import { aria, luce, pressioneTendenza, segnale, umidita, uv } from '../lib/sensori';
  import Grafico from '../componenti/Grafico.svelte';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  const sensore = $derived.by((): Device | undefined => {
    const dev = Object.values(luma.stato?.devices ?? {});
    const scelto = nav.riferimento?.id ? luma.stato?.devices?.[nav.riferimento.id] : undefined;
    if (scelto?.capabilities.includes('temperature')) return scelto;
    return dev.find((d) => d.capabilities.includes('temperature'));
  });
  const st = $derived(sensore?.state ?? {});
  const nodo = $derived(sensore?.source.node_id ? luma.stato?.nodes?.[sensore.source.node_id] : undefined);

  let periodo = $state<Periodo>('24h');
  let scelta = $state('temperature');
  const metrica = $derived(sensore?.capabilities.includes(scelta) ? scelta : 'temperature');
  let punti = $state<HistoryPoint[]>([]);
  let errore = $state(false);
  // "adesso" del grafico: si aggiorna con i dati, non a ogni minuto
  let adessoGrafico = $state(new Date());

  let richiesta = 0;
  async function carica(id: string, metric: string, p: Periodo) {
    const corrente = ++richiesta;
    const a = new Date();
    const da = new Date(a.getTime() - PERIODI[p].ore * 3600000);
    try {
      const h = await luma.client.history({
        device_id: id,
        metric,
        from: da.toISOString(),
        to: a.toISOString(),
        resolution: PERIODI[p].risoluzione,
      });
      if (corrente !== richiesta) return;
      punti = h.points;
      adessoGrafico = a;
      errore = false;
    } catch {
      if (corrente === richiesta) errore = true;
    }
  }

  $effect(() => {
    const id = sensore?.id;
    const p = periodo;
    const m = metrica;
    if (!attiva || !id) return;
    punti = [];
    errore = false;
    carica(id, m, p);
    const t = setInterval(() => carica(id, m, p), 5 * 60000);
    return () => {
      richiesta++;
      clearInterval(t);
    };
  });

  const estremi = $derived.by(() => {
    if (!punti.length) return null;
    const max = Math.max(...punti.map((p) => p.max ?? p.value));
    const min = Math.min(...punti.map((p) => p.min ?? p.value));
    return { max, min };
  });

  function misura(valore: number | undefined, unita: string) {
    return valore == null ? '–' : numero(valore) + unita;
  }

  interface Tessera {
    /** capacità del sensore, oppure `segnale` */
    id: string;
    icona: NomeIcona;
    etichetta: string;
    valore: string;
    nota: string;
    /** unità sull'asse del grafico e ampiezza minima della scala */
    asse?: string;
    ampiezza?: number;
  }
  const misure = $derived.by((): Tessera[] => {
    const out: Tessera[] = [];
    const c = sensore?.capabilities ?? [];
    out.push({ id: 'temperature', icona: 'climate', etichetta: 'Temperatura', valore: gradi(st.temperature), nota: '', asse: '°', ampiezza: 6 });
    if (c.includes('humidity')) out.push({ id: 'humidity', asse: '%', ampiezza: 10, icona: 'humidity', etichetta: 'Umidità', valore: misura(st.humidity, '%'), nota: umidita(st.humidity) });
    if (c.includes('pressure'))
      out.push({ id: 'pressure', ampiezza: 6, icona: 'pressure', etichetta: 'Pressione', valore: misura(st.pressure, ' hPa'), nota: pressioneTendenza(st.pressure_trend) });
    if (c.includes('illuminance'))
      out.push({ id: 'illuminance', icona: 'light', etichetta: 'Luce', valore: misura(st.illuminance, ' lux'), nota: luce(st.illuminance) });
    if (c.includes('uv_index')) out.push({ id: 'uv_index', ampiezza: 3, icona: 'sun', etichetta: 'UV', valore: misura(st.uv_index, ''), nota: uv(st.uv_index) });
    if (c.includes('voc_index'))
      out.push({ id: 'voc_index', ampiezza: 50, icona: 'air', etichetta: 'Qualità aria', valore: aria(st.voc_index) || '–', nota: st.voc_index == null ? '' : `Indice VOC ${numero(st.voc_index)}` });
    if (nodo) {
      if (nodo.uplink === 'lora')
        out.push({ id: 's', icona: 'radio', etichetta: 'Segnale LoRa', valore: nodo.rssi != null ? `−${Math.abs(nodo.rssi)} dBm` : '–', nota: segnale(nodo.rssi) });
      else out.push({ id: 's', icona: 'wifi', etichetta: 'Segnale WiFi', valore: nodo.rssi != null ? `−${Math.abs(nodo.rssi)} dBm` : '–', nota: nodo.online ? 'In linea' : 'Non risponde' });
    }
    return out;
  });
  const principale = $derived(misure.find((m) => m.id === metrica) ?? misure[0]);
  const tessere = $derived(misure.filter((m) => m !== principale).slice(0, 6));
  const estremo = (v: number) => (principale.id === 'temperature' ? gradi(v) : numero(v) + (principale.asse ?? ''));
</script>

<div class="clima">
  {#if !sensore}
    <h1 class="luma-titolo">Clima</h1>
    <p class="luma-sottotitolo">Nessun sensore collegato. Si aggiunge da Impostazioni, Aggiungi un nodo.</p>
  {:else}
    <div class="testata">
      <div>
        <h1 class="luma-titolo">{sensore.name}</h1>
        <p class="luma-sottotitolo">{sensore.online ? `Aggiornato ${fa(orologio.adesso, sensore.updated_at)}` : 'Il nodo non risponde'}</p>
      </div>
      <SelettoreSegmenti
        label="Periodo"
        segmenti={[
          { id: '24h', label: '24 ore' },
          { id: '7g', label: '7 giorni' },
          { id: '30g', label: '30 giorni' },
        ]}
        valore={periodo}
        onchange={(v) => (periodo = v as Periodo)}
      />
    </div>
    <div class="dati">
      <Scheda style="width:426px;height:396px;display:flex;flex-direction:column;justify-content:space-between">
        <div class="valore">
          <div>
            <div class="etichetta"><span class="ic"><Icon name={principale.icona} size={18} /></span>{principale.etichetta}</div>
            <div class="grande" class:lungo={principale.valore.length > 6}>{principale.valore}</div>
          </div>
          {#if estremi}
            <div class="estremi">
              <span>Max {estremo(estremi.max)}</span>
              <span>Min {estremo(estremi.min)}</span>
            </div>
          {/if}
        </div>
        {#if errore && !punti.length}
          <p class="nota-grafico">Storico non disponibile</p>
        {:else}
          <Grafico {punti} {periodo} adesso={adessoGrafico} nome={principale.etichetta} unita={principale.asse} ampiezza={principale.ampiezza} />
        {/if}
      </Scheda>
      <div class="tessere">
        {#each tessere as t (t.id)}
          <button type="button" class="tocca" disabled={!sensore.capabilities.includes(t.id)} aria-label="Mostra il grafico: {t.etichetta}" onclick={() => (scelta = t.id)}>
          <Scheda pad={0} style="width:205px;height:121px;padding:16px 20px;display:flex;flex-direction:column;justify-content:space-between">
            <div class="etichetta"><span class="ic"><Icon name={t.icona} size={18} /></span>{t.etichetta}</div>
            <div>
              <div class="medio">{t.valore}</div>
              <div class="nota">{t.nota}</div>
            </div>
          </Scheda>
          </button>
        {/each}
      </div>
    </div>
  {/if}
</div>

<style>
  .clima {
    position: absolute;
    inset: 0;
    padding: 20px 36px 0;
  }
  .testata {
    display: flex;
    justify-content: space-between;
    align-items: center;
    height: 64px;
  }
  .testata p {
    margin-top: 2px;
  }
  .dati {
    display: flex;
    gap: 16px;
    margin-top: 16px;
  }
  .valore {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
  }
  .etichetta {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
    line-height: 18px;
    color: var(--luma-alpha-text-70);
  }
  .ic {
    color: var(--luma-accent);
  }
  .grande {
    margin-top: 4px;
    font-size: 64px;
    font-weight: 800;
    line-height: 81px;
    letter-spacing: -0.01em;
  }
  .grande.lungo {
    font-size: 44px;
  }
  .tocca {
    display: block;
    text-align: left;
    border-radius: 24px;
  }
  .estremi {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-alpha-text-85);
    padding-bottom: 2px;
  }
  .tessere {
    display: grid;
    grid-template-columns: 205px 205px;
    grid-auto-rows: 121px;
    gap: 16px;
  }
  .medio {
    font-size: 24px;
    font-weight: 700;
    line-height: 30px;
  }
  .nota {
    min-height: 16px;
    font-size: 13px;
    font-weight: 500;
    line-height: 16px;
    color: var(--luma-alpha-text-70);
  }
  .nota-grafico {
    color: var(--luma-alpha-text-70);
  }
</style>
