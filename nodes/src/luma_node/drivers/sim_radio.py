"""Radio simulata collegata a ``sim_lora`` (in memoria o via TCP)."""

from __future__ import annotations

from .radio import RadioError, RadioParams, RxFrame

__all__ = ["SimRadio"]


def _sim_params(p: RadioParams):
    from sim_lora.channel import RadioParams as SimParams

    return SimParams(channel=p.channel, air_rate_kbps=p.air_rate_kbps, network=p.network, power_dbm=p.power_dbm)


class SimRadio:
    """``target`` è un ``sim_lora.Channel`` oppure una stringa ``host:porta`` del server."""

    def __init__(self, target, name: str):
        self.target = target
        self.name = name
        self.params = RadioParams()
        self._port = None

    async def open(self, params: RadioParams) -> None:
        self.params = params
        if isinstance(self.target, str):
            from sim_lora.client import connect

            host, _, port = self.target.rpartition(":")
            try:
                self._port = await connect(host or "127.0.0.1", int(port), self.name, _sim_params(params))
            except OSError as exc:
                raise RadioError(f"canale simulato {self.target} non raggiungibile: {exc}") from exc
        else:
            self._port = self.target.attach(self.name, _sim_params(params))

    async def configure(self, params: RadioParams) -> None:
        self.params = params
        if self._port is not None:
            self._port.set_params(_sim_params(params))

    async def send(self, data: bytes) -> float:
        if self._port is None:
            raise RadioError("radio non aperta")
        try:
            return await self._port.transmit(data)
        except ConnectionError as exc:
            raise RadioError(str(exc)) from exc

    async def receive(self) -> RxFrame:
        if self._port is None:
            raise RadioError("radio non aperta")
        try:
            f = await self._port.receive()
        except ConnectionError as exc:
            raise RadioError(str(exc)) from exc
        return RxFrame(f.data, f.rssi, f.snr)

    async def close(self) -> None:
        if self._port is not None:
            self._port.close()
            self._port = None
