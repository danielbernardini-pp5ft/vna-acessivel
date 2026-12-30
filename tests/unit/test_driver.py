import threading
import time

import pytest

from vna_acessivel.devices.base import DeviceError, OperationCancelled, TransportError
from vna_acessivel.devices.nanovna_h4 import NanoVNAH4
from vna_acessivel.devices.transports import (
    FakeTransport,
    synthetic_s11,
    synthetic_s21,
)
from vna_acessivel.domain.models import SweepConfig


def connected_driver(**kwargs):
    transport = FakeTransport(**kwargs)
    driver = NanoVNAH4(transport)
    info = driver.connect()
    return transport, driver, info


def test_connect_identifies_simulated_device():
    transport, driver, info = connected_driver()
    assert "NanoVNA-H4" in info.model
    assert info.firmware == "1.2.44-sim"
    assert info.serial == "SIM0001"
    assert info.identified
    capabilities = driver.capabilities
    assert capabilities.min_frequency_hz == 50_000
    assert capabilities.max_frequency_hz == 1_500_000_000
    assert capabilities.max_points == 201
    assert capabilities.supports_scan
    assert capabilities.supports_cal_status
    assert not capabilities.validated


def test_scan_returns_points_and_resonance():
    transport, driver, _ = connected_driver()
    points = driver.scan(SweepConfig(76_000_000, 108_000_000, 101))
    assert len(points) == 101
    assert points[0].frequency_hz == 76_000_000
    assert points[-1].frequency_hz == 108_000_000
    for point in points:
        expected = synthetic_s11(point.frequency_hz)
        assert point.s11.real == pytest.approx(expected.real, abs=1e-5)
        assert point.s11.imag == pytest.approx(expected.imag, abs=1e-5)
    best = min(points, key=lambda point: abs(point.s11))
    assert abs(best.frequency_hz - 100_000_000) < 2_000_000
    assert any(call.startswith("scan ") for call in transport.calls)


def test_scan_falls_back_to_sweep_and_data():
    transport, driver, _ = connected_driver(
        error_commands={"scan": "Command not recognised."}
    )
    points = driver.scan(SweepConfig(90_000_000, 110_000_000, 21))
    assert len(points) == 21
    calls = transport.calls
    assert any(call.startswith("sweep 90000000 110000000 21") for call in calls)
    assert "frequencies" in calls
    assert "data 0" in calls
    assert "data 1" in calls
    assert all(point.s21 is not None for point in points)


NANO_VNA_F_HELP = (
    "There are all commands\r\n"
    "data: usage: data [array]\r\n"
    "sweep: usage: sweep {start(Hz)} [stop] [points]\r\n"
    "pause: usage: pause\r\n"
    "resume: usage: resume\r\n"
    "cal: usage: cal [load|open|short|thru|isoln|done|reset|on|off|in]\r\n"
    "save: usage: save {id}\r\n"
    "recall: usage: recall {id}\r\n"
)


