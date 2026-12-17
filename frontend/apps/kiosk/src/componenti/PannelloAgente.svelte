<script lang="ts">
  // Luma Agent sul display: il dialogo in alto, la tastiera in basso.
  // Le frasi arrivano anche dal microfono dell'hub, dopo "Hey Luma".
  // Dopo dieci minuti di inattività la prossima apertura inizia una conversazione nuova.
  import { untrack } from 'svelte';
  import { Campo, Conversazione, Dialogo, Foglio, Pulsante, Tastiera } from '@luma/ui';
  import type { VoiceEvent } from '@luma/api-client';
  import { luma } from '../lib/luma.svelte';

  let { aperto = $bindable(), onvoce }: { aperto: boolean; onvoce: () => void } = $props();

  const DURATA = 10 * 60 * 1000;
  const esempi = ['Spegni le luci', 'Che tempo fa domani?', 'Crea una routine per la sera'];

  let id = '';
  let ultimoUso = 0;
  let apertoDallaVoce = false;
  let testo = $state('');
  let conversazione = $state.raw(nuova());

  function nuova() {
    id = '';
    return new Conversazione({
      invia: async (frase) => {
        id ||= (await luma.client.agent.create()).id;
        return luma.client.agent.send(id, frase);
      },
      decidi: (decisione) => luma.client.agent.confirm(id, decisione),
    });
  }

  const ascolto = $derived(luma.voce?.phase === 'listening');
  const suggerimento = $derived(luma.stato?.system.voice?.status === 'ok' ? 'Scrivi, oppure di’ “Hey Luma”' : 'Scrivi a Luma');

  $effect(() => {
    if (aperto) untrack(riprendi);
  });
  $effect(() => {
    const voce = luma.voce;
    if (voce) untrack(() => senti(voce));
  });

  function riprendi() {
    if (Date.now() - ultimoUso > DURATA) conversazione = nuova();
  }

  /** Il pannello aperto da "Hey Luma" si richiude se poi nessuno parla. */
  function senti(voce: VoiceEvent) {
    if (voce.phase === 'idle') {
      if (apertoDallaVoce) aperto = false;
      return;
    }
    apertoDallaVoce = voce.phase === 'listening' && (apertoDallaVoce || !aperto);
    onvoce();
    riprendi();
    aperto = true;
    if (voce.text && !conversazione.occupata) void invia(voce.text);
  }

  async function invia(frase: string) {
    testo = '';
    ultimoUso = Date.now();
    await conversazione.invia(frase.trim());
    ultimoUso = Date.now();
  }
</script>

<Foglio {aperto} onchiudi={() => (aperto = false)} titolo="Luma" altezza={572}>
  {#snippet azioni()}
    <Pulsante disabled={conversazione.occupata} onclick={() => (conversazione = nuova())}>Nuova conversazione</Pulsante>
  {/snippet}
  {#if aperto}
    <div class="pannello">
      <div class="dialogo">
        {#if conversazione.voci.length}
          <Dialogo {conversazione} />
        {:else}
          <div class="esempi">
            {#each esempi as e (e)}<Pulsante onclick={() => invia(e)}>{e}</Pulsante>{/each}
          </div>
        {/if}
      </div>
      <Campo etichetta={ascolto ? 'Ti ascolto…' : suggerimento} valore={testo} attivo />
      <Tastiera
        bind:valore={testo}
        lunghezzaMax={500}
        invio="Invia"
        invioAttivo={!!testo.trim() && !conversazione.occupata}
        oninvio={() => invia(testo)}
      />
    </div>
  {/if}
</Foglio>

<style>
  .pannello {
    height: 100%;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .dialogo {
    flex: 1;
    min-height: 0;
  }
  .esempi {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
</style>
