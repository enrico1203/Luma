// Esito finale dei comandi: la risposta REST dice "sent", il WebSocket porta
// poi "confirmed", "expired" o "failed" con lo stesso command_id.

import type { LiveConnection } from './live';
import type { CommandAccepted, CommandResultEvent, CommandStatus } from './schema';

export interface CommandTracker {
  /** Attende l'esito finale. Se arriva già finale dalla risposta REST, risolve subito. */
  wait(accepted: CommandAccepted, timeoutMs?: number): Promise<CommandStatus>;
  destroy(): void;
}

const FINAL: CommandStatus[] = ['confirmed', 'expired', 'failed'];

export function trackCommands(live: LiveConnection): CommandTracker {
  const waiting = new Map<string, Array<(s: CommandStatus) => void>>();
  const early = new Map<string, CommandStatus>();

  const off = live.subscribe((m) => {
    if (m.type !== 'event' || m.event.kind !== 'command_result') return;
    const ev = m.event as CommandResultEvent;
    if (!FINAL.includes(ev.status)) return;
    const list = waiting.get(ev.command_id);
    if (list) {
      waiting.delete(ev.command_id);
      for (const r of list) r(ev.status);
    } else {
      // l'evento può arrivare prima della risposta REST
      early.set(ev.command_id, ev.status);
      if (early.size > 200) early.delete(early.keys().next().value as string);
    }
  });

  return {
    wait(accepted, timeoutMs = 90000) {
      if (FINAL.includes(accepted.status)) return Promise.resolve(accepted.status);
      const known = early.get(accepted.command_id);
      if (known) {
        early.delete(accepted.command_id);
        return Promise.resolve(known);
      }
      return new Promise<CommandStatus>((resolve) => {
        const list = waiting.get(accepted.command_id) ?? [];
        const timer = setTimeout(() => {
          const l = waiting.get(accepted.command_id);
          if (l) {
            const i = l.indexOf(done);
            if (i >= 0) l.splice(i, 1);
            if (!l.length) waiting.delete(accepted.command_id);
          }
          resolve('expired');
        }, timeoutMs);
        const done = (s: CommandStatus) => {
          clearTimeout(timer);
          resolve(s);
        };
        list.push(done);
        waiting.set(accepted.command_id, list);
      });
    },
    destroy() {
      off();
      waiting.clear();
      early.clear();
    },
  };
}
