// La chiave indica la sezione della console. Il test estrae metodo e percorso
// dalle chiamate tipizzate dei file elencati e li confronta con OpenAPI.
export const pagineApi = {
  accesso: ['App.svelte', 'lib/api.svelte.ts', 'lib/avvio.ts', 'pagine/Accesso.svelte'],
  primaAccensione: ['pagine/PrimaAccensione.svelte', 'componenti/Rete.svelte'],
  casa: ['pagine/Casa.svelte', 'componenti/Sensori.svelte'],
  agente: ['pagine/Agente.svelte', 'componenti/ConfigurazioneAgente.svelte'],
  avvisi: ['pagine/Avvisi.svelte'],
  telecamera: ['pagine/Telecamera.svelte', 'componenti/ZoneEscluse.svelte'],
  musica: ['pagine/Musica.svelte'],
  nodi: ['pagine/Nodi.svelte'],
  routine: ['pagine/Routine.svelte'],
  connettori: ['pagine/Connettori.svelte'],
  calendario: ['pagine/Calendario.svelte'],
  personali: ['pagine/Personali.svelte'],
  persone: ['pagine/Persone.svelte'],
  display: ['pagine/Display.svelte'],
  sistema: ['pagine/Sistema.svelte', 'componenti/Rete.svelte'],
} satisfies Record<import('./lib/rotte.svelte').IdPagina | 'accesso' | 'primaAccensione', string[]>;

export const riservate: Record<string, string> = {
  'POST /api/v1/nodes/enroll': 'Il nodo richiede un’identità.',
  'GET /api/v1/nodes/enroll/{claim_id}': 'Il nodo ritira le credenziali.',
  'GET /api/v1/camera/{device_id}/frame': 'Immagine della pagina Telecamera, letta da <img>.',
  'GET /api/v1/camera/{device_id}/stream.mjpeg': 'Diretta della webcam dell’hub nella pagina Telecamera, letta da <img>.',
  'GET /api/v1/camera/clips/{clip_id}/thumbnail': 'Immagine della pagina Telecamera, letta da <img>.',
  'GET /api/v1/camera/clips/{clip_id}/video': 'Video della pagina Telecamera, letto da <video>.',
  'GET /api/v1/nodes/{node_id}/radio': 'Il nodo chiede la chiave radio con il suo token.',
  'POST /api/v1/nodes/{node_id}/video': 'Il nodo trasmette la diretta con il suo token.',
  'POST /api/v1/nodes/{node_id}/clips': 'Il nodo consegna le clip con il suo token.',
  'POST /api/v1/auth/kiosk/lock': 'Solo il display può bloccare la sua sessione.',
  'POST /api/v1/auth/kiosk/unlock': 'Il PIN si inserisce sul display.',
  'POST /api/v1/auth/pairing/redeem': 'L’iPhone usa il codice letto dal QR.',
};
