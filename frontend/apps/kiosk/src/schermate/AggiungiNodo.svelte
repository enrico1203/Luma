<script lang="ts">
  // Aggiungi un nodo, in tre passi:
  // 1. il nodo acceso in casa compare con il codice mostrato sul suo e-ink:
  //    si controlla che coincida e si sceglie come comunica;
  // 2. si scelgono i sensori (o i moduli) da attivare;
  // 3. si dà un nome e si conferma. La configurazione segue
  //    contracts/schemas/node-config.schema.json.
  import { onDestroy } from 'svelte';
  import { Scheda, Interruttore, Pulsante, Icon, SelettoreSegmenti, Tastiera, Campo, type NomeIcona } from '@luma/ui';
  import type { PendingNode } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';
  import { nav } from '../lib/navigazione.svelte';
  import { fotoNodo } from '../lib/immagini';

  interface Props {
    attiva: boolean;
  }
  let { attiva }: Props = $props();

  let passo = $state<1 | 2 | 3 | 4>(1);
  let trovati = $state<PendingNode[]>([]);
  let cercando = $state(false);
  let scelto = $state<PendingNode | null>(null);
  let collegamento = $state<'mqtt' | 'lora'>('mqtt');
  let nome = $state('');
  let invio = $state(false);
  let errore = $state<string | null>(null);

  const sensoriDisponibili: Array<{ id: string; nome: string; icona: NomeIcona }> = [
    { id: 'temperature', nome: 'Temperatura', icona: 'climate' },
    { id: 'humidity', nome: 'Umidità', icona: 'humidity' },
    { id: 'pressure', nome: 'Pressione', icona: 'pressure' },
    { id: 'illuminance', nome: 'Luce', icona: 'light' },
    { id: 'uv_index', nome: 'Raggi UV', icona: 'sun' },
    { id: 'voc_index', nome: 'Qualità aria', icona: 'air' },
  ];
  let sensori = $state<Record<string, boolean>>({
    temperature: true,
    humidity: true,
    pressure: true,
    illuminance: true,
    uv_index: false,
    voc_index: true,
  });
  let moduli = $state({ eink: true, camera: false, lora_gateway: false });

  const ponte = $derived(Object.values(luma.stato?.nodes ?? {}).find((n) => n.modules?.lora_gateway === 'ok' || n.modules?.lora_gateway === 'error'));

  async function cerca() {
    cercando = true;
    try {
      trovati = (await luma.client.nodes.pending()).items;
      if (!scelto && trovati.length) seleziona(trovati[0]);
    } catch {
      trovati = [];
    }
    cercando = false;
  }

  function seleziona(p: PendingNode) {
    scelto = p;
    collegamento = p.hardware.lora && ponte && !p.hardware.camera ? 'lora' : 'mqtt';
    moduli = { eink: p.hardware.eink, camera: p.hardware.camera, lora_gateway: p.hardware.lora && !ponte };
    nome = `Nodo ${Object.keys(luma.stato?.nodes ?? {}).length + 1}`;
  }

  // Si cerca finché il passo 1 è aperto.
  $effect(() => {
    if (!attiva || passo !== 1) return;
    cerca();
    const t = setInterval(cerca, 3000);
    return () => clearInterval(t);
  });

  function ricomincia() {
    passo = 1;
    scelto = null;
    errore = null;
  }

  $effect(() => {
    if (!attiva && passo === 4) ricomincia();
  });

  async function conferma() {
    if (!scelto) return;
    invio = true;
    errore = null;
    const config = {
      rev: 1,
      name: nome.trim().slice(0, 32),
      uplink: collegamento === 'lora' && ponte ? { type: 'lora', gateway: ponte.id } : { type: 'mqtt' },
      modules: {
        env_hat: {
          enabled: scelto.hardware.env_hat && Object.values(sensori).some(Boolean),
          sensors: sensoriDisponibili.filter((s) => sensori[s.id]).map((s) => s.id),
          interval_s: 60,
        },
        eink: { enabled: scelto.hardware.eink && moduli.eink, page: 'normal' },
        camera: { enabled: scelto.hardware.camera && moduli.camera },
        lora_gateway: { enabled: scelto.hardware.lora && moduli.lora_gateway },
      },
    };
    try {
      await luma.client.nodes.confirm(scelto.id, { code: scelto.code, config });
      passo = 4;
    } catch (e) {
      errore = (e as Error).message || 'Nodo non aggiunto';
    }
    invio = false;
  }

  const sottotitolo = $derived(
    passo === 1
      ? 'Passo 1 di 3, controlla il codice sul nodo'
      : passo === 2
        ? scelto?.hardware.env_hat
          ? 'Passo 2 di 3, scegli i sensori da attivare'
          : 'Passo 2 di 3, scegli cosa attivare'
        : passo === 3
          ? 'Passo 3 di 3, dai un nome al nodo'
          : 'Configurazione inviata',
  );
  const descrizioneNodo = $derived(
    scelto ? `${scelto.model.replace('Raspberry ', '')}, ${collegamento === 'lora' ? 'via LoRa' : 'via WiFi'}` : 'Nessun nodo trovato',
  );

  onDestroy(() => {});
