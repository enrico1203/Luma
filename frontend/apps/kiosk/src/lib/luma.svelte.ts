// Stato condiviso del kiosk: connessione all'API, copia
// reattiva dello stato del backend, comandi ottimistici, avvisi.
//
// Le modifiche del WebSocket non toccano subito il DOM: si accodano e si
// applicano una volta per fotogramma, e restano in attesa durante un gesto
// (piano, sezione 7, regola 5). I comandi aggiornano subito l'interfaccia e
// tornano indietro solo se il comando fallisce (regola 6).

import {
  ApiError,
  applyPatch,
  connect,
  getPath,
  type Capability,
  type CommandAccepted,
  type CommandStatus,
  type LayoutCard,
  type LiveStatus,
  type Luma,
  type S,
  type State,
  type VoiceEvent,
} from '@luma/api-client';
import { createFrameQueue, type FrameQueue } from '@luma/motion';
import type { Rilevamento } from '@luma/ui';

export interface Avviso {
  id: number;
  testo: string;
  tono: 'info' | 'errore' | 'ok';
}

const messaggiEsito: Record<CommandStatus, string> = {
  sent: '',
  confirmed: '',
  expired: 'Il dispositivo non ha risposto in tempo',
  failed: 'Comando non riuscito',
};

let contatoreAvvisi = 0;

export class StatoLuma {
  stato = $state<State | null>(null);
  connessione = $state<LiveStatus>('idle');
  schede = $state<LayoutCard[]>([]);
  sbloccato = $state(false);
  /** Modalità hub dalla console: sessione di una persona, non del display. Niente PIN. */
  remoto = $state(false);
  private scadenzaPin?: ReturnType<typeof setTimeout>;
  private tentativo = 0;

  async sblocca(pin: string) {
    const corrente = ++this.tentativo;
    const esito = await this.client.auth.unlockKiosk(pin);
    if (corrente !== this.tentativo) return;
    clearTimeout(this.scadenzaPin);
    this.sbloccato = esito.unlocked;
    this.scadenzaPin = setTimeout(() => this.blocca(false), esito.expires_in * 1000);
  }

  blocca(invia = true) {
    if (this.remoto) return;
    this.tentativo++;
    clearTimeout(this.scadenzaPin);
    this.sbloccato = false;
    if (invia)
      void this.client.auth
        .lockKiosk()
        .catch(() => this.avviso('Blocco sul server non confermato. Controlla la rete.', 'errore'));
  }

  avvisi = $state<Avviso[]>([]);
  /** notifiche arrivate e non ancora lette */
  nonLette = $state(0);
  /** comandi in attesa di conferma, per chiave "dispositivo/capacità" */
  inAttesa = $state<Record<string, number>>({});

  /** riquadri del debug della webcam, per dispositivo */
  rilevamenti = $state.raw<Record<string, Rilevamento[]>>({});
  /** cresce quando la webcam vede qualcuno: il display esce dal riposo */
  risvegli = $state(0);
  /** ultima cosa sentita dal microfono dell'hub dopo "Hey Luma" */
  voce = $state.raw<VoiceEvent | null>(null);
  luma!: Luma;
  private coda: FrameQueue = createFrameQueue();

  get client() {
    return this.luma.client;
  }

