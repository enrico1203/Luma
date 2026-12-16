import { ApiError, type Api, type S } from '@luma/api-client';

export async function avvio(api: Api) {
  let utente: S<'MeOut'> | null = null;
  let setup: S<'SetupOut'> | null = null;
  try {
    utente = (await api.GET('/api/v1/auth/me')).data!;
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 401)) throw e;
  }

  if (!utente || (!utente.setup_completed && utente.role === 'admin')) {
    try {
      const stato = (await api.GET('/api/v1/setup')).data!;
      if (!stato.completed && (!stato.has_admin || utente)) setup = stato;
    } catch (e) {
      // Caddy esclude la prima accensione dal tunnel. L'accesso resta disponibile.
      if (!(e instanceof ApiError && e.code === 'setup_local_only' && e.status === 403)) throw e;
    }
  }
  return { utente, setup };
}
