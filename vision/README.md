# vision

Guarda la webcam dell'hub e manda al backend movimento, persone, volti, mani, gesti e clip (piano, D-17). Il backend apre `GET /events` quando `LUMA_HUB_CAMERA` è impostata e riceve una riga JSON per evento. Il formato è descritto in testa a `luma_vision.py`.

I fotogrammi arrivano da go2rtc come MJPEG, senza ricodifica. Ogni terzo fotogramma (5 al secondo) si confronta con il precedente in un'immagine da 64×36, come sul nodo. I modelli partono solo durante un movimento o mentre qualcuno guarda il debug. Le immagini non escono dal servizio; le clip le scarica il backend, che poi le cancella.

Modelli di MediaPipe (Apache 2.0), scaricati nella build con l'impronta SHA-256:

| Modello | Cosa trova | Tempo sul Pi 5, 640×360 |
| --- | --- | --- |
| EfficientDet-Lite0 int8 | persone e 80 tipi di oggetti | 57 ms, un fotogramma su due |
| BlazeFace | volti | 7 ms |
| Gesture Recognizer | mani, 21 punti, 7 gesti | 48 ms; in modalità video segue la mano |

Una persona vale se l'oggetto "persona" ha almeno 0,55 (0,75 se prende più di metà immagine) e ricompare nello stesso punto all'analisi successiva: da solo il modello vede spesso persone grandi dove non ce ne sono. EfficientDet-Lite2 non ha fatto meglio sulle stesse scene e costa 182 ms (int8) o più di 400 ms.

Una clip di movimento comincia 3 secondi prima del movimento, dura almeno 30 secondi e finisce 5 secondi dopo l'ultimo movimento, entro 90 secondi.

Se l'opzione è accesa, `vision` legge il microfono da `voice` (`LUMA_VISION_AUDIO`), tiene in memoria gli ultimi 98 secondi e a fine clip aggiunge il pezzo giusto al video, senza ricodificarlo. Se il microfono manca la clip resta muta e il backend riceve l'errore.

## Consumi misurati il 18/12

- Senza movimento: circa il 2% di un core per vision, l'1% per go2rtc.
- Durante un movimento o con il debug aperto: dal 35 al 70% di un core, secondo quante mani e persone ci sono.
- Una clip: ffmpeg ricodifica a 640 punti solo mentre registra.

## Gesti

`pollice_su`, `pollice_giu`, `mano_aperta`, `pugno`, `indice_su`, `vittoria`, `ti_amo`. Un gesto vale se resta uguale per tre analisi di fila (circa mezzo secondo) e lo stesso gesto non si ripete prima di 3 secondi. Nelle routine è il trigger `gesture`, oppure `camera_detection`. Con la stessa regola una mano qualsiasi produce l'evento `hand`, che `camera_detection` chiama `mano`.

## Limiti

- Riconosce che c'è un volto, non di chi è.
- Le soglie (movimento, gesti, oggetti) sono state provate con poche scene. Vanno controllate nella stanza vera, con luce di giorno e di sera.
- Con la webcam rivolta al soffitto non trova niente: va puntata dove passano le persone.

## Prove

I test non richiedono modelli né webcam: `python -m pytest vision/tests`, con `PYTHONPATH=vision`, `opencv-contrib-python`, `numpy` e `pytest`. Per la clip serve `ffmpeg`.