  async avvia() {
    this.luma = connect({ baseUrl: '/api/v1', auth: { kind: 'cookie' } });
    // Dalla console (/hub/) l'API riconosce la persona collegata: i permessi sono
    // i suoi e le impostazioni non chiedono il PIN. Senza accesso si torna alla console.
    try {
      const me = await this.client.auth.me();
      this.remoto = me.kind !== 'kiosk';
      this.sbloccato = this.remoto;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && location.pathname.startsWith('/hub')) {
        location.href = '/';
        return;
      }
    }
    const live = this.luma.live;
    live.subscribe((m) => {
      if (m.type === 'status') {
        this.connessione = m.status;
        return;
      }
      if (m.type === 'event') {
        if (m.event.kind === 'display_locked') this.blocca(false);
        if (m.event.kind === 'notification') {
          const { title, text } = m.event as { title: string; text: string };
          this.nonLette++;
          this.avviso(title ? `${title}: ${text}` : text, 'info', 8000);
        }
        if (m.event.kind === 'notifications_read') this.nonLette = 0;
        if (m.event.kind === 'voice') this.voce = m.event as VoiceEvent;
        if (m.event.kind === 'display_wake') this.risvegli++;
        if (m.event.kind === 'camera_detections') {
          const { device_id, items } = m.event as unknown as { device_id: string; items: Rilevamento[] };
          this.rilevamenti = { ...this.rilevamenti, [device_id]: items };
        }
        if (m.event.kind === 'layout_changed' && m.event.layout_id === 'kiosk') void this.caricaSchede();
        return;
      }
      if (m.type === 'snapshot') {
        void this.caricaSchede();
        void this.contaNotifiche();
        // una fotografia sostituisce tutto: si applica al prossimo fotogramma
        const copia = structuredClone(m.state);
        this.coda.enqueue('*', () => {
          this.stato = copia;
        });
        return;
      }
      if (m.type === 'patch') {
        const valore = m.value === undefined ? undefined : structuredClone(m.value);
        this.coda.enqueue(m.path, () => {
          if (this.stato) applyPatch(this.stato as unknown as Record<string, unknown>, m.path, valore, m.remove);
        });
      }
    });
    live.connect();
    // la rete torna: riconnessione immediata invece di aspettare l'attesa crescente
    if (typeof window !== 'undefined') window.addEventListener('online', () => live.reconnectNow());
  }

  private lettura = 0;
  private versione?: number;
  private dati: Record<string, unknown> = {};

  async caricaSchede() {
    const corrente = ++this.lettura;
    try {
      const l = await this.client.layouts.get('kiosk');
      if (corrente !== this.lettura) return;
      this.versione = l.version;
      this.dati = l.data;
      this.schede = (l.data.cards as LayoutCard[] | undefined) ?? [];
    } catch (e) {
      if (corrente !== this.lettura) return;
      if (e instanceof ApiError && e.code === 'layout_not_found') {
        this.schede = [];
        this.versione = 0;
        this.dati = {};
      } else this.avviso('Disposizione delle schede non disponibile', 'errore');
    }
  }

  private async contaNotifiche() {
    try {
      this.nonLette = (await this.client.notifications.list()).items.filter((n) => !n.read).length;
    } catch {
      // senza questo numero manca solo il pallino: alla prossima connessione si riprova
    }
  }

  async salvaSchede(schede: LayoutCard[]) {
    const prima = this.schede;
    this.schede = schede;
    try {
      const salvato = await this.client.layouts.put('kiosk', {
        data: { ...this.dati, cards: schede },
        version: this.versione,
      });
      this.versione = salvato.version;
    } catch (e) {
      this.schede = prima;
      if (e instanceof ApiError && e.status === 409) await this.caricaSchede();
      this.avviso('Disposizione non salvata', 'errore');
    }
  }

  /** Applica subito tutte le modifiche in coda (per esempio prima di una misura). */
  svuotaCoda() {
    this.coda.flush();
  }

  avviso(testo: string, tono: Avviso['tono'] = 'info', durata = 4000) {
    const id = ++contatoreAvvisi;
    this.avvisi = [...this.avvisi.filter((a) => a.testo !== testo), { id, testo, tono }];
    setTimeout(() => {
      this.avvisi = this.avvisi.filter((a) => a.id !== id);
    }, durata);
  }

  private messaggioErrore(e: unknown): string {
    if (e instanceof ApiError) return e.message;
    return 'Comando non riuscito';
  }

  /**
   * Comando ottimistico: scrive subito `valore` in `percorso` dello stato
   * locale, manda il comando e torna al valore precedente se fallisce.
   */
  async ottimistico(
    percorsi: Array<[string, unknown]>,
    invia: () => Promise<CommandAccepted | void>,
    chiave: string,
  ): Promise<CommandStatus> {
    const s = this.stato as unknown as Record<string, unknown> | null;
    const prima = percorsi.map(([p]) => [p, s ? $state.snapshot(getPath(s, p)) : undefined] as const);
    if (s) for (const [p, v] of percorsi) applyPatch(s, p, structuredClone(v));
    const n = (this.inAttesa[chiave] ?? 0) + 1;
    this.inAttesa = { ...this.inAttesa, [chiave]: n };
    let esito: CommandStatus;
    try {
      const accettato = await invia();
      // la musica risponde quando il comando è già eseguito, i dispositivi dopo
      esito = accettato ? await this.luma.commands.wait(accettato) : 'confirmed';
    } catch (e) {
      esito = 'failed';
      this.avviso(this.messaggioErrore(e), 'errore');
    }
    const resto = { ...this.inAttesa };
    if (resto[chiave] === n) delete resto[chiave];
    this.inAttesa = resto;
    if (esito === 'expired' || esito === 'failed') {
      const ora = this.stato as unknown as Record<string, unknown> | null;
      if (ora) {
        for (let i = 0; i < percorsi.length; i++) {
          const [p, v] = percorsi[i];
          // si torna indietro solo se nel frattempo nessuno ha cambiato il valore
          if (JSON.stringify(getPath(ora, p)) === JSON.stringify(v)) applyPatch(ora, p, prima[i][1]);
        }
      }
      if (messaggiEsito[esito] && !this.avvisi.some((a) => a.tono === 'errore'))
        this.avviso(messaggiEsito[esito], 'errore');
    }
    return esito;
  }

  dispositivo(id: string, capability: Capability, valore: unknown, chiaviStato: Record<string, unknown>) {
    const percorsi = Object.entries(chiaviStato).map(([k, v]) => [`devices/${id}/state/${k}`, v] as [string, unknown]);
    return this.ottimistico(
      percorsi,
      () => this.client.devices.command(id, { capability, value: valore }),
      `${id}/${capability}`,
    );
  }

  /** è aperta la richiesta “Dove vuoi ascoltare?” */
  chiediUscita = $state(false);

  /** Play passa sempre da qui: prima si sceglie il dispositivo, poi parte la musica. */
  riproduci() {
    this.chiediUscita = true;
  }

  musica(azione: S<'MediaCommand'>, chiaviStato: Record<string, unknown> = {}) {
    const percorsi = Object.entries(chiaviStato).map(([k, v]) => [`media/${k}`, v] as [string, unknown]);
    return this.ottimistico(percorsi, () => this.client.media.command(azione), `media/${azione.action}`);
  }

  attesa(chiave: string): boolean {
    return !!this.inAttesa[chiave];
  }
}

export const luma = new StatoLuma();