class NanoVnaFOriginalTransport(FakeTransport):
    """Console do NanoVNA-F original conforme o firmware flyoob.

    info/version/SN respondem "Command not recognised.", help lista os comandos
    (sem scan), sweep imprime usage ao aplicar a faixa e os dados só ficam novos
    depois que a varredura em segundo plano termina.
    """

    def __init__(self, fallback_model: str = "NanoVNA-F Virtual COMPort"):
        super().__init__(model="NanoVNA-F")
        self.capabilities_hint = None
        self.fallback_model = fallback_model
        self._sweep = (50_000, 1_000_000_000, 101)
        self._measured = (50_000, 1_000_000_000)
        self._pending_range = self._measured
        self._sweep_started = 0.0
        self._cal_flags: set[str] = set()
        self.last_cal_fresh: bool | None = None

    def write(self, data: bytes) -> None:
        if not self._open:
            raise TransportError("Equipamento desconectado.")
        command = data.decode("ascii", errors="replace").strip()
        if not command:
            self._pending = b"ch>"
            return
        self.calls.append(command)
        response = self._respond(command)
        # O NanoVNA-F original ecoa o comando antes da resposta.
        self._pending = (command + "\r\n" + response + "\r\nch>").encode("ascii")

    def _fresh_range(self) -> tuple[int, int]:
        if time.monotonic() - self._sweep_started >= 0.005:
            self._measured = self._pending_range
        return self._measured

    def _respond(self, command: str) -> str:
        if command in ("info", "version", "SN"):
            return "Command not recognised."
        if command == "help":
            return NANO_VNA_F_HELP
        if command == "sweep":
            start, stop, _ = self._sweep
            return f"{start} {stop} 101"
        if command.startswith("sweep "):
            parts = command.split()
            if len(parts) >= 3:
                self._sweep = (int(parts[1]), int(parts[2]), 101)
                self._pending_range = (self._sweep[0], self._sweep[1])
                self._sweep_started = time.monotonic()
            return "usage: sweep {start(Hz)} [stop(Hz)]"
        if command == "pause":
            return ""
        if command == "resume":
            self._pending_range = (self._sweep[0], self._sweep[1])
            self._sweep_started = time.monotonic()
            return ""
        if command == "frequencies":
            frequencies = self._frequencies(self._sweep[0], self._sweep[1], 101)
            return "\r\n".join(str(f) for f in frequencies)
        if command in ("data 0", "data 1"):
            start, stop = self._fresh_range()
            frequencies = self._frequencies(start, stop, 101)
            if command == "data 0":
                return "\r\n".join(
                    f"{synthetic_s11(f).real:.6f} {synthetic_s11(f).imag:.6f}"
                    for f in frequencies
                )
            return "\r\n".join(
                f"{synthetic_s21(f).real:.6f} {synthetic_s21(f).imag:.6f}"
                for f in frequencies
            )
        if command == "cal":
            order = (
                ("load", "load"),
                ("open", "open"),
                ("short", "short"),
                ("thru", "thru"),
                ("isoln", "isoln"),
                ("es", "Es"),
                ("er", "Er"),
                ("et", "Et"),
                ("caled", "cal'ed"),
            )
            return " ".join(label for key, label in order if key in self._cal_flags)
        if command.startswith("cal "):
            sub = command.split()[1]
            if sub in ("open", "short", "load", "thru", "isoln"):
                self._fresh_range()
                self.last_cal_fresh = (
                    time.monotonic() - self._sweep_started >= 0.005
                )
                self._cal_flags.add(sub)
            elif sub == "done":
                if "open" in self._cal_flags and "short" in self._cal_flags:
                    self._cal_flags.discard("open")
                    self._cal_flags.discard("short")
                    self._cal_flags.update(("es", "er"))
                if "thru" in self._cal_flags:
                    self._cal_flags.discard("thru")
                    self._cal_flags.add("et")
                self._cal_flags.add("caled")
            elif sub == "reset":
                self._cal_flags.clear()
            elif sub == "on":
                self._cal_flags.add("caled")
            elif sub == "off":
                self._cal_flags.discard("caled")
            return ""
        if command.startswith("save ") or command.startswith("recall "):
            return ""
        return "Command not recognised."


