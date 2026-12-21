import { tick } from 'svelte';

// Nelle pagine a .due-colonne, su telefono il dettaglio sta sotto l'elenco:
// scelta una voce, lo si porta in vista. Si aspetta tick() perché la scheda può comparire solo dopo la scelta.
export async function mostraDettaglio() {
  if (!matchMedia('(max-width: 760px)').matches) return;
  await tick();
  const fermo = matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.querySelector('.due-colonne > .scheda')?.scrollIntoView({ block: 'start', behavior: fermo ? 'auto' : 'smooth' });
}
