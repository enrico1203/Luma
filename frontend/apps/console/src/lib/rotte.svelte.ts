// Navigazione con l'indirizzo dopo #: #/nodi, #/sistema...
export const pagine = [
  { id: 'casa', titolo: 'Casa', icona: 'home' },
  { id: 'agente', titolo: 'Luma Agent', icona: 'chat' },
  { id: 'avvisi', titolo: 'Notifiche e pacchi', icona: 'bell' },
  { id: 'telecamera', titolo: 'Telecamera', icona: 'camera' },
  { id: 'musica', titolo: 'Musica', icona: 'music' },
  { id: 'nodi', titolo: 'Nodi', icona: 'radio' },
  { id: 'routine', titolo: 'Routine', icona: 'routine' },
  { id: 'connettori', titolo: 'Connettori', icona: 'package' },
  { id: 'calendario', titolo: 'Calendario', icona: 'calendar' },
  { id: 'personali', titolo: 'Liste e sveglie', icona: 'check' },
  { id: 'persone', titolo: 'Persone', icona: 'check' },
  { id: 'display', titolo: 'Display', icona: 'light' },
  { id: 'sistema', titolo: 'Sistema', icona: 'settings' },
] as const;

export type IdPagina = (typeof pagine)[number]['id'];

function leggi(): IdPagina {
  // ritorno dall'accesso a Spotify, Google o Microsoft: lo completa la pagina Connettori
  if (new URLSearchParams(location.search).has('code')) return 'connettori';
  const id = location.hash.replace(/^#\//, '');
  return pagine.some((p) => p.id === id) ? (id as IdPagina) : 'casa';
}

class Rotta {
  attuale = $state<IdPagina>(leggi());
  constructor() {
    window.addEventListener('hashchange', () => (this.attuale = leggi()));
  }
}

export const rotta = new Rotta();
