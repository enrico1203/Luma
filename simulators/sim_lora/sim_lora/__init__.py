"""Canale LoRa simulato per LUMA (simulatore ``sim-lora``).

- ``Channel`` e ``Port``: canale in memoria, nello stesso processo;
- ``server``: lo stesso canale come processo TCP, per nodi in container diversi;
- ``client.connect``: porta remota con la stessa interfaccia di ``Port``.
"""

from .channel import Channel, ChannelConfig, Port, RadioParams, RxFrame

__all__ = ["Channel", "ChannelConfig", "Port", "RadioParams", "RxFrame"]