def test_connect_and_scan_original_nanovna_f():
    transport = NanoVnaFOriginalTransport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    info = driver.connect()
    assert info.model == "NanoVNA-F"
    assert info.firmware == "original (sem comando version)"
    assert info.serial == ""
    assert info.info_text == ""
    assert "pause" in info.help_text
    assert "sweep" in info.help_text
    assert info.identified
    caps = driver.capabilities
    assert not caps.supports_scan
    assert not caps.supports_sweep_points
    assert caps.supports_s21
    assert caps.supports_cal_status
    assert not caps.supports_sd_card
    assert caps.min_points == 101
    assert caps.max_points == 101
    assert any("101 pontos fixos" in note for note in caps.notes)

    points = driver.scan(SweepConfig(87_500_000, 108_000_000, 101))
    assert len(points) == 101
    assert points[0].frequency_hz == 87_500_000
    assert points[-1].frequency_hz == 108_000_000
    expected = synthetic_s11(87_500_000)
    assert points[0].s11.real == pytest.approx(expected.real, abs=1e-5)
    assert points[0].s11.imag == pytest.approx(expected.imag, abs=1e-5)
    assert all(point.s21 is not None for point in points)
    assert "sweep 87500000 108000000" in transport.calls
    assert "sweep 87500000 108000000 101" not in transport.calls
    assert "pause" in transport.calls
    assert "resume" in transport.calls
    assert "frequencies" in transport.calls
    assert "data 0" in transport.calls
    assert "data 1" in transport.calls
    last_pause = len(transport.calls) - 1 - transport.calls[::-1].index("pause")
    assert transport.calls.index("data 0") > last_pause
    assert transport.calls.index("data 1") > last_pause

    applied = driver.apply_sweep_config(SweepConfig(3_000_000, 30_000_000, 101))
    assert applied == ""
    assert "sweep 3000000 30000000" in transport.calls
    assert "sweep 3000000 30000000 101" not in transport.calls
    with pytest.raises(DeviceError, match="101"):
        driver.scan(SweepConfig(87_500_000, 108_000_000, 201))
    with pytest.raises(DeviceError, match="fixa"):
        driver.scan(SweepConfig(87_500_000, 108_000_000, 201))


def test_original_nanovna_f_is_detected_by_protocol_with_generic_usb_name():
    transport = NanoVnaFOriginalTransport("USB Serial Device (COM5)")
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    info = driver.connect()
    assert info.model == "NanoVNA-F"
    assert info.firmware == "original (sem comando version)"
    assert not driver.capabilities.supports_sweep_points
    assert driver.capabilities.min_points == 101
    assert driver.capabilities.max_points == 101


def test_calibration_sequence_on_original_nanovna_f_reads_fresh_sweep():
    transport = NanoVnaFOriginalTransport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    driver.apply_sweep_config(SweepConfig(87_500_000, 108_000_000, 101))
    driver.cal_reset()
    assert driver.read_cal_status() == ""
    driver.cal_open()
    assert transport.last_cal_fresh is True
    assert driver.read_cal_status() == "open"
    driver.cal_short()
    assert driver.read_cal_status() == "open short"
    driver.cal_load()
    assert driver.read_cal_status() == "load open short"
    driver.cal_done()
    assert driver.read_cal_status() == "load Es Er cal'ed"
    driver.cal_off()
    assert driver.read_cal_status() == "load Es Er"
    driver.cal_on()
    assert driver.read_cal_status() == "load Es Er cal'ed"
    driver.save_calibration(4)
    driver.load_calibration(4)
    assert "save 4" in transport.calls
    assert "recall 4" in transport.calls
    points = driver.scan(SweepConfig(87_500_000, 108_000_000, 101))
    assert len(points) == 101
    assert all(point.s21 is not None for point in points)


def test_original_nanovna_f_full_two_port_calibration_flags():
    transport = NanoVnaFOriginalTransport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    driver.apply_sweep_config(SweepConfig(87_500_000, 108_000_000, 101))
    driver.cal_reset()
    driver.cal_open()
    driver.cal_short()
    driver.cal_load()
    driver.cal_thru()
    driver.cal_isolation()
    assert driver.read_cal_status() == "load open short thru isoln"
    driver.cal_done()
    assert driver.read_cal_status() == "load isoln Es Er Et cal'ed"


NANO_VNA_F_V102_INFO = "NanoVNA Shell"
NANO_VNA_F_V102_VERSION = (
    ':      NanoVNA-F 4.3" HW2.3 HW3.1 Version:    Firmware 1.0.2 by BH5HNU '
    "Build time: May 22 2021 - 18:14:12 CST Project:    https://github.com/flyoob/NanoVNA-F"
)
NANO_VNA_F_V102_HELP = (
    "Commands: scan scan_bin data frequencies freq sweep power offset bandwidth "
    "saveconfig clearconfig test touchcal touchtest pause resume cal save recall "
    "trace marker edelay capture vbat reset vbat_offset transform threshold help info version"
)


