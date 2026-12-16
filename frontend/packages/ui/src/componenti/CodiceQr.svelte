<script lang="ts">
  // Il contenuto può essere un codice monouso. Generazione locale senza servizi esterni.
  let { testo, etichetta, lato = 196 }: { testo: string; etichetta: string; lato?: number } = $props();
  let immagine = $state('');
  let errore = $state(false);
  let elemento: HTMLDivElement;
  $effect(() => {
    const valore = testo;
    let attivo = true;
    immagine = '';
    errore = false;
    const stile = getComputedStyle(elemento);
    const color = {
      dark: stile.getPropertyValue('--luma-text').trim(),
      light: stile.getPropertyValue('--luma-surface').trim(),
    };
    import('qrcode')
      .then(({ default: qr }) => qr.toDataURL(valore, { color, width: lato }))
      .then((url) => {
        if (attivo) immagine = url;
      })
      .catch(() => {
        if (attivo) errore = true;
      });
    return () => {
      attivo = false;
    };
  });
</script>

<div data-tema="chiaro" bind:this={elemento}>
  {#if immagine}<img src={immagine} width={lato} height={lato} alt={etichetta} />
  {:else if errore}<span role="alert">Non riesco a generare il codice QR.</span>{/if}
</div>

<style>
  img {
    display: block;
    max-width: 100%;
    height: auto;
  }
</style>
