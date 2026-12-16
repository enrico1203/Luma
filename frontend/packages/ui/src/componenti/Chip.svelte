<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon, { type NomeIcona } from './Icon.svelte';

  interface Props {
    icona?: NomeIcona;
    children: Snippet;
    onclick?: () => void;
    /** 'neutro' (alpha-text-8), 'accento' (alpha-accent-16), 'avviso' */
    tono?: 'neutro' | 'accento' | 'avviso';
    grande?: boolean;
  }
  let { icona, children, onclick, tono = 'neutro', grande = false }: Props = $props();
</script>

{#if onclick}
  <button type="button" class={['chip', tono, { grande }]} {onclick}>
    {#if icona}<span class="ic"><Icon name={icona} size={grande ? 18 : 16} /></span>{/if}
    <span class="testo">{@render children()}</span>
  </button>
{:else}
  <div class={['chip', tono, { grande }]}>
    {#if icona}<span class="ic"><Icon name={icona} size={16} /></span>{/if}
    <span class="testo">{@render children()}</span>
  </div>
{/if}

<style>
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    height: 32px;
    padding: 8px 14px 8px 12px;
    border-radius: 999px;
    background: var(--luma-alpha-text-8);
    white-space: nowrap;
    flex: none;
  }
  .grande {
    height: 38px;
    padding: 10px 16px 10px 14px;
  }
  .ic {
    color: var(--luma-accent);
  }
  .testo {
    font-size: 13px;
    font-weight: 600;
    line-height: 16px;
    color: var(--luma-alpha-text-85);
  }
  .grande .testo {
    color: var(--luma-alpha-text-90);
  }
  .accento {
    background: var(--luma-alpha-accent-16);
  }
  .avviso {
    background: var(--luma-alpha-accent-red-25);
  }
  .avviso .ic {
    color: var(--luma-accent-red);
  }
  button.chip {
    position: relative;
  }
  button.chip::after {
    content: '';
    position: absolute;
    inset: -6px 0;
  }
</style>
