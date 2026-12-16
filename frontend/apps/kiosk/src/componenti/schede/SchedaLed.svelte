<script lang="ts">
  import { Interruttore } from '@luma/ui';
  import type { CardSize, Device } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { fotoParete, mascheraParete } from '../../lib/immagini';
  import { descrizione, eArancio, effettoPerId, rgbCss } from '../../lib/effetti';

  interface Props {
    dispositivo: Device;
    misura: CardSize;
  }
  let { dispositivo, misura }: Props = $props();

  const st = $derived(dispositivo.state);
  const acceso = $derived(!!st.on);
  const e = $derived(effettoPerId(st.effect));
  const colorato = $derived(acceso && e.usaColore && !eArancio(st.color));
  const foto = $derived(acceso ? (colorato ? fotoParete.spenta : fotoParete[e.id]) : fotoParete.spenta);
  const maschera = $derived(colorato ? mascheraParete[e.id] : undefined);
  const testo = $derived(!dispositivo.online ? 'Non raggiungibile' : acceso ? st.effect === 'suono' ? 'Segue il suono' : descrizione(st.effect, st.color) : 'Spenta');

  function cambia(v: boolean) {
    luma.dispositivo(dispositivo.id, 'switch', v, { on: v });
  }
</script>

<div class="led {misura}">
  <img class="foto" src={foto} alt="" draggable="false" />
  {#if maschera}
    <div class="colore" style="background:{rgbCss(st.color!)};mask-image:url({maschera});-webkit-mask-image:url({maschera})"></div>
  {/if}
  <div class="testa">
    <div class="testo">
      <h3>{dispositivo.name}</h3>
      <p>{testo}</p>
    </div>
    <Interruttore checked={acceso} label="Accendi {dispositivo.name}" onchange={cambia} disabled={!dispositivo.online} attesa={luma.attesa(`${dispositivo.id}/switch`)} />
  </div>
</div>

<style>
  .led {
    position: absolute;
    inset: 0;
    padding: 20px;
  }
  .foto,
  .colore {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .colore {
    mask-size: cover;
    -webkit-mask-size: cover;
    mask-position: center;
    -webkit-mask-position: center;
    opacity: 0.85;
  }
  .testa {
    position: relative;
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 8px;
  }
  /* testo sulla parete chiara: sempre scuro, in entrambi i temi */
  h3 {
    font-size: 22px;
    font-weight: 700;
    line-height: 28px;
    color: var(--luma-su-accento);
  }
  p {
    margin-top: 2px;
    font-size: 14px;
    font-weight: 500;
    line-height: 18px;
    color: var(--luma-su-accento);
    opacity: 0.86;
  }
  .medium h3,
  .small h3 {
    font-size: 18px;
    line-height: 23px;
  }
  .small .testo p {
    display: none;
  }
</style>
