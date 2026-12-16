<script lang="ts">
  import { Icon } from '@luma/ui';
  import type { CardSize } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { dataLunga, giorniDa, ora } from '../../lib/formato';
  import { impegni } from '../../lib/impegni';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const conn = $derived(luma.stato?.connectors?.calendar);
  const eventi = $derived.by(() => {
    const adesso = orologio.adesso;
    return impegni(luma.stato)
      .filter((e) => giorniDa(adesso, e.inizio) <= 0 && e.fine.getTime() >= adesso.getTime() - 15 * 60000)
      .slice(0, misura === 'small' ? 1 : 3);
  });
</script>

<div class="cal {misura}">
  <div class="testa">
    <h3>Oggi</h3>
    {#if misura === 'large'}<span class="data">{dataLunga(orologio.adesso)}</span>{/if}
  </div>
  {#if conn?.status === 'error'}
    <p class="vuoto">Calendario non disponibile</p>
  {:else if !eventi.length}
    <p class="vuoto">Nessun altro impegno</p>
  {:else}
    <ul>
      {#each eventi as e (e.id)}
        <li>
          <span class="ic"><Icon name={e.promemoria ? 'clock' : 'calendar'} size={20} /></span>
          <span class="ora">{e.tuttoIlGiorno ? 'Oggi' : ora(e.inizio)}</span>
          <span class="titolo">{e.titolo}</span>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .cal {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .testa {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  h3 {
    font-size: 22px;
    font-weight: 700;
    line-height: 28px;
  }
  .data {
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  li {
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 16px;
    line-height: 20px;
    min-width: 0;
  }
  .ic {
    color: var(--luma-accent);
  }
  .ora {
    font-weight: 700;
    width: 52px;
    flex: none;
    font-variant-numeric: tabular-nums;
  }
  .titolo {
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .medium .ora {
    width: auto;
  }
  .medium li {
    gap: 10px;
  }
  .medium .ic {
    display: none;
  }
  .vuoto {
    font-size: 16px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
</style>
