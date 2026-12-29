from __future__ import annotations

import math
from ...domain.models import DeviceCapabilities
from ..base import Transport, TransportError, TransportTimeout


def synthetic_s11(frequency_hz: int) -> complex:
    if frequency_hz <= 0:
        return 0j
    f0 = 100.05e6
    inductance = 253e-9
    capacitance = 10e-12
    resistance = 50.0
    omega = 2.0 * math.pi * frequency_hz
    reactance = omega * inductance - 1.0 / (omega * capacitance)
    impedance = complex(resistance, reactance)
    return (impedance - 50.0) / (impedance + 50.0)


def synthetic_s21(frequency_hz: int) -> complex:
    """Transmissão simulada de um cabo curto: ~0,98 de magnitude com atraso."""
    if frequency_hz <= 0:
        return 0j
    magnitude = 0.98
    phase = -2.0 * math.pi * frequency_hz * 2e-9
    return complex(magnitude * math.cos(phase), magnitude * math.sin(phase))


class FakeTransport(Transport):
    min_points = 11
    max_points = 201

    SIM_SD_CAL = "cal_fm.cal"
    SIM_SD_S2P = "medicao_fm.s2p"

    @staticmethod
    def default_sd_files() -> dict[str, bytes]:
        return {
            "cal_fm.cal": bytes(
                [
                    0x52, 0x4E, 0x4F, 0x43,
                    0x0D, 0x0A, 0x63, 0x68, 0x3E,
                    0x01, 0x02, 0x03, 0x04,
                ]
            ),
            "medicao_fm.s2p": (
                "!File created by NanoVNA\r\n# Hz S RI R 50\r\n"
                "100000000 0.1 0.0 0.9 0.0 0 0 0 0\r\n"
            ).encode("ascii"),
        }

    def __init__(
        self,
        fail_commands: tuple[str, ...] = (),
        error_commands: dict[str, str] | None = None,
        model: str = "NanoVNA-H4 (simulado)",
        firmware: str = "1.2.44-sim",
        sd_card_present: bool = True,
        sd_files: dict[str, bytes] | None = None,
    ) -> None:
        self._open = False
        self._pending = b""
        self._timeout_next = False
        self._sweep = (50_000, 1_500_000_000, 101)
        self._last_frequencies: list[int] = []
        self.calls: list[str] = []
        self.fail_commands = fail_commands
        self.error_commands = error_commands or {}
        self.model = model
        self.firmware = firmware
        self.sd_card_present = sd_card_present
        self._sd_files: dict[str, bytes] = dict(
            self.default_sd_files() if sd_files is None else sd_files
        )
        self._cal_flags: set[str] = {"load", "es", "er", "et", "apply"}
        self._cal_done = True
        self._cal_on = True
        self._cal_slot: int | None = None
        self.capabilities_hint = DeviceCapabilities(
            min_frequency_hz=50_000,
            max_frequency_hz=1_500_000_000,
            min_points=self.min_points,
            max_points=self.max_points,
            supports_scan=True,
            supports_s21=True,
            supports_cal_status=True,
            supports_sd_card=True,
            validated=False,
            notes=(
                "Transporte simulado para testes; não é validação de hardware real.",
                "Limites do simulador: 50 kHz a 1,5 GHz e 11 a 201 pontos.",
            ),
        )

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True
        self._pending = b"ch>"

    def close(self) -> None:
        self._open = False

    def reset_input_buffer(self) -> None:
        self._pending = b""

    def simulate_disconnect(self) -> None:
        self._open = False

    def write(self, data: bytes) -> None:
        if not self._open:
            raise TransportError("Equipamento desconectado.")
        command = data.decode("ascii", errors="replace").strip()
        if not command:
            self._pending = b"ch>"
            return
        self.calls.append(command)
        if any(command.startswith(prefix) for prefix in self.fail_commands):
            self._pending = b""
            self._timeout_next = True
            return
        for prefix, message in self.error_commands.items():
            if command.startswith(prefix):
                self._pending = f"{message}\r\nch>".encode("ascii")
                return
        if command.startswith("sd_read "):
            self._pending = self._sd_read_response(command)
            return
        self._pending = (self._respond(command) + "\r\nch>").encode("ascii")

    def read_until(self, marker: bytes, timeout: float) -> bytes:
        if not self._open:
            raise TransportError("Equipamento desconectado.")
        if self._timeout_next:
            self._timeout_next = False
            raise TransportTimeout("Tempo esgotado aguardando resposta simulada.")
        if not self._pending:
            raise TransportTimeout("Tempo esgotado aguardando resposta simulada.")
        index = self._pending.find(marker) if marker else -1
        if index < 0:
            data = self._pending
            self._pending = b""
            return data
        end = index + len(marker)
        data = self._pending[:end]
        self._pending = self._pending[end:]
        return data

    def read_exact(self, count: int, timeout: float) -> bytes:
        if not self._open:
            raise TransportError("Equipamento desconectado.")
        if self._timeout_next:
            self._timeout_next = False
            raise TransportTimeout("Tempo esgotado aguardando resposta simulada.")
        if count <= 0:
            return b""
        if len(self._pending) < count:
            raise TransportTimeout("Tempo esgotado aguardando resposta simulada.")
        data = self._pending[:count]
        self._pending = self._pending[count:]
        return data

    def _sd_read_response(self, command: str) -> bytes:
        name = command.removeprefix("sd_read ").strip()
        if not self.sd_card_present:
            error: str | None = "err: no card"
        elif name not in self._sd_files:
            error = "err: no file"
        else:
            error = None
        if error is not None:
            return (command + "\r\n" + error + "\r\nch> ").encode("ascii")
        data = self._sd_files[name]
        size = len(data)
        return (
            (command + "\r\n").encode("ascii")
            + bytes(
                [
                    size & 0xFF,
                    (size >> 8) & 0xFF,
                    (size >> 16) & 0xFF,
                    (size >> 24) & 0xFF,
                ]
            )
            + data
            + b"ch> "
        )

    def _respond(self, command: str) -> str:
        if command == "info":
            return (
                f"Model:        {self.model}\r\n"
                "Frequency:    50k ~ 1.5GHz\r\n"
                "Build time:   09 Dec 2026 - 12:00:00"
            )
        if command == "version":
            return self.firmware
        if command == "help":
            return (
                "help:                lists all the registered commands\r\n"
                "scan:                usage: scan {start(Hz)} {stop(Hz)} [points] [outmask]\r\n"
                "sweep:               usage: sweep [start(Hz)] [stop(Hz)] [points]\r\n"
                "data:                usage: data [array]\r\n"
                "frequencies:         usage: frequencies\r\n"
                "cal:                 usage: cal [load|open|short|thru|done|reset|on|off]\r\n"
                "save:                usage: save {id}\r\n"
                "recall:              usage: recall {id}\r\n"
                "pause:               usage: pause\r\n"
                "resume:              usage: resume\r\n"
                "SN:                  usage: Show serial number\r\n"
                "vbat:                usage: Show battery voltage\r\n"
                "sd_list:             usage: sd_list {pattern}\r\n"
                "sd_read:             usage: sd_read {filename}\r\n"
                "sd_delete:           usage: sd_delete {filename}\r\n"
                "version:             usage: Show NanoVNA version\r\n"
                "info:                usage: NanoVNA info"
            )
        if command == "SN":
            return "SIM0001"
        if command == "sweep":
            start, stop, points = self._sweep
            return f"{start} {stop} {points}"
        if command.startswith("sweep "):
            parts = command.split()
            if len(parts) == 4:
                self._sweep = (int(parts[1]), int(parts[2]), int(parts[3]))
            return ""
        if command == "frequencies":
            frequencies = self._frequencies(
                self._sweep[0], self._sweep[1], self._sweep[2]
            )
            self._last_frequencies = frequencies
            return "\r\n".join(str(f) for f in frequencies)
        if command == "data 0":
            frequencies = self._last_frequencies or self._frequencies(*self._sweep)
            return "\r\n".join(
                f"{synthetic_s11(f).real:.6f} {synthetic_s11(f).imag:.6f}"
                for f in frequencies
            )
        if command == "data 1":
            frequencies = self._last_frequencies or self._frequencies(*self._sweep)
            return "\r\n".join(
                f"{synthetic_s21(f).real:.6f} {synthetic_s21(f).imag:.6f}"
                for f in frequencies
            )
        if command.startswith("scan "):
            return self._scan(command)
        if command in ("pause", "resume"):
            return ""
        if command == "vbat":
            return "4123mV"
        if command == "sd_list" or command.startswith("sd_list "):
            if not self.sd_card_present:
                return "err: no card"
            return "\r\n".join(
                f"{name} {len(data)}" for name, data in self._sd_files.items()
            )
        if command.startswith("sd_delete "):
            name = command.removeprefix("sd_delete ").strip()
            if not self.sd_card_present:
                return "err: no card"
            if name in self._sd_files:
                del self._sd_files[name]
                return f"delete: {name} OK"
            return f"delete: {name} err"
        if command == "cal":
            return self._cal_status_text()
        if command.startswith("cal "):
            parts = command.split()
            sub = parts[1] if len(parts) > 1 else ""
            if sub == "reset":
                self._cal_flags.clear()
                self._cal_done = False
                self._cal_on = False
                self._cal_slot = None
                return "Calibration reset."
            if sub == "open":
                self._cal_flags.add("open")
                self._cal_flags.difference_update({"es", "er", "apply"})
                self._cal_done = False
                return "Open standard collected."
            if sub == "short":
                self._cal_flags.add("short")
                self._cal_flags.difference_update({"es", "er", "apply"})
                self._cal_done = False
                return "Short standard collected."
            if sub == "load":
                self._cal_flags.add("load")
                self._cal_flags.discard("apply")
                self._cal_done = False
                return "Load standard collected."
            if sub == "thru":
                self._cal_flags.add("thru")
                self._cal_flags.difference_update({"et", "apply"})
                self._cal_done = False
                return "Thru standard collected."
            if sub == "isoln":
                self._cal_flags.add("isoln")
                self._cal_flags.discard("apply")
                self._cal_done = False
                return "Isolation standard collected."
            if sub == "done":
                self._cal_done = True
                self._cal_on = True
                if "open" in self._cal_flags and "short" in self._cal_flags:
                    self._cal_flags.update({"es", "er"})
                    self._cal_flags.difference_update({"open", "short"})
                if "thru" in self._cal_flags:
                    self._cal_flags.add("et")
                    self._cal_flags.discard("thru")
                self._cal_flags.add("apply")
                return f"C{self._cal_slot or 0} {self._cal_status_text()} cal'ed"
            if sub == "on":
                self._cal_on = True
                if self._cal_done:
                    self._cal_flags.add("apply")
                return "Calibration correction enabled."
            if sub == "off":
                self._cal_on = False
                self._cal_flags.discard("apply")
                return "Calibration correction disabled."
            return "Command not recognised."
        if command.startswith("save "):
            parts = command.split()
            if len(parts) == 2:
                try:
                    slot = int(parts[1])
                except ValueError:
                    return "Command not recognised."
                if not 0 <= slot <= 4:
                    return "Save slot must be 0-4."
                self._cal_slot = slot
                return f"Calibration saved to slot {slot}."
            return "Command not recognised."
        if command.startswith("recall "):
            parts = command.split()
            if len(parts) == 2:
                try:
                    slot = int(parts[1])
                except ValueError:
                    return "Command not recognised."
                if not 0 <= slot <= 4:
                    return "Recall slot must be 0-4."
                self._cal_slot = slot
                self._cal_done = True
                self._cal_on = True
                self._cal_flags = {"load", "es", "er", "et", "apply"}
                return f"Calibration recalled from slot {slot}."
            return "Command not recognised."
        if command == "edelay":
            return "0.000000"
        if command.startswith("capture"):
            return "capture"
        return "Command not recognised."

    def _cal_status_text(self) -> str:
        labels = (
            ("load", "load"),
            ("open", "open"),
            ("short", "short"),
            ("thru", "thru"),
            ("isoln", "isoln"),
            ("es", "Es"),
            ("er", "Er"),
            ("et", "Et"),
            ("apply", "cal'ed"),
        )
        return " ".join(label for flag, label in labels if flag in self._cal_flags)

    def _scan(self, command: str) -> str:
        parts = command.split()
        if len(parts) < 4:
            return "usage: scan {start(Hz)} {stop(Hz)} [points] [outmask]"
        start = int(parts[1])
        stop = int(parts[2])
        points = int(parts[3])
        mask = int(parts[4], 0) if len(parts) > 4 else 7
        if points < self.min_points or points > self.max_points:
            return f"sweep points exceeds range {self.min_points} -{self.max_points}"
        frequencies = self._frequencies(start, stop, points)
        self._last_frequencies = frequencies
        self._sweep = (start, stop, points)
        lines = []
        for frequency in frequencies:
            values: list[str] = []
            if mask & 1:
                values.append(str(frequency))
            if mask & 2:
                gamma = synthetic_s11(frequency)
                values.append(f"{gamma.real:.6f}")
                values.append(f"{gamma.imag:.6f}")
            if mask & 4:
                s21 = synthetic_s21(frequency)
                values.append(f"{s21.real:.6f}")
                values.append(f"{s21.imag:.6f}")
            lines.append(" ".join(values))
        return "\r\n".join(lines)

    @staticmethod
    def _frequencies(start: int, stop: int, points: int) -> list[int]:
        if points <= 1:
            return [start]
        step = (stop - start) / (points - 1)
        return [int(round(start + step * index)) for index in range(points)]

