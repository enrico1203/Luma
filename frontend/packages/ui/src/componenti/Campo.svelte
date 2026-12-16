<script lang="ts">
  // Campo di testo che si riempie con la tastiera a schermo.
  // Non usa <input> per non far comparire tastiere di sistema.
  interface Props {
    valore: string;
    etichetta: string;
    segnaposto?: string;
    segreto?: boolean;
    attivo?: boolean;
    errore?: string | null;
    onclick?: () => void;
    mostraSegreto?: boolean;
  }
  let { valore, etichetta, segnaposto = '', segreto = false, attivo = false, errore = null, onclick, mostraSegreto = $bindable(false) }: Props = $props();
  const testo = $derived(segreto && !mostraSegreto ? '•'.repeat(Array.from(valore).length) : valore);
</script>

<div class="campo-c">
  <span class="luma-etichetta">{etichetta}</span>
  <div class="riga">
    <button type="button" class="campo" class:attivo class:errore={!!errore} {onclick} aria-label={etichetta}>
      {#if valore}
        <span class="valore">{testo}</span>
      {:else}
        <span class="segnaposto">{segnaposto}</span>
      {/if}
      {#if attivo}<span class="cursore-testo" aria-hidden="true"></span>{/if}
    </button>
    {#if segreto}
      <button type="button" class="mostra" onclick={() => (mostraSegreto = !mostraSegreto)}>
        {mostraSegreto ? 'Nascondi' : 'Mostra'}
      </button>
    {/if}
  </div>
  {#if errore}<span class="msg" role="alert">{errore}</span>{/if}
</div>

<style>
  .campo-c {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .riga {
    display: flex;
    gap: 8px;
    align-items: center;
  }
  .campo {
    flex: 1;
    height: 52px;
    border-radius: 16px;
    background: var(--luma-bg);
    padding: 0 16px;
    display: flex;
    align-items: center;
    text-align: left;
    font-size: 17px;
    font-weight: 600;
    box-shadow: inset 0 0 0 1px var(--luma-alpha-text-10);
    overflow: hidden;
    white-space: nowrap;
  }
  .campo.attivo {
    box-shadow: inset 0 0 0 2px var(--luma-accent);
  }
  .campo.errore {
    box-shadow: inset 0 0 0 2px var(--luma-accent-red);
  }
  .segnaposto {
    color: var(--luma-alpha-text-40);
    font-weight: 500;
  }
  .cursore-testo {
    width: 2px;
    height: 22px;
    margin-left: 2px;
    background: var(--luma-accent);
    animation: lampeggia 1s steps(1) infinite;
  }
  @keyframes lampeggia {
    50% {
      opacity: 0;
    }
  }
  .mostra {
    height: 52px;
    padding: 0 16px;
    border-radius: 16px;
    background: var(--luma-alpha-text-8);
    font-size: 14px;
    font-weight: 600;
  }
  .msg {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-accent-red);
  }
</style>
