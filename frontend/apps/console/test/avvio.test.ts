import { describe, expect, it, vi } from 'vitest';
import { ApiError, type Api } from '@luma/api-client';
import { avvio } from '../src/lib/avvio';

function client(utente: object | null, setup?: object) {
  const GET = vi.fn(async (path: string) => {
    if (path === '/api/v1/auth/me') {
      if (!utente) throw new ApiError(401, 'auth_required', '');
      return { data: utente };
    }
    if (path !== '/api/v1/setup' || !setup) throw Error(path);
    if (setup instanceof Error) throw setup;
    return { data: setup };
  });
  return { GET } as unknown as Api;
}

describe('Avvio della console', () => {
  it('propone la creazione del primo amministratore', async () => {
    const setup = { completed: false, has_admin: false };
    expect(await avvio(client(null, setup))).toEqual({ utente: null, setup });
  });

  it('richiede l’accesso prima di riprendere la configurazione', async () => {
    const setup = { completed: false, has_admin: true };
    expect((await avvio(client(null, setup))).setup).toBeNull();
    const utente = { role: 'admin', setup_completed: false };
    expect(await avvio(client(utente, setup))).toEqual({ utente, setup });
  });

  it('lascia disponibile l’accesso dal tunnel', async () => {
    const locale = new ApiError(403, 'setup_local_only', '');
    expect(await avvio(client(null, locale))).toEqual({ utente: null, setup: null });
  });

  it('propaga gli errori del server', async () => {
    const errore = new ApiError(503, 'backend_unavailable', 'Hub non disponibile');
    await expect(avvio(client(null, errore))).rejects.toBe(errore);
  });

  it.each([{ role: 'admin', setup_completed: true }, { role: 'guest', setup_completed: false }])(
    'apre la console senza interrogare il setup per %o', async (utente) => {
      expect(await avvio(client(utente))).toEqual({ utente, setup: null });
    },
  );
});