class NanoVnaFV102Transport(FakeTransport):
    """NanoVNA-F com firmware 1.0.2 by BH5HNU (relatório real da issue #4)."""

    def __init__(self, fallback_model: str = "USB Serial Device (COM5)"):
        super().__init__(model="NanoVNA-F")
        self.capabilities_hint = None
        self.fallback_model = fallback_model
        self._sweep = (143000, 149000, 301)
        self._cal_flags: set[str] = set()
        self.paused = False
        self._last_frequencies: list[int] = []

    def write(self, data: bytes) -> None:
        if not self._open:
            raise TransportError("Equipamento desconectado.")
        command = data.decode("ascii", errors="replace").strip()
        if not command:
            self._pending = b"ch> "
            return
        self.calls.append(command)
        response = self._respond(command)
        self._pending = (response + "\r\nch> ").encode("ascii")

    def _respond(self, command: str) -> str:
        if command == "info":
            return NANO_VNA_F_V102_INFO
        if command == "version":
            return NANO_VNA_F_V102_VERSION
        if command == "help":
            return NANO_VNA_F_V102_HELP
        if command == "SN":
            return "SN?"
        if command == "sweep":
            return "%d %d %d" % self._sweep
        if command.startswith("sweep "):
            parts = command.split()
            if len(parts) >= 4:
                self._sweep = (int(parts[1]), int(parts[2]), int(parts[3]))
            elif len(parts) >= 3:
                self._sweep = (int(parts[1]), int(parts[2]), self._sweep[2])
            return ""
        if command.startswith("scan "):
            parts = command.split()
            start = int(parts[1])
            stop = int(parts[2])
            points = int(parts[3]) if len(parts) >= 4 else 101
            if points <= 1:
                frequencies = [start]
            else:
                step = (stop - start) / (points - 1)
                frequencies = [int(round(start + step * i)) for i in range(points)]
            return "\r\n".join(
                f"{f} {synthetic_s11(f).real:.6f} {synthetic_s11(f).imag:.6f} "
                f"{synthetic_s21(f).real:.6f} {synthetic_s21(f).imag:.6f}"
                for f in frequencies
            )
        if command == "frequencies":
            start, stop, points = self._sweep
            step = (stop - start) / (points - 1)
            self._last_frequencies = [
                int(round(start + step * i)) for i in range(points)
            ]
            return "\r\n".join(str(f) for f in self._last_frequencies)
        if command in ("data 0", "data 1"):
            start, stop, points = self._sweep
            frequencies = self._last_frequencies or [
                int(round(start + (stop - start) * i / (points - 1)))
                for i in range(points)
            ]
            if command == "data 0":
                return "\r\n".join(
                    f"{synthetic_s11(f).real:.6f} {synthetic_s11(f).imag:.6f}"
                    for f in frequencies
                )
            return "\r\n".join(
                f"{synthetic_s21(f).real:.6f} {synthetic_s21(f).imag:.6f}"
                for f in frequencies
            )
        if command == "pause":
            self.paused = True
            return ""
        if command == "resume":
            self.paused = False
            return ""
        if command == "cal":
            order = (
                ("load", "load"),
                ("open", "open"),
                ("short", "short"),
                ("thru", "thru"),
                ("isoln", "isoln"),
                ("es", "Es"),
                ("er", "Er"),
                ("et", "Et"),
                ("caled", "cal'ed"),
            )
            return " ".join(label for key, label in order if key in self._cal_flags)
        if command.startswith("cal "):
            sub = command.split()[1]
            if sub in ("open", "short", "load", "thru", "isoln"):
                self._cal_flags.add(sub)
            elif sub == "done":
                if "open" in self._cal_flags and "short" in self._cal_flags:
                    self._cal_flags.discard("open")
                    self._cal_flags.discard("short")
                    self._cal_flags.update(("es", "er"))
                if "thru" in self._cal_flags:
                    self._cal_flags.discard("thru")
                    self._cal_flags.add("et")
                self._cal_flags.add("caled")
            elif sub == "reset":
                self._cal_flags.clear()
            elif sub == "on":
                self._cal_flags.add("caled")
            elif sub == "off":
                self._cal_flags.discard("caled")
            return ""
        if command == "vbat":
            return "4192 mV"
        return "Command not recognised."


