<script lang="ts">
  // Prima accensione: rete, account amministratore, posizione, token del
  // tunnel. Dopo la rete un QR permette di continuare dal browser.
  import type { Place } from '@luma/api-client';
  import { Campo, Passi, Pulsante, Tastiera } from '@luma/ui';
  import Livello from '../componenti/Livello.svelte';
  import SceltaWifi from '../componenti/SceltaWifi.svelte';
  import { luma } from '../lib/luma.svelte';

  interface Props {
    aperta: boolean;
  }
  let { aperta }: Props = $props();

  type Passo = 'rete' | 'account' | 'posizione' | 'tunnel';
  const passi: Passo[] = ['rete', 'account', 'posizione', 'tunnel'];
  const titoli: Record<Passo, string> = {
    rete: 'Rete',
    account: 'Account amministratore',
    posizione: 'Posizione',
    tunnel: 'Accesso da fuori casa',
  };

  const fatti = $derived(luma.stato?.system.setup.done ?? []);
  const collegato = $derived(luma.stato?.system.network.status !== 'no_link');

  // Il primo passo non ancora fatto. La rete conta come fatta se c'è collegamento.
  const passo = $derived(
    passi.find((p) => (p === 'rete' ? !collegato : !fatti.includes(p))) ?? null,
  );

  // Campi di testo: uno alla volta è collegato alla tastiera a schermo.
  let nome = $state('admin');
  let password = $state('');
  let cerca = $state('');
  let token = $state('');
  let campo = $state<'nome' | 'password' | 'cerca' | 'token'>('nome');
  let errore = $state<string | null>(null);
  let attesa = $state(false);
  let luoghi = $state<Place[]>([]);

  $effect(() => {
    if (passo === 'account') campo = 'nome';
    if (passo === 'posizione') campo = 'cerca';
    if (passo === 'tunnel') campo = 'token';
    errore = null;
  });

  function valore(): string {
    return { nome, password, cerca, token }[campo];
  }
  function scrivi(v: string) {
    if (campo === 'nome') nome = v;
    else if (campo === 'password') password = v;
    else if (campo === 'cerca') cerca = v;
    else token = v;
  }

  async function esegui(azione: () => Promise<unknown>) {
    attesa = true;
    errore = null;
    try {
      await azione();
    } catch (e) {
      errore = e instanceof Error ? e.message : 'Operazione non riuscita';
    } finally {
      attesa = false;
    }
  }

  const creaAccount = () => esegui(() => luma.client.system.setup.admin(nome.trim(), password));
  const cercaLuoghi = () =>
    esegui(async () => {
      luoghi = (await luma.client.system.setup.places(cerca.trim())).items;
    });
  const scegliLuogo = (p: Place) => esegui(() => luma.client.system.setup.location(p.id));
  const salvaToken = () => esegui(() => luma.client.system.setup.tunnel(token.trim()));
  const termina = () => esegui(() => luma.client.system.setup.complete());

  function invio() {
    if (passo === 'account') {
      if (campo === 'nome') campo = 'password';
      else void creaAccount();
    } else if (passo === 'posizione') void cercaLuoghi();
    else if (passo === 'tunnel') void salvaToken();
  }
</script>

<Livello aperto={aperta} etichetta="Prima accensione" z={70}>
  <div class="prima">
    <div class="lato">
      <span class="marchio">LUMA</span>
      <h1 class="luma-titolo">{passo ? titoli[passo] : 'Tutto pronto'}</h1>
      <Passi totale={passi.length} corrente={passo ? passi.indexOf(passo) : passi.length} />

      {#if passo === 'rete'}
        <p class="luma-sottotitolo">Collega il cavo Ethernet oppure scegli una rete WiFi.</p>
      {:else if passo === 'account'}
        <p class="luma-sottotitolo">Serve per la console web e per le impostazioni. La password deve avere almeno 8 caratteri.</p>
      {:else if passo === 'posizione'}
        <p class="luma-sottotitolo">Serve per meteo, alba e tramonto. Scrivi il nome del comune.</p>
      {:else if passo === 'tunnel'}
        <p class="luma-sottotitolo">Il token del tunnel Cloudflare permette di usare LUMA fuori casa. Puoi saltare questo passo e farlo dopo dalla console.</p>
      {:else}
        <p class="luma-sottotitolo">LUMA è configurato.</p>
      {/if}

      {#if passo && passo !== 'rete'}
        <div class="qr">
          <img src={luma.client.system.setup.qrUrl()} alt="" width="120" height="120" onerror={(e) => (e.currentTarget.hidden = true)} />
          <p>Puoi continuare dal browser di un computer in casa inquadrando il codice.</p>
        </div>
      {/if}
      {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
    </div>

    <div class="contenuto">
      {#if passo === 'rete'}
        <SceltaWifi attivo={aperta} />
      {:else if passo === 'account'}
        <Campo etichetta="Nome utente" valore={nome} attivo={campo === 'nome'} onclick={() => (campo = 'nome')} />
        <Campo etichetta="Password" valore={password} segreto attivo={campo === 'password'} onclick={() => (campo = 'password')} />
      {:else if passo === 'posizione'}
        <Campo etichetta="Comune" valore={cerca} attivo onclick={() => (campo = 'cerca')} />
        <div class="luoghi">
          {#each luoghi as p (p.id)}
            <Pulsante onclick={() => scegliLuogo(p)}>{p.name}{p.region ? `, ${p.region}` : ''}</Pulsante>
          {/each}
        </div>
      {:else if passo === 'tunnel'}
        <Campo etichetta="Token del tunnel" valore={token} segreto attivo onclick={() => (campo = 'token')} />
        <Pulsante onclick={termina}>Salta</Pulsante>
      {:else}
        <Pulsante variante="primario" onclick={termina} attesa={attesa} largo>Inizia</Pulsante>
      {/if}

      {#if passo && passo !== 'rete'}
        <Tastiera valore={valore()} onchange={scrivi} oninvio={invio} invio={campo === 'nome' ? 'Avanti' : 'Conferma'} invioAttivo={!attesa} />
      {/if}
    </div>
  </div>
</Livello>

<style>
  .prima {
    position: absolute;
    inset: 0;
    display: flex;
    gap: 32px;
    padding: 24px 36px;
  }
  .lato {
    width: 300px;
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .marchio {
    font-family: var(--luma-font-marchio);
    font-size: 16px;
    color: var(--luma-accent);
  }
  .contenuto {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
  }
  .luoghi {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .qr {
    margin-top: auto;
    display: flex;
    gap: 12px;
    align-items: center;
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }
  .qr img {
    border-radius: 12px;
    background: var(--luma-surface);
  }
  .errore {
    color: var(--luma-accent-red);
    font-weight: 600;
  }
</style>
