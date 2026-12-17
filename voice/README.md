# voice

Ascolta il microfono dell'hub, riconosce "Hey Luma" e trascrive la frase (piano, R-52). Il backend apre `GET /listen` quando la voce è attiva nelle impostazioni di Luma Agent e riceve una riga JSON per evento. Il formato è descritto in testa a `luma_voice.py`.

L'audio non lascia il contenitore e non si salva. Di ogni frase il modello guarda i primi due secondi; se non comincia con "Hey Luma" il resto si scarta senza trascriverlo.

Un solo modello fa da parola di attivazione e da trascrizione: Parakeet TDT 0.6B v3 di NVIDIA (CC BY 4.0), convertito da [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), con Silero VAD (MIT) per sapere quando qualcuno parla. Le misure che hanno portato alla scelta sono in `piano.md` (D-21 e D-22).

## Limiti

- "Hey Luma" va detto all'inizio della frase, dopo una pausa di almeno 0,8 secondi.
- Il modello occupa circa 900 MB di memoria mentre la voce è attiva.
- Le misure usano voci sintetiche. Con persone vere, a qualche metro dal microfono, vanno rifatte (H-05).

## Prove

I test non richiedono i modelli: `python -m pytest voice/tests`, con `PYTHONPATH=voice`, `sherpa-onnx`, `numpy` e `pytest` installati.

Per provare il servizio senza microfono si indica un file WAV a 16 kHz, mono, 16 bit in `LUMA_SIM_MICROPHONE`. Il file parte quando il backend comincia ad ascoltare.
