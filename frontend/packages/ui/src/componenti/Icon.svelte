<script lang="ts" module>
  import { icone } from '../generati/icone';
  export type NomeIcona = keyof typeof icone;
</script>

<script lang="ts">
  // Icone di docs/design/icone: 24×24, tratto 2, colore ereditato dal testo.
  interface Props {
    name: NomeIcona;
    size?: number;
    /** testo per chi usa un lettore di schermo; senza, l'icona è decorativa */
    label?: string;
    class?: string;
  }
  let { name, size = 24, label, class: classe = '' }: Props = $props();
</script>

<svg
  class={['icona', classe]}
  width={size}
  height={size}
  viewBox="0 0 24 24"
  fill="none"
  role={label ? 'img' : undefined}
  aria-label={label}
  aria-hidden={label ? undefined : 'true'}
>
  {@html icone[name]}
</svg>

<style>
  .icona {
    display: block;
    flex: none;
  }
</style>
