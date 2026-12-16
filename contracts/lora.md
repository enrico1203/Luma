# Formato radio LoRa

Riassume la sezione 11 del piano. L'implementazione di riferimento è `shared/luma_proto`, usata da ponte, nodo 2 e simulatori.

## Pacchetto

| Campo | Byte | Note |
|---|---|---|
| Versione e tipo | 1 | 4 bit versione (1), 4 bit tipo |
| Rete | 1 | |
| Destinatario | 1 | 0 = ponte, 255 = tutti |
| Mittente | 1 | |
| Contatore | 4 | big endian, mai riusato per la stessa chiave |
| Contenuto cifrato | 0–224 | AES-CCM 128 |
| Codice di autenticazione | 8 | tag CCM |

Nonce CCM (13 byte): rete, mittente, destinatario, contatore, 6 byte di zeri, versione e tipo. I primi 8 byte del pacchetto sono anche dati autenticati.

Tipi: 1 telemetria, 2 evento, 3 conferma, 4 configurazione, 5 comando, 6 presenza.

## Contenuto

- **Telemetria:** `seq` (4), mappa dei sensori (2), poi i valori nell'ordine della mappa. Bit: 0 temperatura (int16, centesimi di grado), 1 umidità (uint16, centesimi), 2 pressione (uint16, decimi di hPa), 3 luce (uint24, lux), 4 UV (uint8, decimi), 5 VOC (uint16), 6 batteria (uint16, mV). Più letture arretrate possono stare in un pacchetto: un byte di quantità e, per ognuna, uno scarto in secondi (uint16) dalla più recente.
- **Conferma:** contatore del pacchetto confermato (4), esito (1). Per telemetria e presenza il ponte aggiunge una finestra di ricezione facoltativa di 8 byte. I primi 4 indicano la base, gli altri 4 una maschera, entrambi in ordine big endian. Il bit i vale 1 se il ponte ha ricevuto la lettura di sequenza base + i. Una conferma di presenza senza finestra non modifica la coda delle letture.
- **Configurazione:** revisione (4), poi coppie chiave-valore compatte (vedi `luma_proto.config_diff`).
- **Comando:** identificativo breve (2), codice del comando (1), argomenti.
- **Presenza:** `seq`, revisione attiva, versione, tempo di accensione, ultimo errore abbreviato.

## Regole

- Il contatore si salva su disco a blocchi di 64: dopo un riavvio si riparte dal blocco successivo.
- Il ricevente tiene il contatore più alto per mittente e scarta tutto ciò che non è maggiore.
- Tempo di trasmissione stimato con la formula di Semtech sui parametri radio, conteggiato in una finestra mobile di un'ora: oltre l'1% (36 s) si trattiene tutto tranne conferme ed eventi urgenti.