</script>

<div class="aggiungi">
  <div class="testata">
    <div>
      <h1 class="luma-titolo">Aggiungi un nodo</h1>
      <p class="luma-sottotitolo">{sottotitolo}</p>
    </div>
  </div>

  <div class="pannelli">
    <div class="foto">
      <img src={fotoNodo} alt="" width="280" height="396" />
      <div class="foto-testo">
        <strong>LUMA Node</strong>
        <span>{descrizioneNodo}</span>
      </div>
    </div>

    <div class="destra">
      {#if passo === 1}
        {#if !scelto}
          <Scheda style="height:332px;display:flex;flex-direction:column;justify-content:center;gap:12px">
            <div class="attesa" aria-live="polite">
              <span class="onde" aria-hidden="true"><Icon name="radio" size={32} /></span>
              <strong>{cercando ? 'Cerco i nodi in casa…' : 'Nessun nodo trovato'}</strong>
              <p>Accendi il nodo vicino all’hub, con il WiFi di casa configurato. Quando lo trovo compare qui, con lo stesso codice del suo display.</p>
            </div>
          </Scheda>
        {:else}
          <Scheda style="height:332px;display:flex;flex-direction:column;gap:20px">
            {#if trovati.length > 1}
              <div class="scelte">
                {#each trovati as p (p.id)}
                  <button type="button" class="scelta" class:attiva={scelto.id === p.id} onclick={() => seleziona(p)}>{p.hostname ?? p.model}</button>
                {/each}
              </div>
            {/if}
            <div>
              <span class="luma-etichetta">Codice sul display del nodo</span>
              <div class="codice" aria-label="Codice {scelto.code.split('').join(' ')}">
                {#each scelto.code.split('') as c, i (i)}
                  <span>{c}</span>
                {/each}
              </div>
            </div>
            <div class="collegamento">
              <span class="luma-etichetta">Come comunica</span>
              <SelettoreSegmenti
                label="Collegamento"
                segmenti={scelto.hardware.lora ? [{ id: 'mqtt', label: 'WiFi di casa' }, { id: 'lora', label: 'Solo LoRa' }] : [{ id: 'mqtt', label: 'WiFi di casa' }]}
                valore={collegamento}
                onchange={(v) => (collegamento = v as 'mqtt' | 'lora')}
              />
              {#if collegamento === 'lora'}
                <p class="nota">
                  {ponte ? `Passa da ${ponte.name}. Il WiFi del nodo si spegne dopo la prima conferma via radio.` : 'Serve prima un nodo con il ponte LoRa attivo.'}
                </p>
              {/if}
            </div>
          </Scheda>
        {/if}
      {:else if passo === 2}
        <div class="griglia">
          {#if scelto?.hardware.env_hat}
            {#each sensoriDisponibili as s (s.id)}
              <Scheda style="height:100px;display:flex;align-items:center;justify-content:space-between">
                <span class="sens"><span class="ic"><Icon name={s.icona} /></span>{s.nome}</span>
                <Interruttore checked={sensori[s.id]} label={s.nome} onchange={(v) => (sensori[s.id] = v)} />
              </Scheda>
            {/each}
          {/if}
          {#if scelto?.hardware.eink}
            <Scheda style="height:100px;display:flex;align-items:center;justify-content:space-between">
              <span class="sens"><span class="ic"><Icon name="settings" /></span>Display e-ink</span>
              <Interruttore checked={moduli.eink} label="Display e-ink" onchange={(v) => (moduli.eink = v)} />
            </Scheda>
          {/if}
          {#if scelto?.hardware.camera}
            <Scheda style="height:100px;display:flex;align-items:center;justify-content:space-between">
              <span class="sens"><span class="ic"><Icon name="camera" /></span>Telecamera</span>
              <Interruttore checked={moduli.camera} label="Telecamera" onchange={(v) => (moduli.camera = v)} />
            </Scheda>
          {/if}
          {#if scelto?.hardware.lora && collegamento === 'mqtt'}
            <Scheda style="height:100px;display:flex;align-items:center;justify-content:space-between">
              <span class="sens"><span class="ic"><Icon name="radio" /></span>Ponte LoRa</span>
              <Interruttore checked={moduli.lora_gateway} label="Ponte LoRa" onchange={(v) => (moduli.lora_gateway = v)} />
            </Scheda>
          {/if}
        </div>
      {:else if passo === 3}
        <div class="nome-passo">
          <Campo etichetta="Nome del nodo" valore={nome} attivo errore={errore} />
          <Tastiera bind:valore={nome} lunghezzaMax={32} invio="Aggiungi" invioAttivo={!!nome.trim() && !invio} oninvio={conferma} />
        </div>
      {:else}
        <Scheda style="height:332px;display:flex;flex-direction:column;justify-content:center;gap:12px">
          <div class="attesa">
            <span class="fatto" aria-hidden="true"><Icon name="check" size={32} /></span>
            <strong>{nome} aggiunto</strong>
            <p>
              Il nodo riceve identità e configurazione. Finché non conferma, nella console compare come “in attesa”.
              {collegamento === 'lora' ? 'Via LoRa può servire un minuto.' : ''}
            </p>
          </div>
        </Scheda>
      {/if}

      <div class="azioni">
        {#if passo === 4}
          <Pulsante onclick={ricomincia}>Aggiungi un altro nodo</Pulsante>
          <Pulsante variante="primario" onclick={() => (nav.impostazioni = 'menu')}>Fine</Pulsante>
        {:else}
          <Pulsante onclick={() => (passo === 1 ? (nav.impostazioni = 'menu') : (passo = (passo - 1) as 1 | 2))}>Indietro</Pulsante>
          {#if passo < 3}
            <Pulsante
              variante="primario"
              disabled={!scelto || (passo === 1 && collegamento === 'lora' && !ponte)}
              onclick={() => (passo = (passo + 1) as 2 | 3)}
            >
              Avanti
            </Pulsante>
          {:else}
            <Pulsante variante="primario" attesa={invio} disabled={!nome.trim()} onclick={conferma}>Aggiungi</Pulsante>
          {/if}
        {/if}
      </div>
    </div>
  </div>
</div>

<style>
  .aggiungi {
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
  .foto {
    position: relative;
    width: 280px;
    height: 396px;
    border-radius: 24px;
    overflow: hidden;
    flex: none;
  }
  .foto img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  /* testo sulla foto chiara del nodo: sempre scuro */
  .foto-testo {
    position: absolute;
    left: 20px;
    bottom: 20px;
    display: flex;
    flex-direction: column;
    gap: 2px;
    color: var(--luma-su-accento);
  }
  .foto-testo strong {
    font-size: 20px;
    font-weight: 700;
    line-height: 25px;
  }
  .foto-testo span {
    font-size: 14px;
  }
  .destra {
    width: 572px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .griglia {
    height: 332px;
    display: grid;
    grid-template-columns: 278px 278px;
    grid-auto-rows: 100px;
    gap: 16px;
    overflow-y: auto;
    scrollbar-width: none;
  }
  .nome-passo {
    height: 332px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .sens {
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 16px;
    font-weight: 700;
  }
  .ic {
    color: var(--luma-accent);
  }
  .azioni {
    display: flex;
    justify-content: space-between;
  }
  .attesa {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    text-align: center;
    padding: 0 30px;
  }
  .attesa strong {
    font-size: 20px;
    font-weight: 700;
  }
  .attesa p {
    font-size: 15px;
    line-height: 22px;
    color: var(--luma-alpha-text-70);
  }
  .onde {
    color: var(--luma-accent);
    animation: pulsa 1.2s ease-in-out infinite alternate;
  }
  .fatto {
    width: 64px;
    height: 64px;
    border-radius: 50%;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    display: grid;
    place-items: center;
  }
  @keyframes pulsa {
    from {
      transform: scale(0.9);
      opacity: 0.5;
    }
    to {
      transform: scale(1.1);
      opacity: 1;
    }
  }
  .codice {
    margin-top: 10px;
    display: flex;
    gap: 12px;
  }
  .codice span {
    width: 64px;
    height: 76px;
    border-radius: 16px;
    background: var(--luma-bg);
    display: grid;
    place-items: center;
    font-size: 40px;
    font-weight: 800;
  }
  .collegamento {
    display: flex;
    flex-direction: column;
    gap: 10px;
    align-items: flex-start;
  }
  .nota {
    font-size: 13px;
    color: var(--luma-alpha-text-70);
  }
  .scelte {
    display: flex;
    gap: 8px;
  }
  .scelta {
    height: 40px;
    padding: 0 14px;
    border-radius: 20px;
    background: var(--luma-bg);
    font-size: 14px;
    font-weight: 600;
  }
  .scelta.attiva {
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
</style>
