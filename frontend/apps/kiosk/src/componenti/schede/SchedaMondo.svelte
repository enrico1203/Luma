<script lang="ts">
  // Ora in alcune città del mondo, con il giorno se è diverso da qui.
  import type { CardSize } from '@luma/api-client';
  import { orologio } from '../../lib/orologio.svelte';
  import { CITTA, oraNelFuso } from '../../lib/widget';
  import Etichetta from '../widget/Etichetta.svelte';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const righe = $derived(
    CITTA.slice(0, misura === 'small' ? 2 : misura === 'medium' ? 3 : 4).map((c) => ({ ...c, ...oraNelFuso(orologio.adesso, c.zona) })),
  );
  const scarto = (n: number) => (n === 0 ? 'stessa ora' : `${n > 0 ? '+' : '−'}${Math.abs(n)} h`);
  const giorno = (n: number) => (n > 0 ? 'domani' : n < 0 ? 'ieri' : '');
</script>

<div class="mondo {misura}">
  {#if misura !== 'small'}<Etichetta icona="clock" testo="Nel mondo" />{/if}
  <ul class:due-colonne={misura === 'large'}>
    {#each righe as c (c.zona)}
      <li>
        <div>
          <div class="citta">{c.nome}</div>
          {#if misura !== 'small'}<div class="scarto">{scarto(c.scarto)}{giorno(c.giorno) ? `, ${giorno(c.giorno)}` : ''}</div>{/if}
        </div>
        <div class="ora">{c.ora}</div>
      </li>
    {/each}
  </ul>
</div>

<style>
  .mondo {
    position: absolute;
    inset: 0;
    padding: 20px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .small {
    justify-content: center;
    padding: 14px 20px;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .small ul {
    gap: 6px;
  }
  .due-colonne {
    display: grid;
    grid-template-columns: 1fr 1fr;
    column-gap: 28px;
    row-gap: 14px;
  }
  li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .citta {
    font-size: 16px;
    font-weight: 700;
  }
  .scarto {
    font-size: 13px;
    font-weight: 500;
    color: var(--luma-alpha-text-60);
  }
  .ora {
    font-size: 24px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
  }
  .small .citta {
    font-size: 15px;
  }
  .small .ora {
    font-size: 19px;
  }
</style>