def test_connect_nanovna_f_firmware_102_from_real_report():
    transport = NanoVnaFV102Transport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    info = driver.connect()
    assert info.model == "NanoVNA-F"
    assert info.firmware == "1.0.2"
    assert info.identified
    caps = driver.capabilities
    assert caps.supports_scan
    assert caps.supports_sweep_points
    assert caps.supports_cal_status
    assert caps.max_points == 101
    assert caps.min_points == 2
    assert driver.read_cal_status() == ""


def test_calibration_on_nanovna_f_firmware_102_pauses_sweep():
    transport = NanoVnaFV102Transport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    driver.apply_sweep_config(SweepConfig(136_000_000, 174_000_000, 101))
    driver.cal_reset()
    assert driver.read_cal_status() == ""
    transport.calls.clear()
    driver.cal_open()
    assert transport.calls[-1] == "cal open"
    assert "pause" in transport.calls
    assert transport.calls[-2] == "pause"
    assert driver.read_cal_status() == "open"
    assert transport.calls[-1] == "resume"
    assert not transport.paused
    driver.cal_short()
    assert driver.read_cal_status() == "open short"
    driver.cal_load()
    assert driver.read_cal_status() == "load open short"
    driver.cal_done()
    status = driver.read_cal_status()
    assert "cal'ed" in status
    assert not transport.paused
    assert "pause" in transport.calls
    assert "resume" in transport.calls


class NanoVnaFV102BusySweepTransport(NanoVnaFV102Transport):
    """Simula a issue #5: scan/sweep expiram com a varredura contínua ativa."""

    def write(self, data: bytes) -> None:
        command = data.decode("ascii", errors="replace").strip()
        if not self.paused and command.startswith(("scan ", "sweep ")):
            self.calls.append(command)
            self._pending = b""
            return
        super().write(data)


def test_verify_scan_on_nanovna_f_102_pauses_continuous_sweep():
    transport = NanoVnaFV102BusySweepTransport()
    transport._sweep = (136_000_000, 174_000_000, 101)
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    config = SweepConfig(136_000_000, 174_000_000, 101)
    driver.cal_reset()
    driver.cal_open()
    driver.cal_short()
    driver.cal_load()
    driver.cal_done()
    driver.cal_on()
    assert "cal'ed" in driver.read_cal_status()
    transport.calls.clear()
    points = driver.scan(config)
    assert len(points) == 101
    assert transport.calls[0] == "pause"
    assert transport.calls[-1] == "resume"
    assert not transport.paused
    assert any(call.startswith("scan ") for call in transport.calls)


def test_verify_fallback_on_nanovna_f_102_uses_fresh_points_sweep():
    class ScanFailsTransport(NanoVnaFV102BusySweepTransport):
        def _respond(self, command: str) -> str:
            if command.startswith("scan "):
                return "usage: scan"
            return super()._respond(command)

    transport = ScanFailsTransport()
    transport._sweep = (136_000_000, 174_000_000, 101)
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    config = SweepConfig(136_000_000, 174_000_000, 101)
    driver.read_cal_status()
    points = driver.scan(config)
    assert len(points) == 101
    assert any(
        call.startswith("sweep 136000001 174000000 101")
        for call in transport.calls
    )
    assert any(
        call.startswith("sweep 136000000 174000000 101")
        for call in transport.calls
    )
    assert transport.calls[-1] == "resume"


