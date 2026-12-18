from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from ..domain.models import DeviceCapabilities, DeviceInfo, SweepConfig, SweepPoint

ProgressCallback = Callable[[str], None]


class VNAError(Exception):
    pass


class TransportError(VNAError):
    pass


class TransportTimeout(TransportError):
    pass


class DeviceError(VNAError):
    pass


class OperationCancelled(DeviceError):
    pass


class Transport(ABC):
    @property
    @abstractmethod
    def is_open(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def open(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def write(self, data: bytes) -> None:
        raise NotImplementedError

    @abstractmethod
    def read_until(self, marker: bytes, timeout: float) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def reset_input_buffer(self) -> None:
        raise NotImplementedError

    def read_exact(self, count: int, timeout: float) -> bytes:
        """Lê exatamente count bytes; usado em respostas binárias como sd_read."""
        raise TransportError(
            "Leitura binária não suportada por este transporte."
        )


class Device(ABC):
    @abstractmethod
    def connect(self) -> DeviceInfo:
        raise NotImplementedError

    @abstractmethod
    def disconnect(self) -> None:
        raise NotImplementedError

    @property
    @abstractmethod
    def capabilities(self) -> DeviceCapabilities:
        raise NotImplementedError

    @property
    @abstractmethod
    def info(self) -> DeviceInfo:
        raise NotImplementedError

    @abstractmethod
    def scan(
        self,
        config: SweepConfig,
        progress: ProgressCallback | None = None,
        cancel: object | None = None,
    ) -> list[SweepPoint]:
        raise NotImplementedError
