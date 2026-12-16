<script lang="ts">
  // Prima accensione: rete, account amministratore, posizione, token del
  // tunnel. Dopo la rete un QR permette di continuare dal browser.
  import type { S } from '@luma/api-client';
  import { CodiceQr, Campo, Passi, Pulsante, Tastiera } from '@luma/ui';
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

  let saltaPosizione = $state(false);
  let tunnelSalvato = $state(false);
  let lingua = $state<'it' | 'en'>('it');
  const indirizzo = $derived.by(() => {
    const rete = luma.stato?.system.network;
    const indirizzi =
      rete?.primary === 'ethernet'
        ? rete.ethernet?.interfaces.find((i) => i.carrier)?.addresses
        : rete?.wifi?.addresses;
    const ip = indirizzi?.map((v) => v.split('/')[0]).find((v) => /^\d{1,3}(?:\.\d{1,3}){3}$/.test(v));
    return ip && rete?.backend !== 'simulator' ? 'http://' + ip : 'http://luma.local';
  });
  const fatti = $derived(luma.stato?.system.setup.steps);
  const collegato = $derived(luma.stato?.system.network.state !== 'no_link');

  // Il primo passo non ancora fatto. La rete conta come fatta se c'è collegamento.
  const passo = $derived(
    passi.find((p) => {
      if (p === 'rete') return !collegato;
      if (p === 'account') return !fatti?.admin;
      if (p === 'posizione') return !saltaPosizione && !fatti?.location;
      return !tunnelSalvato && !fatti?.tunnel;
    }) ?? null,
  );

  // Campi di testo: uno alla volta è collegato alla tastiera a schermo.
  let nome = $state('admin');
  let password = $state('');
  let cerca = $state('');
  let token = $state('');
  let campo = $state<'nome' | 'password' | 'cerca' | 'token'>('nome');
  let errore = $state<string | null>(null);
  let attesa = $state(false);
  let luoghi = $state<S<'Place'>[]>([]);

  $effect(() => {
    if (!aperta) {
      password = token = '';
      return;
    }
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
    if (attesa) return;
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

  const creaAccount = () =>
    esegui(async () => {
      await luma.client.setup.general({ language: lingua });
      await luma.client.setup.admin({ username: nome.trim(), password, device_name: 'Display' });
      password = '';
    });
  const cercaLuoghi = () =>
    esegui(async () => {
      luoghi = (await luma.client.setup.places(cerca.trim())).items;
    });
  const scegliLuogo = (p: S<'Place'>) =>
    esegui(() => luma.client.setup.location({ name: p.name, latitude: p.latitude, longitude: p.longitude }));
  const salvaToken = () =>
    esegui(async () => {
      await luma.client.setup.tunnel(token.trim());
      token = '';
      tunnelSalvato = true;
    });
  const termina = () => esegui(() => luma.client.setup.complete());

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
        <p class="luma-sottotitolo">
          Serve per la console web e per le impostazioni. La password deve avere almeno 8 caratteri.
        </p>
        <label>
          Lingua dell’hub
          <select bind:value={lingua}><option value="it">Italiano</option><option value="en">Inglese</option></select>
        </label>
      {:else if passo === 'posizione'}
        <p class="luma-sottotitolo">Serve per meteo, alba e tramonto. Scrivi il nome del comune.</p>
      {:else if passo === 'tunnel'}
        <p class="luma-sottotitolo">
          Il token del tunnel Cloudflare permette di usare LUMA fuori casa. Puoi saltare questo passo e farlo dopo dalla
          console.
        </p>
      {:else}
        <p class="luma-sottotitolo">LUMA è configurato.</p>
      {/if}

      {#if passo && passo !== 'rete'}
        <div class="qr">
          {#if aperta}<CodiceQr testo={indirizzo} etichetta="Apri la console nella rete di casa" lato={132} />{/if}
          <p>
            Per continuare sul telefono, inquadra il codice oppure apri <strong>{indirizzo}</strong> dalla rete di casa.
          </p>
        </div>
      {/if}
      {#if errore}<p class="errore" role="alert">{errore}</p>{/if}
    </div>

    <div class="contenuto">
      {#if passo === 'rete'}
        <SceltaWifi attivo={aperta} />
      {:else if passo === 'account'}
        <Campo etichetta="Nome utente" valore={nome} attivo={campo === 'nome'} onclick={() => (campo = 'nome')} />
        <Campo
          etichetta="Password"
          valore={password}
          segreto
          attivo={campo === 'password'}
          onclick={() => (campo = 'password')}
        />
      {:else if passo === 'posizione'}
        <Campo etichetta="Comune" valore={cerca} attivo onclick={() => (campo = 'cerca')} />
        <Pulsante onclick={() => (saltaPosizione = true)} disabled={attesa}>Salta posizione</Pulsante>
        <div class="luoghi">
          {#each luoghi as p (`${p.latitude},${p.longitude}`)}
            <Pulsante onclick={() => scegliLuogo(p)}>{p.name}{p.region ? `, ${p.region}` : ''}</Pulsante>
          {/each}
        </div>
      {:else if passo === 'tunnel'}
        <Campo etichetta="Token del tunnel" valore={token} segreto attivo onclick={() => (campo = 'token')} />
        <Pulsante onclick={termina}>Salta</Pulsante>
      {:else}
        <Pulsante variante="primario" onclick={termina} {attesa} largo>Inizia</Pulsante>
      {/if}

      {#if aperta && passo && passo !== 'rete'}
        <Tastiera
          lunghezzaMax={campo === 'token' ? 4096 : campo === 'password' ? 256 : campo === 'nome' ? 32 : 64}
          valore={valore()}
          onchange={scrivi}
          oninvio={invio}
          invio={campo === 'nome' ? 'Avanti' : 'Conferma'}
          invioAttivo={!attesa}
        />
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
  select {
    background: var(--luma-surface);
    color: var(--luma-text);
    border: 0;
    border-radius: 12px;
    min-height: var(--luma-tocco);
    font: inherit;
    padding: 8px;
  }
  .luoghi {
    overflow-y: auto;
    min-height: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .qr {
    margin-top: auto;
    font-size: 13px;
    color: var(--luma-alpha-text-60);
  }
  .errore {
    color: var(--luma-accent-red);
    font-weight: 600;
  }
</style>
