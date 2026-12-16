import { onMount } from 'svelte';

export function operazione(carica: () => Promise<void>) {
  const stato = $state({ occupato: false, errore: '', messaggio: '' });
  async function esegui(azione: () => Promise<unknown>, messaggio = '') {
    if (stato.occupato) return;
    stato.occupato = true;
    stato.errore = stato.messaggio = '';
    try {
      await azione();
      stato.messaggio = messaggio;
    } catch (e) {
      stato.errore =
        e instanceof TypeError
          ? 'Collegamento all’hub interrotto.'
          : e instanceof SyntaxError
            ? 'Verifica il formato JSON.'
            : (e as Error).message;
    } finally {
      stato.occupato = false;
    }
  }
  onMount(() => {
    void esegui(carica);
  });
  return { stato, esegui };
}
