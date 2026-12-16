"""Codice condiviso tra hub, nodi e simulatori di LUMA.

Moduli principali:

- ``schema``: validazione della configurazione dei nodi contro lo schema JSON;
- ``config``: dataclass della configurazione con i valori predefiniti;
- ``packet``: pacchetto radio cifrato con AES-CCM (contracts/lora.md);
- ``payloads``: contenuto dei pacchetti (telemetria, evento, conferma, configurazione, comando, presenza);
- ``compact`` e ``config_diff``: coppie chiave-valore compatte e differenze tra configurazioni;
- ``replay``, ``counter``: protezione dalle ripetizioni e contatore persistito;
- ``airtime``, ``dutycycle``: tempo di trasmissione e limite dell'1%;
- ``enroll``: formato dell'abbinamento dei nodi;
- ``topics``: nomi dei topic MQTT.
"""

__version__ = "0.1.0"
PROTOCOL_VERSION = 1
