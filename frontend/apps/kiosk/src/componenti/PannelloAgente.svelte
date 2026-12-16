<script lang="ts">
  // Luma Agent sul display: il dialogo in alto, la tastiera in basso.
  // Dopo dieci minuti di inattività la prossima apertura inizia una conversazione nuova.
  import { Campo, Conversazione, Dialogo, Foglio, Pulsante, Tastiera } from '@luma/ui';
  import { luma } from '../lib/luma.svelte';

  let { aperto, onchiudi }: { aperto: boolean; onchiudi: () => void } = $props();

  const DURATA = 10 * 60 * 1000;
  const esempi = ['Spegni le luci', 'Che tempo fa domani?', 'Crea una routine per la sera'];

  let id = '';
  let ultimoUso = 0;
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

  $effect(() => {
    if (aperto && Date.now() - ultimoUso > DURATA) conversazione = nuova();
  });

  async function invia(frase: string) {
    testo = '';
    ultimoUso = Date.now();
    await conversazione.invia(frase.trim());
    ultimoUso = Date.now();
  }
</script>

<Foglio {aperto} {onchiudi} titolo="Luma" altezza={572}>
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
      <Campo etichetta="Scrivi a Luma" valore={testo} attivo />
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
