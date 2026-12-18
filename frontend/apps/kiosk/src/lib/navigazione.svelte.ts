// Quale schermata è visibile, da dove è stata aperta e lo stato dei pannelli.
// Le schermate restano tutte montate: qui cambia solo quale si vede.

export type IdSchermata = 'home' | 'musica' | 'luci' | 'clima' | 'telecamera' | 'routine' | 'impostazioni' | 'dettaglio' | 'calendario';

export interface Rettangolo {
  x: number;
  y: number;
  w: number;
  h: number;
}

class Navigazione {
  attiva = $state<IdSchermata>('home');
  precedente = $state<IdSchermata | null>(null);
  /** rettangolo della scheda da cui si è aperta la schermata, nell'area contenuto */
  origine = $state<Rettangolo | null>(null);
  /** riferimento passato dalla scheda (dispositivo, tipo di dettaglio) */
  riferimento = $state<{ tipo?: string; id?: string | null } | null>(null);
  /** sotto-pagina delle impostazioni */
  impostazioni = $state<'menu' | 'aggiungi-nodo' | 'wifi'>('menu');
  /** WiFi aperto a mano dall'avviso "senza internet" */
  wifiManuale = $state(false);
  /** la Home è in modifica */
  modifica = $state(false);

  vai(id: IdSchermata, opzioni: { origine?: Rettangolo | null; riferimento?: { tipo?: string; id?: string | null } | null } = {}) {
    if (id === this.attiva && !opzioni.origine) return;
    this.precedente = this.attiva;
    this.origine = opzioni.origine ?? null;
    if (opzioni.riferimento !== undefined) this.riferimento = opzioni.riferimento;
    if (this.modifica) this.modifica = false;
    this.attiva = id;
  }
}

export const nav = new Navigazione();
