// Tema chiaro di giorno e scuro la sera (R-08). In automatico si usano alba e
// tramonto del connettore meteo; senza, la sera va dalle 19 alle 7.

export type Tema = 'chiaro' | 'scuro';

function minutiDelGiorno(d: Date): number {
  return d.getHours() * 60 + d.getMinutes();
}

/** scelta è il valore salvato nel backend (impostazioni del display). */
export function temaDa(
  scelta: 'auto' | 'light' | 'dark',
  adesso: Date,
  alba?: string | null,
  tramonto?: string | null,
): Tema {
  if (scelta === 'light') return 'chiaro';
  if (scelta === 'dark') return 'scuro';
  const m = minutiDelGiorno(adesso);
  let inizio = 19 * 60;
  let fine = 7 * 60;
  if (alba && tramonto) {
    // mezz'ora dopo il tramonto e fino all'alba
    inizio = minutiDelGiorno(new Date(tramonto)) + 30;
    fine = minutiDelGiorno(new Date(alba));
  }
  return m >= inizio || m < fine ? 'scuro' : 'chiaro';
}
