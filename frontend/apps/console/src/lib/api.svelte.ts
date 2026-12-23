// Collegamento della console all'API: chiamate tipizzate e stato in tempo reale.
import { ApiError, createApi, LiveConnection, sameOriginWsUrl, applyPatch, type State } from '@luma/api-client';
import type { Rilevamento } from '@luma/ui';

const sessione = createApi();
let rinnovo: Promise<boolean> | undefined;
let generazione = 0;

function csrf() {
  return document.cookie.match(/(?:^|;\s*)luma_csrf=([^;]+)/)?.[1];
}

/** Le schede aperte condividono i cookie: una sola rinnova, le altre trovano la sessione già valida. */
async function rinnovaUnaVolta() {
  if ((await fetch('/api/v1/auth/me')).ok) return;
  await sessione.POST('/api/v1/auth/refresh', { body: {} });
}

async function rinnova() {
  try {
    // senza HTTPS il browser non offre i blocchi tra schede
    await (navigator.locks ? navigator.locks.request('luma-rinnovo', rinnovaUnaVolta) : rinnovaUnaVolta());
    generazione++;
    return true;
  } catch {
    return false;
  } finally {
    rinnovo = undefined;
  }
}

// Le richieste parallele condividono la rotazione del cookie. Si ripete solo
// un rifiuto di autenticazione, con lo stesso corpo e la stessa chiave.
export const api = createApi('', async (request) => {
  const iniziale = csrf();
  const turno = generazione;
  if (!iniziale || request.url.endsWith('/auth/login')) return fetch(request);
  const risposta = await fetch(request.clone());
  if (risposta.status !== 401 || csrf() !== iniziale) return risposta;
  const errore = await risposta
    .clone()
    .json()
    .catch(() => null);
  if (!['auth_required', 'token_expired'].includes(errore?.error?.code)) return risposta;
  if (turno === generazione && !(await (rinnovo ??= rinnova()))) return risposta;
  return csrf() === iniziale ? fetch(request) : risposta;
});

/** Stato del backend, aggiornato dal WebSocket (contracts/api.md). */
class Stato {
  valore = $state<State | null>(null);
  /** riquadri del debug della webcam, per dispositivo */
  rilevamenti = $state.raw<Record<string, Rilevamento[]>>({});
  private live: LiveConnection | null = null;

  collega(scaduta: () => void) {
    if (this.live) return;
    const live = new LiveConnection({
      url: sameOriginWsUrl('/api/v1/ws'),
      onUnauthorized: async () => {
        try {
          // Un'altra richiesta potrebbe avere già rinnovato i cookie.
          await api.GET('/api/v1/auth/me');
        } catch (e) {
          if (e instanceof ApiError && e.status === 401 && this.live === live) {
            this.scollega();
            scaduta();
          }
        }
      },
    });
    this.live = live;
    this.live.subscribe((m) => {
      if (m.type === 'event' && m.event.kind === 'camera_detections') {
        const { device_id, items } = m.event as unknown as { device_id: string; items: Rilevamento[] };
        this.rilevamenti = { ...this.rilevamenti, [device_id]: items };
      } else if (m.type === 'snapshot') this.valore = m.state;
      else if (m.type === 'patch' && this.valore)
        applyPatch(this.valore as unknown as Record<string, unknown>, m.path, m.value, m.remove);
    });
    this.live.connect();
  }

  scollega() {
    this.live?.close();
    this.live = null;
    this.valore = null;
  }
}

export const stato = new Stato();
