# Kiosk

Chromium a schermo intero sul display da 7" (1024×600) del Pi 5. Apre `http://127.0.0.1:8081/`, l'ascoltatore locale di Caddy riservato al display (piano, sezione 9).

Variante scelta per H-01: **X di lightdm sull'host e Chromium sull'host**, avviato da un'unità systemd con l'utente della sessione grafica. Il confronto con Chromium in un container è in `MISURE.md`.

## File

| File | Cosa fa |
|---|---|
| `luma-kiosk.sh` | aspetta lo schermo X, disattiva lo spegnimento automatico, nasconde il cursore, prepara un profilo pulito e avvia Chromium |
| `luma-kiosk.service.in` | unità systemd; `install.sh` sostituisce cartella e utente |
| `attesa.html` | pagina locale scura mostrata finché Caddy non risponde, poi passa all'interfaccia |
| `kiosk.env.example` | modello di `/etc/luma/kiosk.env` |
| `container/` | immagine della variante in container, usata solo per il confronto |
| `tools/` | misure: client DevTools, pagina di prova animata, script di confronto |

## Comportamento

- **Si riavvia se cade.** `Restart=always`, 3 s di attesa, nessun limite di tentativi. `luma-hostd` lo riavvia a richiesta con `kiosk_restart` (`systemctl restart luma-kiosk`).
- **Parte anche se l'interfaccia non è pronta.** Apre `attesa.html`, che riprova ogni secondo e poi ogni 3 s. Dopo 5 tentativi mostra "LUMA si sta avviando".
- **Lo schermo non si spegne da solo.** All'avvio `xset s off s noblank -dpms`. Accendere e spegnere spetta a LUMA, con `display_power` di `luma-hostd`.
- **Cursore nascosto** con `unclutter-xfixes`: compare solo se si muove un mouse vero.
- **Profilo pulito a ogni avvio** in `/run/luma-kiosk` (memoria, cancellato all'arresto): niente sessioni da ripristinare né avvisi di chiusura anomala. Il kiosk non conserva dati nel browser: l'accesso arriva dall'ascoltatore locale.
- **DevTools chiuso** salvo `LUMA_KIOSK_DEBUG_PORT` in `/etc/luma/kiosk.env`, che lo apre solo su 127.0.0.1. Serve per le misure, non va lasciato acceso.

Il kiosk chiama direttamente `/usr/lib/chromium/chromium`, non lo script `/usr/bin/chromium`, così le opzioni di `/etc/chromium.d/` (per esempio quelle di DietPi) non cambiano il comportamento senza che si veda.

## Opzioni di Chromium (H-04)

| Opzione | Perché |
|---|---|
| `--kiosk` | schermo intero senza barre né uscita |
| `--enable-gpu-rasterization --ignore-gpu-blocklist` | senza, la rasterizzazione sul V3D del Pi 5 resta in software (`chrome://gpu`: `Rasterization: Software only`) e i fotogrammi del compositore peggiorano. Misure in `MISURE.md` |
| `--ozone-platform=x11` | usa X anche se un giorno ci fosse anche Wayland |
| `--touch-events=enabled` | eventi touch sempre attivi per il pannello USB |
| `--disable-pinch` | niente zoom con due dita |
| `--overscroll-history-navigation=0`, `--disable-features=OverscrollHistoryNavigation` | uno scorrimento orizzontale non torna alla pagina precedente |
| `--disable-translate`, `--disable-features=Translate,TranslateUI` più `translate.enabled=false` nelle preferenze | nessuna proposta di traduzione |
| `--lang=it --accept-lang=it-IT,it` | lingua dell'interfaccia e delle richieste |
| `--noerrdialogs --disable-infobars --no-first-run --no-default-browser-check --disable-session-crashed-bubble --hide-crash-restore-bubble` | nessuna finestra o barra sopra l'interfaccia |
| `--autoplay-policy=no-user-gesture-required` | la sveglia suona senza un tocco precedente |
| `--password-store=basic` | nessuna richiesta del portachiavi di sistema |
| `--check-for-update-interval=31536000 --disable-component-update` | nessun aggiornamento in background: Chromium si aggiorna con apt |
| `--disable-features=MediaRouter` | niente ricerca di dispositivi Cast in rete |
| `--disk-cache-size=67108864` | cache limitata a 64 MB, perché il profilo sta in memoria |

`--enable-zero-copy` non è attiva: nelle misure non cambia nulla (vedi `MISURE.md`). Il gesto di pizzico e il trascinamento della pagina vanno comunque bloccati anche nel frontend con `touch-action` e `overscroll-behavior: none`.

## Prova a mano

Con lightdm attivo e il servizio fermo (`systemctl stop luma-kiosk`):

```sh
sudo -u <utente del display> env DISPLAY=:0 XAUTHORITY=/home/<utente>/.Xauthority \
  LUMA_KIOSK_URL=http://127.0.0.1:8099/ LUMA_KIOSK_DEBUG_PORT=9222 host/kiosk/luma-kiosk.sh
```

Le misure si ripetono con `tools/confronto.sh` (istruzioni in `MISURE.md`).

## Produzione

Il piano prevede Raspberry Pi OS Lite: lì serve una sessione X minima con accesso automatico, senza desktop. Sul Pi di sviluppo c'è DietPi con lightdm e MATE: il kiosk copre il desktop a schermo intero e funziona così com'è, ma pannello, dock e gestore delle finestre di MATE restano in memoria e il gestore delle finestre compone lo schermo. La scelta della sessione minima (per esempio lightdm con una sessione che avvia solo un gestore di finestre leggero) è un passo da fare quando si prepara il sistema definitivo e non cambia questa cartella.
