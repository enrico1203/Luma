# LUMA

Hub per la casa su Raspberry Pi 5 con display touch da 7". Comanda luci, sensori, telecamere e musica, mostra calendario, meteo e notizie, e si usa dal display, dalla console web, dall'app iPhone e con la voce ("Hey Luma"). Da fuori casa si raggiunge solo attraverso un tunnel Cloudflare, senza porte aperte.

![Home del display](docs/screenshot/home.png)

## Il display

Gli screenshot sono dell'interfaccia vera, a 1024 × 600, con dati d'esempio.

| | |
|---|---|
| ![Calendario](docs/screenshot/calendario.png) | ![Musica](docs/screenshot/musica.png) |
| **Calendario**: eventi dell'hub, di Google e di Microsoft insieme, ognuno con il suo colore. Si creano e si modificano dal display. | **Musica**: Spotify, con coda, dispositivi e preferiti. |
| ![Luci](docs/screenshot/luci.png) | ![Clima](docs/screenshot/clima.png) |
| **Luci**: striscia LED con WLED, colori, animazioni e modalità che segue il suono. | **Clima**: misure dei nodi, con lo storico delle ultime 24 ore o 7 giorni. |
| ![Routine](docs/screenshot/routine.png) | ![Impostazioni](docs/screenshot/impostazioni.png) |
| **Routine**: "SE succede questo ALLORA fai quello", da un sensore o da un obiettivo. | **Impostazioni**: tema, riposo dello schermo, rete, nodi. Protette dal PIN. |
| ![Prima accensione](docs/screenshot/prima-accensione.png) | ![Tema scuro](docs/screenshot/home-scuro.png) |
| **Prima accensione**: account, posizione e accesso da fuori casa, dal display o dal telefono con il QR. | **Tema scuro**: in automatico quando la webcam vede la stanza buia, altrimenti dopo il tramonto. |

## Cosa fa

- **Casa**: dispositivi, stanze, storico delle misure, striscia LED.
- **Nodi**: due Raspberry Pi Zero 2 W. Il primo ha lo schermo e-ink; il secondo ha i sensori, sta all'esterno e parla via LoRa con il primo, che inoltra all'hub.
- **Telecamere**: movimento e clip dal nodo; la webcam dell'hub riconosce persone, volti, mani e gesti, accende lo schermo quando vede qualcuno e misura la luce della stanza.
- **Routine**: trigger da sensori, orari, alba e tramonto, calendario, gesti, Telegram.
- **Calendario**: locale, senza account, più Google e Microsoft in lettura e scrittura, anche insieme.
- **Servizi**: meteo, notizie, pacchi, raccolta differenziata, Telegram, Spotify, speed test.
- **Widget della Home**: orologi, meteo animato, previsioni, alba e tramonto, fase lunare, calendario del mese, aria fuori, velocità di internet.
- **Luma Agent**: assistente collegato a un modello scelto dall'utente, che usa l'API come strumenti e chiede conferma prima di cambiare qualcosa.

## Com'è fatto

| Parte | Tecnologia |
|---|---|
| Backend | Python 3.14, FastAPI, PostgreSQL 18, Mosquitto |
| Display e console | Svelte 5, Vite, TypeScript |
| Telecamere | go2rtc, MediaPipe |
| Host | `luma-hostd` (rete, display), Chromium in modalità kiosk |
| Accesso esterno | Cloudflare Tunnel |
| Nodi | Python 3.13, LoRa con pacchetti cifrati AES-CCM |

Tutto gira in Docker sul Pi, tranne `luma-hostd` e il kiosk. Lo schema completo, i servizi e dove sta il codice sono in [docs/panoramica.md](docs/panoramica.md).

## Documentazione

- [docs/panoramica.md](docs/panoramica.md): infrastruttura, funzioni e cartelle.
- [STATO.md](STATO.md): cosa è fatto e provato, cosa manca, come si eseguono i test.
- [piano.md](piano.md): requisiti, decisioni, fasi, punti che richiedono l'hardware.
- [contracts/api.md](contracts/api.md) e `contracts/openapi.json`: l'API.
- [docs/design/README.md](docs/design/README.md): schermate di riferimento, colori e icone.
- [AGENTS.md](AGENTS.md): regole per chi sviluppa, persone o agenti.

## Licenza

Apache 2.0, vedi [LICENSE](LICENSE).
