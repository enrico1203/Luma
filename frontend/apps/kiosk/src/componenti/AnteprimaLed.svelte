<script lang="ts">
  // I sette LED in cima a una tessera animazione.
  import type { Rgb } from '@luma/api-client';
  import { rgbCss, type Effetto } from '../lib/effetti';

  interface Props {
    effetto: Effetto;
    colore: Rgb;
    scuro?: boolean;
  }
  let { effetto, colore, scuro = false }: Props = $props();
  const punti = $derived(scuro && effetto.puntiScuro ? effetto.puntiScuro : effetto.punti);
</script>

<div class="anteprima" aria-hidden="true">
  {#each punti as [c, o], i (i)}
    <span style="background:{rgbCss(c ?? colore)};opacity:{o}"></span>
  {/each}
</div>

<style>
  .anteprima {
    display: flex;
    gap: 5px;
    padding: 10px 0;
  }
  span {
    width: 9px;
    height: 9px;
    border-radius: 50%;
  }
</style>
