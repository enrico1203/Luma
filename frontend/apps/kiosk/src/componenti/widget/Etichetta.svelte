<script lang="ts">
  // Riga in alto delle schede: icona arancione e nome, come nella Home disegnata.
  import { Icon, type NomeIcona } from '@luma/ui';

  interface Props {
    icona: NomeIcona;
    testo: string;
  }
  let { icona, testo }: Props = $props();
</script>

<div class="etichetta">
  <span class="ic"><Icon name={icona} size={18} /></span>
  <span class="testo">{testo}</span>
</div>

<style>
  .etichetta {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
    line-height: 18px;
    color: var(--luma-alpha-text-70);
    min-width: 0;
  }
  .ic {
    color: var(--luma-accent);
    display: flex;
  }
  .testo {
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
</style>
