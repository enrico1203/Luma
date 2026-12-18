<script lang="ts" module>
  export interface Rilevamento {
    kind: 'person' | 'object' | 'face' | 'hand';
    label: string;
    score: number;
    /** [x, y, larghezza, altezza] in frazioni dell'immagine */
    box: number[];
    /** i 21 punti della mano */
    points?: number[][];
  }
</script>

<script lang="ts">
  // Debug della webcam: riquadri su persone, oggetti, volti e mani, sopra la diretta.
  // Il video riempie il riquadro tagliando i lati (object-fit: cover): qui si fa
  // lo stesso conto, così le caselle cadono sulle cose giuste.
  interface Props {
    elementi: Rilevamento[];
    /** larghezza / altezza del video */
    proporzione?: number;
  }
  let { elementi, proporzione = 16 / 9 }: Props = $props();

  let larghezza = $state(0);
  let altezza = $state(0);
  const area = $derived.by(() => {
    const w = Math.max(larghezza, altezza * proporzione);
    const h = w / proporzione;
    return { x: (larghezza - w) / 2, y: (altezza - h) / 2, w, h };
  });
  const posizione = (b: number[]) =>
    `transform:translate(${(area.x + b[0] * area.w).toFixed(1)}px,${(area.y + b[1] * area.h).toFixed(1)}px);` +
    `width:${(b[2] * area.w).toFixed(1)}px;height:${(b[3] * area.h).toFixed(1)}px`;
  const punto = (p: number[]) =>
    `transform:translate(${(area.x + p[0] * area.w - 3).toFixed(1)}px,${(area.y + p[1] * area.h - 3).toFixed(1)}px)`;
</script>

<div class="rilevamenti" aria-hidden="true" bind:clientWidth={larghezza} bind:clientHeight={altezza}>
  {#each elementi as e, i (i)}
    <div class="riquadro {e.kind}" style={posizione(e.box)}>
      <span>{e.label} {Math.round(e.score * 100)}%</span>
    </div>
    {#each e.points ?? [] as p, j (j)}
      <i class="punto" style={punto(p)}></i>
    {/each}
  {/each}
</div>

<style>
  .rilevamenti {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }
  .riquadro {
    position: absolute;
    left: 0;
    top: 0;
    border: 2px solid var(--colore);
    border-radius: 6px;
    --colore: var(--luma-knob);
  }
  .riquadro.person {
    --colore: var(--luma-accent);
  }
  .riquadro.face {
    --colore: var(--luma-accent-yellow);
  }
  .riquadro.hand {
    --colore: var(--luma-accent-red);
  }
  span {
    position: absolute;
    left: -2px;
    bottom: 100%;
    padding: 1px 6px;
    border-radius: 4px;
    background: var(--colore);
    color: var(--luma-su-accento);
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
  }
  .punto {
    position: absolute;
    left: 0;
    top: 0;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--luma-accent-red);
  }
</style>
