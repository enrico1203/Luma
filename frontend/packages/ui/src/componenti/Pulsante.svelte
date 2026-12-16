<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon, { type NomeIcona } from './Icon.svelte';

  interface Props {
    children: Snippet;
    onclick?: (e: MouseEvent) => void;
    icona?: NomeIcona;
    /** 'primario' arancio con testo scuro, 'secondario' neutro, 'tratteggiato' per aggiungere */
    variante?: 'primario' | 'secondario' | 'tratteggiato' | 'pericolo';
    disabled?: boolean;
    attesa?: boolean;
    largo?: boolean;
    type?: 'button' | 'submit';
  }
  let { children, onclick, icona, variante = 'secondario', disabled = false, attesa = false, largo = false, type = 'button' }: Props = $props();
</script>

<button {type} class={['pulsante', variante, { largo, attesa }]} disabled={disabled || attesa} {onclick} aria-busy={attesa}>
  {#if icona}<Icon name={icona} size={variante === 'tratteggiato' ? 20 : 18} />{/if}
  <span>{@render children()}</span>
</button>

<style>
  .pulsante {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    height: 48px;
    padding: 0 24px;
    border-radius: 24px;
    font-size: 15px;
    font-weight: 700;
    line-height: 19px;
    white-space: nowrap;
    flex: none;
    transition: transform 120ms ease-out, opacity 120ms ease-out;
  }
  .pulsante:active:not(:disabled) {
    transform: scale(0.96);
  }
  .primario {
    background: var(--luma-accent);
    color: var(--luma-su-accento);
  }
  .secondario {
    background: var(--luma-alpha-text-8);
    color: var(--luma-text);
  }
  .pericolo {
    background: var(--luma-alpha-accent-red-25);
    color: var(--luma-text);
  }
  .tratteggiato {
    justify-content: flex-start;
    gap: 12px;
    border-radius: 16px;
    padding: 14px;
    border: 1px dashed var(--luma-alpha-text-40);
    font-size: 14px;
    font-weight: 600;
    color: var(--luma-text);
  }
  .largo {
    width: 100%;
  }
  .pulsante:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .attesa {
    opacity: 0.7;
  }
</style>
