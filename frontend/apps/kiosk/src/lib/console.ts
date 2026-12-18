// Indirizzo della console nella rete di casa, per i codici QR del display.
import type { State } from '@luma/api-client';

export function indirizzoConsole(rete: State['system']['network'] | undefined): string {
  const indirizzi =
    rete?.primary === 'ethernet' ? rete.ethernet?.interfaces.find((i) => i.carrier)?.addresses : rete?.wifi?.addresses;
  const ip = indirizzi?.map((v) => v.split('/')[0]).find((v) => /^\d{1,3}(?:\.\d{1,3}){3}$/.test(v));
  return ip && rete?.backend !== 'simulator' ? 'http://' + ip : 'http://luma.local';
}