def test_scan_timeout_message_has_no_double_punctuation():
    class FailScanSweepTransport(NanoVnaFV102Transport):
        def write(self, data: bytes) -> None:
            command = data.decode("ascii", errors="replace").strip()
            if command.startswith(("scan ", "sweep ")):
                self.calls.append(command)
                self._pending = b""
                return
            super().write(data)

    transport = FailScanSweepTransport()
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    driver.connect()
    config = SweepConfig(136_000_000, 174_000_000, 101)
    driver.read_cal_status()
    with pytest.raises(DeviceError) as excinfo:
        driver.scan(config)
    message = str(excinfo.value)
    assert ".;" not in message
    assert message.endswith(".")


def test_scan_rejects_incomplete_data():
    transport, driver, _ = connected_driver(
        error_commands={"scan": "Command not recognised.", "data 0": "erro"}
    )
    with pytest.raises(DeviceError):
        driver.scan(SweepConfig(76_000_000, 108_000_000, 101))


def test_scan_rejects_points_outside_capabilities():
    _, driver, _ = connected_driver()
    with pytest.raises(DeviceError):
        driver.scan(SweepConfig(76_000_000, 108_000_000, 5))
    with pytest.raises(DeviceError):
        driver.scan(SweepConfig(10_000, 108_000_000, 21))
    with pytest.raises(DeviceError):
        driver.scan(SweepConfig(76_000_000, 2_000_000_000, 21))


def test_scan_can_be_cancelled_before_start():
    _, driver, _ = connected_driver()
    event = threading.Event()
    event.set()
    with pytest.raises(OperationCancelled):
        driver.scan(SweepConfig(76_000_000, 108_000_000, 21), cancel=event)


def test_connect_timeout_raises_device_error():
    transport = FakeTransport(fail_commands=("",))
    driver = NanoVNAH4(transport)
    with pytest.raises(DeviceError, match="protocolo binário"):
        driver.connect()
    assert not transport.is_open


def test_info_timeout_does_not_block_fingerprint_detection():
    transport = NanoVnaFOriginalTransport("USB Serial Device (COM5)")
    transport.fail_commands = ("info",)
    driver = NanoVNAH4(transport, fixed_sweep_wait_s=0.01)
    info = driver.connect()
    assert info.model == "NanoVNA-F"
    assert not driver.capabilities.supports_sweep_points
    assert driver.capabilities.max_points == 101


def test_read_cal_status():
    _, driver, _ = connected_driver()
    assert "cal'ed" in driver.read_cal_status()


def test_driver_parses_frequency_tokens():
    from vna_acessivel.devices.nanovna_h4 import _parse_frequency_token

    assert _parse_frequency_token("50k") == pytest.approx(50_000)
    assert _parse_frequency_token("1.5GHz") == pytest.approx(1_500_000_000)
    assert _parse_frequency_token("1,5 GHz") == pytest.approx(1_500_000_000)
    assert _parse_frequency_token("300000000") == pytest.approx(300_000_000)


def test_driver_parses_info_text_without_simulator_hint():
    info = (
        "Model:        NanoVNA-H4\n"
        "Frequency:    50k ~ 1.5GHz\n"
        "Build time:   09 Dec 2026 - 12:00:00"
    )
    assert NanoVNAH4._parse_model(info) == "NanoVNA-H4"
    assert NanoVNAH4._parse_frequency_range(info) == (50_000, 1_500_000_000)


def test_driver_parses_model_from_board_line():
    info = (
        "Board: NanoVNA-H 4\n"
        "Version: 1.2.44\n"
    )
    assert NanoVNAH4._parse_model(info) == "NanoVNA-H 4"


