<script lang="ts">
  // Video in diretta con WebRTC. Finché il video non si muove mostra un
  // fotogramma ogni due secondi: fuori casa resta così, perché dal tunnel
  // passano solo i fotogrammi.
  interface Props {
    descrizione: string;
    /** Manda l'offerta SDP all'hub e restituisce la risposta. */
    negozia: (sdp: string) => Promise<{ sdp: string }>;
    /** Indirizzo del fotogramma attuale. */
    fotogramma: (t: number) => string;
    /** Il fotogramma non è arrivato. */
    onerrore?: () => void;
    /** Diretta MJPEG senza ricodifica (webcam dell'hub, solo in casa). Se non arriva si torna a WebRTC. */
    mjpeg?: string;
  }
  let { descrizione, negozia, fotogramma, onerrore, mjpeg }: Props = $props();
  let mjpegFallito = $state(false);
  const conMjpeg = $derived(!!mjpeg && !mjpegFallito);

  const FOTOGRAMMA_MS = 2000;
  const CONTROLLO_MS = 1000;
  const FERMO_MS = 3000; // senza immagini nuove per questo tempo tornano i fotogrammi
  const ATTESA_MIN_MS = 10000;
  const ATTESA_MAX_MS = 300000;

  let video = $state<HTMLVideoElement>();
  let visibile = $state(false);
  let tentativo = $state(0);
  let t = $state(Date.now());
  // Fuori casa WebRTC non arriva mai, e ogni tentativo fa ricodificare il video all'hub: si diradano.
  let attesa = ATTESA_MIN_MS;

  async function collega(connessione: RTCPeerConnection) {
    connessione.addTransceiver('video', { direction: 'recvonly' });
    connessione.ontrack = ({ track }) => {
      if (video) video.srcObject = new MediaStream([track]);
    };
    await connessione.setLocalDescription();
    // Una sola richiesta: si aspetta che il browser abbia elencato i suoi indirizzi.
    await new Promise<void>((pronto) => {
      const controlla = () => connessione.iceGatheringState === 'complete' && pronto();
      connessione.onicegatheringstatechange = controlla;
      controlla();
    });
    const { sdp } = await negozia(connessione.localDescription!.sdp);
    await connessione.setRemoteDescription({ type: 'answer', sdp });
  }

  $effect(() => {
    void tentativo;
    if (conMjpeg) return;
    const connessione = new RTCPeerConnection();
    collega(connessione).catch(() => undefined); // ci pensa il prossimo controllo
    // Senza immagini l'evento "playing" arriva e il tempo avanza lo stesso, con un quadro nero di
    // 2 pixel: contano solo i fotogrammi ricevuti.
    let ricevuti = 1;
    let avanzato = Date.now();
    const controllo = setInterval(() => {
      if (document.hidden) {
        avanzato = Date.now(); // in secondo piano il browser ferma il video
        return;
      }
      const fotogrammi = video?.getVideoPlaybackQuality().totalVideoFrames ?? 0;
      if (fotogrammi > ricevuti) {
        ricevuti = fotogrammi;
        avanzato = Date.now();
        visibile = true;
        attesa = ATTESA_MIN_MS;
        return;
      }
      const fermo = Date.now() - avanzato;
      if (fermo > FERMO_MS) visibile = false;
      if (fermo > attesa) {
        attesa = Math.min(attesa * 2, ATTESA_MAX_MS);
        tentativo++;
      }
    }, CONTROLLO_MS);
    return () => {
      clearInterval(controllo);
      connessione.close();
      visibile = false;
    };
  });

  $effect(() => {
    if (visibile || conMjpeg) return;
    const id = setInterval(() => (t = Date.now()), FOTOGRAMMA_MS);
    return () => clearInterval(id);
  });
</script>

{#if conMjpeg}
  <img src={mjpeg} alt={descrizione} onerror={() => (mjpegFallito = true)} />
{:else if !visibile}<img src={fotogramma(t)} alt={descrizione} onerror={onerrore} />{/if}
<video
  bind:this={video}
  aria-label={descrizione}
  class:visibile
  autoplay
  muted
  playsinline
></video>

<style>
  img,
  video {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  video {
    opacity: 0;
  }
  video.visibile {
    opacity: 1;
  }
</style>
