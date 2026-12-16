// Una conversazione con Luma Agent: le voci da mostrare e l'azione da confermare.
// Kiosk e console passano le proprie chiamate all'API.

import type { AgentEvent, AgentPending, S } from '@luma/api-client';

export interface Voce {
  tipo: 'persona' | 'luma' | 'azione';
  testo: string;
  esito?: 'running' | 'done' | 'failed';
}

export interface Canale {
  invia: (testo: string) => Promise<AsyncIterable<AgentEvent>>;
  decidi: (decisione: S<'DecisionIn'>) => Promise<AsyncIterable<AgentEvent>>;
}

export class Conversazione {
  voci = $state<Voce[]>([]);
  conferma = $state<AgentPending | null>(null);
  occupata = $state(false);
  errore = $state('');

  constructor(private canale: Canale) {}

  /** Riprende una conversazione già salvata sull'hub. */
  apri(salvata: S<'ConversationOut'>) {
    this.voci = salvata.messages.map((m) => ({ tipo: m.role === 'user' ? 'persona' : 'luma', testo: m.text }));
    this.conferma = salvata.pending;
    this.errore = '';
  }

  async invia(testo: string) {
    this.voci.push({ tipo: 'persona', testo });
    this.conferma = null;
    await this.segui(() => this.canale.invia(testo));
  }

  async decidi(approve: boolean) {
    if (!this.conferma) return;
    const decisione = { confirmation_id: this.conferma.id, approve };
    this.conferma = null;
    await this.segui(() => this.canale.decidi(decisione));
  }

  private async segui(chiama: () => Promise<AsyncIterable<AgentEvent>>) {
    this.occupata = true;
    this.errore = '';
    try {
      for await (const evento of await chiama()) this.applica(evento);
    } catch (e) {
      this.errore = e instanceof TypeError ? 'Collegamento all’hub interrotto.' : (e as Error).message;
    } finally {
      this.occupata = false;
    }
  }

  private applica(e: AgentEvent) {
    const ultima = this.voci.at(-1);
    if (e.type === 'text') {
      if (ultima?.tipo === 'luma') ultima.testo += e.text;
      else this.voci.push({ tipo: 'luma', testo: e.text });
    } else if (e.type === 'tool') {
      if (ultima?.tipo === 'azione' && ultima.esito === 'running') ultima.esito = e.status;
      else this.voci.push({ tipo: 'azione', testo: e.summary, esito: e.status });
    } else if (e.type === 'confirm') this.conferma = e;
    else if (e.type === 'error') this.errore = e.message;
  }
}
