# Riferimenti di design

Esportati da Figma il 16 dicembre 2026, file `SMART-IoT`, pagina `mockup`. Chi sviluppa usa questa cartella e non ha bisogno di aprire Figma.

Se il design cambia in Figma, la cartella va esportata di nuovo. In caso di differenza vale ciò che è scritto qui finché non si aggiorna.

## Come usarla

1. Guarda l'immagine in `schermate/`.
2. Prendi misure, spaziature, font e colori dal file con lo stesso nome in `specifiche/`.
3. Usa le variabili di `token.css`. Nessun colore scritto a mano nei componenti.
4. Controlla in `prototipo.json` cosa apre ogni elemento.

Nelle specifiche `x` e `y` sono relative all'elemento che contiene. I valori come `color/surface` sono token: in CSS diventano `--luma-surface`. `layout` descrive direzione, distanza e margini interni (alto, destra, basso, sinistra).

## Schermate

Le immagini sono al doppio della dimensione reale. Il display è 1024×600.

| File | Schermata | Tema | Uso |
|---|---|---|---|
| `home` | Home | chiaro | display |
| `striscia-led` | Luci, striscia LED | chiaro | display |
| `clima` | Dati del nodo in giardino | chiaro | display |
| `telecamera` | Video e movimenti | chiaro | display |
| `routine` | Elenco e creazione SE/ALLORA | chiaro | display |
| `musica` | Riproduzione Spotify | chiaro | display |
| `aggiungi-nodo` | Scelta dei sensori, passo 2 di 3 | chiaro | display |
| `striscia-led-scura`, `musica-scura` | Le stesse schermate di sera | scuro | display |
| `mini-player` | Barra della musica | scuro | componente |
| `app-casa`, `app-striscia-led`, `app-telecamera`, `app-routine` | App iPhone, 393×852 | chiaro | altra repository, qui solo come riferimento |

Il tema chiaro è quello principale. `home`, `clima`, `telecamera`, `routine` e `aggiungi-nodo` non hanno una versione scura disegnata: si ottiene cambiando i token.

**Non ancora disegnate:** configurazione WiFi, prima accensione, impostazioni, PIN, sveglia che suona, liste, calendario, notizie, notifiche, schermo a riposo, routine da obiettivo, passi 1 e 3 dell'aggiunta di un nodo, la console web. Vanno costruite con gli stessi token e componenti, e mostrate prima di considerarle finite.

## Regole visive

- **Font:** Plus Jakarta Sans per tutto, Aboreto solo per la scritta LUMA. Da includere nel progetto, senza richieste esterne.
- **Titoli di schermata** 34 ExtraBold, titoli di scheda da 18 a 22 Bold, testo da 14 a 16 Medium, testo minimo 12.
- **Schede:** raggio 24, margine interno 20, distanza 16, nessun bordo nel tema chiaro.
- **Area toccabile:** almeno 44×44.
- **Testo sull'arancio:** scuro (`#121110`). Il bianco sull'arancio non ha contrasto sufficiente.
- **Barra laterale:** 84 di larghezza, voci da 52×52. La voce attiva ha sfondo `alpha/accent-18` e icona `accent`.
- **Icone:** 34 file SVG in `icone/`, 24×24, tratto 2, colore ereditato dal testo. `chat` e `bell` non vengono da Figma: sono state aggiunte con Luma Agent e le notifiche.

Nomi, orari, temperature, impegni e brani sono esempi e non vanno scritti nel codice.

## Console web

La console non ha schermate in Figma. Riprende lo stile della schermata `routine`: elenco di voci a sinistra e dettaglio in una scheda a destra, titoli di sezione arancio maiuscoli, blocchi grigi dentro le schede, scelte brevi come pulsanti tondi. Su telefono le due colonne vanno una sotto l'altra.

Gli elementi comuni stanno in `frontend/apps/console/src/stile.css`, nella sezione "Elementi comuni delle pagine", ognuno con un commento: `.due-colonne`, `.voce`, `.tratteggio`, `h2.sezione`, `.blocco`, `.scelte`, `.pillola`, `.piede`, `.punto`, `.etichetta`, `.valori`, `.righe`, `.vuoto`, `.fascia` e gli altri. Una pagina nuova usa questi e non ne ridefinisce di simili. `.scelte` serve per scegliere una voce fra tante, `.pillola` per un interruttore che si accende e si spegne da solo. Nel `.piede` l'azione principale sta a destra e quella pericolosa a sinistra. Un'eliminazione dentro una riga o un blocco usa `button.leggero.pericolo`, testo rosso senza sfondo. La voce scelta ha `class:scelta` e `aria-current`; su telefono, toccata una voce, `mostraDettaglio()` di `src/lib/dettaglio.ts` porta in vista la scheda del dettaglio.