def test_driver_cleans_usb_fallback_model_names():
    assert (
        NanoVNAH4._clean_model_name("NanoVNA-F Virtual COMPort")
        == "NanoVNA-F"
    )
    assert NanoVNAH4._clean_model_name("NanoVNA-H") == "NanoVNA-H"
    assert NanoVNAH4._clean_model_name("USB Serial") is None
    assert NanoVNAH4._clean_model_name("Virtual COMPort") is None
    assert NanoVNAH4._parse_sweep_triplet("50000 1500000000 101") == (
        50_000,
        1_500_000_000,
        101,
    )
    assert NanoVNAH4._clean_probe_text("Command not recognised.") == ""
    assert NanoVNAH4._clean_probe_text("usage: data [array]") == ""
    assert (
        NanoVNAH4._clean_probe_text("Model: NanoVNA-H4")
        == "Model: NanoVNA-H4"
    )
    assert NanoVNAH4._is_fixed_101_console(
        "", "", "50000 1000000000 101", "desconhecido"
    )
    assert NanoVNAH4._is_fixed_101_console(
        "", NANO_VNA_F_HELP, "50000 1000000000 101", "desconhecido"
    )
    assert not NanoVNAH4._is_fixed_101_console(
        "Model: NanoVNA-F_V2\nFrequency: 50k ~ 3GHz",
        "scan sweep cal data",
        "50000 3000000000 101",
        "NanoVNA-F_V2",
    )


def test_driver_parses_text_console_model_variants():
    assert NanoVNAH4._parse_model("NanoVNA-H 4\nBuild time: 2026") == "NanoVNA-H 4"
    assert (
        NanoVNAH4._parse_model("NanoVNA-F_V2\nFrequency: 50k ~ 3GHz")
        == "NanoVNA-F_V2"
    )
    assert (
        NanoVNAH4._parse_model("Model: NanoVNA-F V3\nFrequency: 50k ~ 6.3GHz")
        == "NanoVNA-F V3"
    )
    assert (
        NanoVNAH4._parse_model("Hardware: NanoVNA V2 Plus4")
        == "NanoVNA V2 Plus4"
    )


def test_driver_parses_frequency_range_from_text_console_models():
    assert NanoVNAH4._parse_frequency_range(
        "Model: NanoVNA-F_V2\nFrequency: 50k ~ 3GHz"
    ) == (50_000, 3_000_000_000)
    assert NanoVNAH4._parse_frequency_range(
        "Frequency: 10k - 1.5GHz"
    ) == (10_000, 1_500_000_000)
    assert NanoVNAH4._parse_frequency_range(
        "NanoVNA-H4 50kHz to 1.5GHz"
    ) == (50_000, 1_500_000_000)


def test_driver_parses_frequency_range_with_hyphen():
    info = "Frequency: 50k-1.5GHz"
    assert NanoVNAH4._parse_frequency_range(info) == (50_000, 1_500_000_000)


def test_driver_parses_frequency_range_with_word_separator():
    info = "Frequency: 50k a 1.5 GHz"
    assert NanoVNAH4._parse_frequency_range(info) == (50_000, 1_500_000_000)


def test_driver_ignores_invalid_serial_number():
    transport, driver, info = connected_driver(
        error_commands={"SN": "Command not recognised."}
    )
    assert info.serial == ""


def test_real_like_capabilities_do_not_invent_max_points():
    class RealLikeTransport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.capabilities_hint = None

    transport = RealLikeTransport()
    driver = NanoVNAH4(transport)
    info = driver.connect()
    capabilities = driver.capabilities
    assert info.model == "NanoVNA-H4 (simulado)"
    assert capabilities.min_frequency_hz == 50_000
    assert capabilities.max_frequency_hz == 1_500_000_000
    assert capabilities.min_points == 2
    assert capabilities.max_points is None
    assert capabilities.supports_scan
    assert not capabilities.validated
    assert any("Compatibilidade" in note for note in capabilities.notes)
    points = driver.scan(SweepConfig(76_000_000, 108_000_000, 21))
    assert len(points) == 21


