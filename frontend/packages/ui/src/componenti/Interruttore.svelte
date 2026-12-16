<script lang="ts">
  // Interruttore 72×40 con pomello da 32. Il pomello si sposta con transform;
  // il colore di fondo cambia con un livello in dissolvenza (solo opacity).
  interface Props {
    checked: boolean;
    onchange?: (v: boolean) => void;
    label: string;
    disabled?: boolean;
    /** in attesa di conferma dal dispositivo */
    attesa?: boolean;
  }
  let { checked, onchange, label, disabled = false, attesa = false }: Props = $props();

  function toggle(e: Event) {
    e.stopPropagation();
    if (disabled) return;
    onchange?.(!checked);
  }
</script>

<button
  type="button"
  class="interruttore"
  class:acceso={checked}
  class:attesa
  role="switch"
  aria-checked={checked}
  aria-label={label}
  {disabled}
  onclick={toggle}
  onpointerdown={(e) => e.stopPropagation()}
>
  <span class="fondo spento" aria-hidden="true"></span>
  <span class="fondo pieno" aria-hidden="true"></span>
  <span class="pomello" aria-hidden="true"></span>
</button>

<style>
  .interruttore {
    position: relative;
    width: 72px;
    height: 40px;
    border-radius: 20px;
    flex: none;
    /* area toccabile più ampia senza cambiare il disegno */
    outline-offset: 2px;
  }
  .interruttore::before {
    content: '';
    position: absolute;
    inset: -6px -4px;
  }
  .fondo {
    position: absolute;
    inset: 0;
    border-radius: 20px;
  }
  .spento {
    background: var(--luma-alpha-text-50);
  }
  .pieno {
    background: var(--luma-accent);
    opacity: 0;
    transition: opacity 200ms ease-out;
  }
  .pomello {
    position: absolute;
    left: 4px;
    top: 4px;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: var(--luma-knob);
    transform: translate3d(0, 0, 0);
    transition: transform 220ms cubic-bezier(0.3, 1.3, 0.5, 1);
  }
  .acceso .pieno {
    opacity: 1;
  }
  .acceso .pomello {
    transform: translate3d(32px, 0, 0);
  }
  .attesa .pomello {
    opacity: 0.85;
  }
  .interruttore:disabled {
    opacity: 0.5;
    cursor: default;
  }
</style>
