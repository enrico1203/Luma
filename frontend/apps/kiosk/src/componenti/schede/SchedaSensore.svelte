<script lang="ts">
  import { Icon } from '@luma/ui';
  import type { CardSize, Device } from '@luma/api-client';
  import { gradi, numero } from '../../lib/formato';
  import { aria } from '../../lib/sensori';

  interface Props {
    dispositivo: Device;
    misura: CardSize;
  }
  let { dispositivo, misura }: Props = $props();
  const st = $derived(dispositivo.state);
</script>

<div class="sensore {misura}">
  <div class="etichetta">
    <span class="ic"><Icon name="climate" size={18} /></span>
    <span>{dispositivo.name}</span>
  </div>
  <div class="valore">{gradi(st.temperature)}</div>
  {#if misura !== 'small'}
    <div class="dettagli">
      {#if st.humidity !== undefined}<span>Umidità {numero(st.humidity)}%</span>{/if}
      {#if st.voc_index !== undefined}<span>Aria {aria(st.voc_index).toLowerCase()}</span>{/if}
      {#if !dispositivo.online}<span>Non raggiungibile</span>{/if}
    </div>
  {/if}
</div>

<style>
  .sensore {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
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
  .valore {
    font-size: 52px;
    font-weight: 800;
    line-height: 66px;
    letter-spacing: -0.01em;
  }
  .small .valore {
    font-size: 30px;
    line-height: 36px;
  }
  .large .valore {
    font-size: 64px;
    line-height: 80px;
  }
  .dettagli {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 14px;
    font-weight: 500;
    line-height: 18px;
    color: var(--luma-alpha-text-85);
  }
  .dettagli span::first-letter {
    text-transform: uppercase;
  }
</style>
