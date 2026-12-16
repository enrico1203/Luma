// Misure per i test di fluidità. Costano poco e restano sempre attive.

import { nextFrame } from './ticker';

export const inputLatency: number[] = [];

/**
 * Registra l'istante di un input che ha avviato un movimento: al fotogramma
 * successivo, cioè quando il movimento è visibile, salva il ritardo.
 */
export function markInput(eventTime: number) {
  if (typeof performance === 'undefined') return;
  nextFrame((time) => {
    const latency = Math.max(0, time - eventTime);
    inputLatency.push(latency);
    if (inputLatency.length > 200) inputLatency.shift();
  });
}
