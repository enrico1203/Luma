# LUMA

Hub smart home su Raspberry Pi 5, con due nodi Pi Zero 2 W e un ESP32. Questa repository contiene backend, frontend e codice dei nodi. L'app iPhone sta altrove.

## Prima di scrivere codice

1. Leggi `STATO.md`: cosa è fatto, cosa manca e come si prova. Aggiornalo alla fine di ogni sessione.
2. Leggi `piano.md`: requisiti (R), decisioni (D), fasi e punti aperti (H).
3. Per qualunque lavoro sull'interfaccia leggi `docs/design/README.md` e guarda la schermata in `docs/design/schermate/`. Non serve l'accesso a Figma.
4. Lavora sulla fase in corso. Non anticipare le successive senza chiederlo.

## Regole

- I punti H richiedono l'hardware. Non darli per risolti e non inventare modelli, pin o valori: usa il simulatore o il valore provvisorio indicato nel piano.
- Le decisioni "da confermare" hanno una proposta. Se una blocca il lavoro, chiedi.
- L'hub non ha LoRa. Il nodo 2 parla solo con il nodo 1, che inoltra all'hub via MQTT.
- Frontend e iPhone usano solo l'API pubblica. Ogni funzione dell'API deve essere raggiungibile dalla console web.
- Nel display si animano solo `transform` e `opacity`. Le altre regole di fluidità sono nella sezione 7 del piano.
- Colori solo dai token in `docs/design/token.css`.
- Il codice condiviso con i nodi deve funzionare da Python 3.13 in su.
- La repository è pubblica: nessun token, password, chiave, indirizzo privato o dato personale nei commit.
- Documenti, testi dell'interfaccia e pull request in italiano. Prima di chiuderli applica `.agents/skills/unslop/SKILL.md`. Nessuno slogan.

Se una scelta cambia, aggiorna `piano.md` nello stesso commit.
