// La chiave indica la sezione della console. Il test estrae metodo e percorso
// dalle chiamate tipizzate dei file elencati e li confronta con OpenAPI.
export const pagineApi = {
  accesso: ['App.svelte', 'lib/api.svelte.ts', 'lib/avvio.ts', 'pagine/Accesso.svelte'],
  primaAccensione: ['pagine/PrimaAccensione.svelte', 'componenti/Rete.svelte'],
  casa: ['pagine/Casa.svelte'],
  agente: ['pagine/Agente.svelte', 'componenti/ConfigurazioneAgente.svelte'],
  avvisi: ['pagine/Avvisi.svelte'],
  nodi: ['pagine/Nodi.svelte'],
  routine: ['pagine/Routine.svelte'],
  connettori: ['pagine/Connettori.svelte'],
  personali: ['pagine/Personali.svelte'],
  persone: ['pagine/Persone.svelte'],
  display: ['pagine/Display.svelte'],
  sistema: ['pagine/Sistema.svelte', 'componenti/Rete.svelte'],
} satisfies Record<import('./lib/rotte.svelte').IdPagina | 'accesso' | 'primaAccensione', string[]>;

export const riservate: Record<string, string> = {
  'POST /api/v1/nodes/enroll': 'Il nodo richiede un’identità.',
  'GET /api/v1/nodes/enroll/{claim_id}': 'Il nodo ritira le credenziali.',
  'POST /api/v1/auth/kiosk/lock': 'Solo il display può bloccare la sua sessione.',
  'POST /api/v1/auth/kiosk/unlock': 'Il PIN si inserisce sul display.',
  'POST /api/v1/auth/pairing/redeem': 'L’iPhone usa il codice letto dal QR.',
};