## Striscia LED

La luce è fatta di strati trasparenti sopra la foto della parete spenta. Si muovono solo `transform` e `opacity`, quindi l'animazione resta a carico della GPU.

Base: `immagini/parete-spenta-868x175.png`. Strati in `immagini/luce/`, tutti alti 175.

| Animazione | Strati | Movimento | Durata |
|---|---|---|---|
| Tinta unita | `tinta` | fermo | |
| Onda | `onda` | da −304 a 0 in orizzontale, poi riparte | 2,4 s lineare |
| Respiro | `tinta` | opacità da 1 a 0,1 e ritorno | 1,7 s per tratto, morbida |
| Arcobaleno | `arcobaleno` | da −880 a 0, poi riparte | 6 s lineare |
| Scia | `scia` | da −960 a 868, poi riparte | 2,8 s lineare |
| Fuoco | `fuoco1`, `fuoco2`, `fuoco3` | dissolvenza in ciclo | 0,32 s per passaggio |
| Scintille | da `scintille1` a `scintille4` | dissolvenza in ciclo | 0,6 s per passaggio |
| Tramonto | `tramonto` | da 0 a −412 e ritorno | 5 s per tratto, morbida |

Gli strati sono arancioni. Per gli altri colori della schermata servono strati neutri da colorare: è un lavoro della fase 3.

Nelle schede piccole si usano le immagini ferme `immagini/parete-<animazione>.jpg` e `parete-spenta.jpg`.

Comportamento, uguale in tutte le schermate:

- l'interruttore spegne la luce e la descrizione diventa "Spenta";
- scegliere un'animazione accende la striscia se è spenta;
- il cerchio attorno al colore scelto compare solo con le animazioni che usano un colore: Tinta unita, Onda, Respiro, Scia.

## Comandi collegati alle schermate

### Striscia LED, con WLED via MQTT

| Controllo | Comando su `luma/led/api` |
|---|---|
| Accensione | `{"on":true}` e `{"on":false}` |
| Luminosità 70% | `{"bri":178}` |
| Colore | `{"seg":[{"col":[[255,122,0]]}]}` |
| Animazione | `{"seg":[{"fx":ID}]}` |
| Segui il suono | passa a un effetto audio-reattivo, quindi a un altro `fx` |
| In linea | lettura di `luma/led/status`: `online` o `offline` |

### Musica, API Web di Spotify

| Controllo | Endpoint |
|---|---|
| Copertina, titolo, artista, tempi | `GET /me/player/currently-playing` |
| Play e pausa | `PUT /me/player/play`, `PUT /me/player/pause` |
| Avanti e indietro | `POST /me/player/next`, `POST /me/player/previous` |
| Barra di avanzamento | `PUT /me/player/seek` |
| Casuale e ripeti | `PUT /me/player/shuffle`, `PUT /me/player/repeat` |
| Volume | `PUT /me/player/volume` |
| Coda | `GET /me/player/queue` |
| Dispositivi | `GET /me/player/devices`, `PUT /me/player` |

Spotify ha cambiato le regole per gli sviluppatori nel 2026: questi endpoint vanno riprovati prima della fase 8. Il frontend non li chiama mai direttamente, passa sempre dal backend di LUMA.

## Contenuto della cartella

```text
docs/design/
├── schermate/          14 immagini
├── specifiche/         misure di ogni schermata e dei componenti
├── icone/              34 SVG
├── immagini/           foto della parete, della telecamera e del nodo
│   └── luce/           strati trasparenti della striscia LED
├── token.css           colori pronti, tema chiaro e scuro
├── token.json          gli stessi valori, con i nomi di Figma
└── prototipo.json      cosa apre ogni elemento
```

Le foto della parete, dell'ingresso e del nodo sono generate con l'IA. Il contenitore del nodo è un'ipotesi e andrà sostituito con quello vero.