def test_text_console_model_uses_detected_capabilities_without_sd_or_invented_limits():
    class FTTransport(FakeTransport):
        def __init__(self):
            super().__init__(
                model="NanoVNA-F_V2",
                firmware="0.5.0",
                error_commands={
                    "help": (
                        "help: lists all the registered commands\n"
                        "info: NanoVNA-F V2 info\n"
                        "scan: usage: scan {start(Hz)} {stop(Hz)} [points] [outmask]\n"
                        "sweep: usage: sweep [start(Hz)] [stop(Hz)] [points]\n"
                        "frequencies: usage: frequencies\n"
                        "data: usage: data [array]\n"
                        "cal: usage: cal [load|open|short|thru|done|reset|on|off]\n"
                    )
                },
            )
            self.capabilities_hint = None

    transport = FTTransport()
    driver = NanoVNAH4(transport)
    info = driver.connect()
    capabilities = driver.capabilities
    assert info.model == "NanoVNA-F_V2"
    assert info.firmware == "0.5.0"
    assert capabilities.supports_scan
    assert capabilities.supports_cal_status
    assert not capabilities.supports_sd_card
    assert capabilities.max_points is None
    assert not capabilities.validated
    points = driver.scan(SweepConfig(90_000_000, 110_000_000, 21))
    assert len(points) == 21


def test_firmware_point_limit_error_is_reported_without_inventing_success():
    transport = FakeTransport(
        error_commands={
            "scan": "sweep points exceeds range 11 -201",
            "sweep": "sweep points exceeds range 11 -201",
        }
    )
    transport.capabilities_hint = None
    driver = NanoVNAH4(transport)
    driver.connect()
    with pytest.raises(DeviceError, match="exceed"):
        driver.scan(SweepConfig(76_000_000, 108_000_000, 401))


def test_scan_after_disconnect_raises_understandable_error():
    transport, driver, _ = connected_driver()
    transport.simulate_disconnect()
    with pytest.raises(DeviceError):
        driver.scan(SweepConfig(76_000_000, 108_000_000, 21))
    assert not driver._connected


def test_driver_does_not_invent_model_when_info_is_empty():
    transport, driver, info = connected_driver(error_commands={"info": ""})
    assert info.model == "desconhecido"
    assert info.identified
    assert info.firmware == "1.2.44-sim"


def test_driver_serializes_operations():
    import time

    class SlowScanTransport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.scan_started = threading.Event()

        def write(self, data: bytes) -> None:
            if data.strip().startswith(b"scan "):
                self.scan_started.set()
                time.sleep(0.2)
            super().write(data)

    transport = SlowScanTransport()
    driver = NanoVNAH4(transport)
    driver.connect()
    errors: list[BaseException] = []
    results: list[int] = []

    def run_scan() -> None:
        try:
            results.append(
                len(driver.scan(SweepConfig(76_000_000, 108_000_000, 21)))
            )
        except BaseException as exc:
            errors.append(exc)

    def run_diagnostic() -> None:
        try:
            driver.diagnostic_command("info")
        except BaseException as exc:
            errors.append(exc)

    first = threading.Thread(target=run_scan)
    second = threading.Thread(target=run_diagnostic)
    first.start()
    assert transport.scan_started.wait(5)
    second.start()
    time.sleep(0.05)
    assert transport.calls.count("info") == 1
    first.join(10)
    second.join(10)
    assert not errors
    assert results == [21]
    assert transport.calls.count("info") == 2




def test_driver_detects_scan_command_in_single_line_help():
    class RealLikeHelpTransport(FakeTransport):
        def __init__(self):
            super().__init__(
                error_commands={
                    "help": "Commands: scan scan_bin data frequencies sweep save recall"
                }
            )
            self.capabilities_hint = None

    transport = RealLikeHelpTransport()
    driver = NanoVNAH4(transport)
    driver.connect()
    assert driver.capabilities.supports_scan
    points = driver.scan(SweepConfig(144_000_000, 148_000_000, 5))
    assert len(points) == 5
    assert any(call.startswith("scan ") for call in transport.calls)
