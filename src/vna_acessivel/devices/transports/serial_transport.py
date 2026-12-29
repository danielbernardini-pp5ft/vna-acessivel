from __future__ import annotations

import time

from ..base import Transport, TransportError, TransportTimeout


class SerialTransport(Transport):
    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        timeout: float = 1.0,
        write_timeout: float = 2.0,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.write_timeout = write_timeout
        self._serial = None
        self._read_buffer = bytearray()
        self.fallback_model: str | None = None

    @property
    def is_open(self) -> bool:
        return bool(self._serial is not None and self._serial.is_open)

    def open(self) -> None:
        try:
            import serial
        except ImportError as exc:
            raise TransportError(
                "A biblioteca pyserial não está instalada."
            ) from exc
        try:
            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=0.05,
                write_timeout=self.write_timeout,
            )
        except Exception as exc:
            raise TransportError(
                f"Não foi possível abrir a porta {self.port}: {exc}"
            ) from exc
        self._detect_fallback_model()
        try:
            self._serial.reset_input_buffer()
            self._serial.reset_output_buffer()
        except Exception:
            pass

    def _detect_fallback_model(self) -> None:
        """Lê a descrição USB da porta (ex.: NanoVNA-F Virtual COMPort)."""
        self.fallback_model = None
        try:
            from serial.tools import list_ports

            for info in list_ports.comports():
                if str(info.device).upper() != str(self.port).upper():
                    continue
                candidates = [
                    getattr(info, "product", None),
                    getattr(info, "description", None),
                ]
                for candidate in candidates:
                    text = str(candidate or "").strip()
                    if "nanovna" in text.lower():
                        self.fallback_model = text
                        return
                for candidate in reversed(candidates):
                    text = str(candidate or "").strip()
                    if text:
                        self.fallback_model = text
                        return
        except Exception:
            self.fallback_model = None

    def close(self) -> None:
        self._read_buffer = bytearray()
        if self._serial is not None:
            try:
                self._serial.close()
            finally:
                self._serial = None

    def write(self, data: bytes) -> None:
        if self._serial is None:
            raise TransportError("A porta serial não está aberta.")
        try:
            self._serial.write(data)
            self._serial.flush()
        except Exception as exc:
            raise TransportError(f"Falha ao escrever na porta serial: {exc}") from exc

    def read_until(self, marker: bytes, timeout: float) -> bytes:
        if self._serial is None:
            raise TransportError("A porta serial não está aberta.")
        deadline = time.monotonic() + timeout
        buffer = self._read_buffer
        while True:
            index = buffer.find(marker)
            if index >= 0:
                end = index + len(marker)
                result = bytes(buffer[:end])
                self._read_buffer = bytearray(buffer[end:])
                return result
            if time.monotonic() >= deadline:
                break
            try:
                waiting = self._serial.in_waiting
                chunk = self._serial.read(waiting if waiting > 0 else 1)
            except Exception as exc:
                raise TransportError(
                    f"Falha ao ler da porta serial: {exc}"
                ) from exc
            if chunk:
                buffer.extend(chunk)
            else:
                time.sleep(0.01)
        raise TransportTimeout(
            "Tempo esgotado aguardando resposta do equipamento."
        )

    def read_exact(self, count: int, timeout: float) -> bytes:
        if self._serial is None:
            raise TransportError("A porta serial não está aberta.")
        if count <= 0:
            return b""
        deadline = time.monotonic() + timeout
        buffer = self._read_buffer
        while len(buffer) < count:
            if time.monotonic() >= deadline:
                raise TransportTimeout(
                    "Tempo esgotado aguardando resposta binária do equipamento."
                )
            remaining = count - len(buffer)
            try:
                waiting = self._serial.in_waiting
                wanted = min(remaining, waiting) if waiting > 0 else 1
                chunk = self._serial.read(wanted)
            except Exception as exc:
                raise TransportError(
                    f"Falha ao ler da porta serial: {exc}"
                ) from exc
            if chunk:
                buffer.extend(chunk)
            else:
                time.sleep(0.01)
        data = bytes(buffer[:count])
        self._read_buffer = bytearray(buffer[count:])
        return data

    def reset_input_buffer(self) -> None:
        self._read_buffer = bytearray()
        if self._serial is not None:
            try:
                self._serial.reset_input_buffer()
            except Exception:
                pass
