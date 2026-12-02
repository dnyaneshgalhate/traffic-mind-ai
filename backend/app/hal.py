"""Hardware abstraction layer: the same controller drives virtual, Arduino, or both outputs."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from .serial_link import PySerialTransport, SerialLink
from .signals import SignalState, all_red, encode


class SignalOutput(ABC):
    kind = "abstract"

    @abstractmethod
    def apply(self, state: SignalState, seq: int) -> None: ...

    def estop(self) -> None: ...

    def reset_estop(self) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    @abstractmethod
    def status(self) -> dict: ...


class VirtualOutput(SignalOutput):
    kind = "virtual"

    def __init__(self) -> None:
        self.state: SignalState = all_red()
        self.seq = 0

    def apply(self, state: SignalState, seq: int) -> None:
        self.state, self.seq = dict(state), seq

    def estop(self) -> None:
        self.state = all_red()

    def status(self) -> dict:
        return {"kind": "virtual", "connected": True, "state": encode(self.state), "seq": self.seq}


class ArduinoOutput(SignalOutput):
    kind = "arduino"

    def __init__(self, link: SerialLink) -> None:
        self.link = link

    @classmethod
    def from_port(cls, port: str, baud: int, on_event) -> "ArduinoOutput":
        link = SerialLink(lambda: PySerialTransport(port, baud), on_event=on_event)
        return cls(link)

    def start(self) -> None:
        self.link.start()

    def stop(self) -> None:
        self.link.stop()

    def apply(self, state: SignalState, seq: int) -> None:
        self.link.enqueue_state(state)

    def estop(self) -> None:
        self.link.estop()

    def reset_estop(self) -> None:
        self.link.reset_estop()

    def status(self) -> dict:
        return self.link.status()

    def recent_log(self) -> list:
        return self.link.recent_log()


class CombinedOutput(SignalOutput):
    kind = "both"

    def __init__(self, outputs: List[SignalOutput]) -> None:
        self.outputs = outputs

    def apply(self, state: SignalState, seq: int) -> None:
        for o in self.outputs:
            o.apply(state, seq)

    def estop(self) -> None:
        for o in self.outputs:
            o.estop()

    def reset_estop(self) -> None:
        for o in self.outputs:
            o.reset_estop()

    def start(self) -> None:
        for o in self.outputs:
            o.start()

    def stop(self) -> None:
        for o in self.outputs:
            o.stop()

    def status(self) -> dict:
        return {"kind": "both", "outputs": [o.status() for o in self.outputs]}
