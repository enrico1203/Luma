"""Tempo di trasmissione LoRa con la formula di Semtech (AN1200.13, datasheet SX1262).

Il modulo Waveshare SX1262 868M espone solo la "velocità radio" (air rate).
Il datasheet non dice quale combinazione di fattore di diffusione (SF) e banda
(BW) usa per ognuna. La tabella ``AIR_RATES`` è **provvisoria (H-07)**: per
ogni velocità prende la combinazione SF/BW con CR 4/5 la cui velocità
nominale è più vicina a quella dichiarata. Anche preambolo (8 simboli),
intestazione esplicita, CRC attivo e nessun byte aggiunto dal modulo sono
ipotesi. Vanno sostituite con i tempi misurati nella prova di portata.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "LoraParams",
    "AIR_RATES",
    "MODULE_OVERHEAD_BYTES",
    "lora_airtime",
    "airtime_for_air_rate",
    "params_for_air_rate",
]

# byte che il modulo potrebbe aggiungere al nostro pacchetto: ignoti (H-07)
MODULE_OVERHEAD_BYTES = 0


@dataclass(frozen=True)
class LoraParams:
    sf: int
    bw_hz: int
    cr: int = 1  # 1..4 per 4/5..4/8
    preamble: int = 8
    explicit_header: bool = True
    crc: bool = True

    @property
    def nominal_bps(self) -> float:
        return self.sf * self.bw_hz / (2**self.sf) * 4 / (4 + self.cr)


# kbps dichiarati -> parametri ipotizzati (H-07)
AIR_RATES: dict[float, LoraParams] = {
    0.3: LoraParams(12, 125_000),  # 293 bps
    1.2: LoraParams(11, 250_000),  # 1074 bps
    2.4: LoraParams(11, 500_000),  # 2148 bps
    4.8: LoraParams(10, 500_000),  # 3906 bps
    9.6: LoraParams(9, 500_000),  # 7031 bps
    19.2: LoraParams(7, 500_000),  # 21875 bps
    38.4: LoraParams(6, 500_000),  # 37500 bps
    62.5: LoraParams(5, 500_000),  # 62500 bps
}


def params_for_air_rate(air_rate_kbps: float) -> LoraParams:
    for rate, params in AIR_RATES.items():
        if math.isclose(rate, air_rate_kbps):
            return params
    raise ValueError(f"velocità radio {air_rate_kbps} non prevista")


def lora_airtime(payload_len: int, p: LoraParams) -> float:
    """Secondi in aria per ``payload_len`` byte."""
    if payload_len < 0:
        raise ValueError("lunghezza negativa")
    t_sym = (2**p.sf) / p.bw_hz
    # ottimizzazione per bassa velocità obbligatoria sopra 16 ms di simbolo
    de = 1 if t_sym > 0.016 else 0
    ih = 0 if p.explicit_header else 1
    crc = 1 if p.crc else 0
    # SF5 e SF6 sull'SX126x (datasheet, 6.1.4): 6.25 simboli di sincronismo e
    # 20 bit di intestazione se esplicita, senza l'ottimizzazione per bassa velocità
    if p.sf <= 6:
        num = 8 * payload_len + 16 * crc - 4 * p.sf + 20 * (1 - ih)
        n_payload = 8 + math.ceil(max(num, 0) / (4 * p.sf)) * (p.cr + 4)
        t_preamble = (p.preamble + 6.25) * t_sym
    else:
        num = 8 * payload_len - 4 * p.sf + 28 + 16 * crc - 20 * ih
        n_payload = 8 + max(math.ceil(num / (4 * (p.sf - 2 * de))) * (p.cr + 4), 0)
        t_preamble = (p.preamble + 4.25) * t_sym
    return t_preamble + n_payload * t_sym


def airtime_for_air_rate(packet_len: int, air_rate_kbps: float) -> float:
    return lora_airtime(packet_len + MODULE_OVERHEAD_BYTES, params_for_air_rate(air_rate_kbps))
