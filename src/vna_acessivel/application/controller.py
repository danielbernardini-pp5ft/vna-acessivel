from __future__ import annotations

import sys
import threading
import traceback
from typing import Callable

from ..application.analysis import AnalysisResult, ComparisonResult, analyze, compare
from ..application.export_service import (
    ExportError,
    export_csv,
    export_touchstone_s1p,
    export_txt,
)
from ..devices.base import DeviceError
from ..devices.nanovna_h4 import NanoVNAH4
from ..devices.serial_ports import (
    list_serial_ports,
    normalize_serial_port,
    serial_port_error,
)
from ..devices.transports import FakeTransport, SerialTransport
from ..domain.calculations import (
    SwrMaximum,
    interpolate_at_frequency,
    max_swr_point,
    nearest_point,
)
from ..domain.models import (
    AppSettings,
    BatteryStatus,
    CalibrationSlotRecord,
    DeviceCapabilities,
    DeviceInfo,
    Marker,
    Measurement,
    SdFile,
    SweepConfig,
)
from ..persistence.storage import (
    StorageError,
    load_calibration_slots,
    load_measurement,
    load_settings,
    save_calibration_slot_record,
    save_measurement,
    save_settings,
)

LogCallback = Callable[[str, str], None]


def _noop_log(message: str, category: str = "info") -> None:
    return None


class ControllerError(Exception):
    pass


class AppController:
    def __init__(
        self,
        settings: AppSettings | None = None,
        log: LogCallback | None = None,
        diagnostics=None,
    ) -> None:
        self.settings = settings or load_settings()
        self.diagnostics = diagnostics
        self.device: NanoVNAH4 | None = None
        self.transport = None
        self.device_info: DeviceInfo | None = None
        self.capabilities: DeviceCapabilities | None = None
        self.measurement: Measurement | None = None
        self.markers: list[Marker] = []
        self.connected_port: str | None = None
        self._log = log or _noop_log

    def list_ports(self, report_errors: bool = True) -> list[tuple[str, str]]:
        ports, errors = list_serial_ports()
        if errors and report_errors:
            detail = "; ".join(errors)
            self._log(f"Falha ao listar portas seriais: {detail}", "aviso")
            self.report_error(
                "app_error",
                "serial.list",
                f"Falha ao listar portas seriais: {detail}",
            )
        return ports

    def connect_serial(self, port: str) -> DeviceInfo:
        normalized = normalize_serial_port(port)
        if normalized is None:
            raise ValueError(serial_port_error(port))
        self.disconnect()
        transport = SerialTransport(normalized)
        if self.diagnostics is not None:
            self.diagnostics.simulated = False
            self.diagnostics.usb_snapshot = {
                "porta": normalized,
                "velocidade": str(getattr(transport, "baudrate", "")),
                "timeout_s": str(getattr(transport, "timeout", "")),
                "modelo_usb": str(getattr(transport, "fallback_model", None) or "não informado"),
            }
            self.diagnostics.event("connect_serial", "device.connect", f"Tentando conectar na porta {normalized}.", {"porta": normalized})
        info = self._connect_transport(transport)
        self.connected_port = normalized
        return info

    def connect_simulated(self) -> DeviceInfo:
        self.disconnect()
        transport = FakeTransport()
        if self.diagnostics is not None:
            self.diagnostics.simulated = True
            self.diagnostics.usb_snapshot = {"porta": "SIMULADOR", "modo": "simulado"}
        info = self._connect_transport(transport)
        self.connected_port = "SIMULADOR"
        return info

    def _connect_transport(self, transport) -> DeviceInfo:
        hook = self._on_protocol if self.diagnostics is not None else None
        driver = NanoVNAH4(transport, protocol_hook=hook)
        try:
            info = driver.connect()
        except Exception as exc:
            self.device = None
            self.transport = None
            self.device_info = None
            self.capabilities = None
            detail = traceback.format_exc()
            message = str(exc) or detail
            category = "serial_open" if "porta" in message.lower() and "abrir" in message.lower() else "device_not_recognized"
            self._report_error(category, "device.connect", f"Falha ao conectar: {message}", detail)
            raise
        self.device = driver
        self.transport = transport
        self.device_info = info
        self.capabilities = driver.capabilities
        if self.diagnostics is not None:
            caps = driver.capabilities
            self.diagnostics.event(
                "connect_ok",
                "device.connect",
                f"Conectado a {info.model}; firmware {info.firmware}.",
                {
                    "modelo": info.model,
                    "firmware": info.firmware,
                    "pontos_min": str(caps.min_points),
                    "pontos_max": str(caps.max_points if caps.max_points is not None else "não confirmado"),
                    "scan": "sim" if caps.supports_scan else "não",
                    "sweep_pontos": "sim" if caps.supports_sweep_points else "não",
                },
            )
        self.log(
            f"Conectado a {info.model}; firmware {info.firmware}.",
            "info",
        )
        return info

    def _on_protocol(self, command: str, response: str, duration_ms: int, note: str = "") -> None:
        if self.diagnostics is not None:
            self.diagnostics.protocol(command, response, duration_ms, note)

    def report_error(
        self,
        category: str,
        module: str,
        description: str,
        stack_trace: str = "",
    ) -> None:
        if self.diagnostics is None:
            return
        try:
            self.diagnostics.submit_error(
                category,
                module,
                description,
                stack_trace,
                simulated=self.diagnostics.simulated,
                auto_upload=bool(self.settings.send_diagnostics),
            )
        except Exception:
            pass

    def _report_error(
        self,
        category: str,
        module: str,
        description: str,
        stack_trace: str = "",
    ) -> None:
        self.report_error(category, module, description, stack_trace)

    def disconnect(self) -> None:
        if self.device is not None:
            self.device.disconnect()
        self.device = None
        self.transport = None
        self.device_info = None
        self.capabilities = None
        if self.connected_port:
            self.log(f"Desconectado de {self.connected_port}.", "info")
        self.connected_port = None

    @property
    def is_connected(self) -> bool:
        return self.device is not None

    def scan(
        self,
        config: SweepConfig,
        progress: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> Measurement:
        if self.device is None:
            raise DeviceError("Conecte o equipamento antes de medir.")
        try:
            points = self.device.scan(config, progress, cancel)
        except Exception as exc:
            from ..devices.base import OperationCancelled

            if not isinstance(exc, OperationCancelled):
                self._report_error(
                    "scan_error",
                    "device.scan",
                    f"Falha na varredura ({config.start_hz} a {config.stop_hz} Hz, {config.points} pontos): {exc}",
                    traceback.format_exc(),
                )
            raise
        measurement = Measurement(
            config=config,
            points=points,
            device=self.device.info,
            z0=self.settings.z0,
        )
        self.measurement = measurement
        self.markers = measurement.markers
        self.log(
            f"Medição concluída: {len(points)} pontos entre "
            f"{config.start_hz / 1e6:.6f} MHz e {config.stop_hz / 1e6:.6f} MHz.",
            "info",
        )
        return measurement

    def scan_s21(
        self,
        config: SweepConfig,
        progress: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> Measurement:
        if self.device is None:
            raise DeviceError("Conecte o equipamento antes de medir S21.")
        try:
            points = self.device.scan(config, progress, cancel)
        except Exception as exc:
            from ..devices.base import OperationCancelled

            if not isinstance(exc, OperationCancelled):
                self._report_error(
                    "scan_error",
                    "device.scan_s21",
                    f"Falha na varredura S21: {exc}",
                    traceback.format_exc(),
                )
            raise
        if not points or any(point.s21 is None for point in points):
            raise DeviceError(
                "O equipamento não retornou dados de transmissão S21 "
                "para esta medição."
            )
        measurement = Measurement(
            config=config,
            points=points,
            device=self.device.info,
            z0=self.settings.z0,
        )
        self.log(
            f"Medição S21 concluída: {len(points)} pontos entre "
            f"{config.start_hz / 1e6:.6f} MHz e {config.stop_hz / 1e6:.6f} MHz.",
            "info",
        )
        return measurement

    def analyze(
        self,
        target_frequency_hz: int | None = None,
        swr_limit: float = 2.0,
    ) -> AnalysisResult:
        if self.measurement is None:
            raise ControllerError("Não há medição para analisar.")
        return analyze(self.measurement, target_frequency_hz, swr_limit)

    def create_marker(
        self,
        frequency_hz: int,
        name: str | None = None,
        interpolate: bool = False,
        note: str = "",
    ) -> Marker:
        if self.measurement is None:
            raise ControllerError("Não há medição para criar marcador.")
        if not self.measurement.points:
            raise ControllerError("A medição não possui pontos.")
        if interpolate:
            lowest = min(point.frequency_hz for point in self.measurement.points)
            highest = max(point.frequency_hz for point in self.measurement.points)
            if frequency_hz < lowest or frequency_hz > highest:
                raise ControllerError(
                    "A frequência está fora da faixa medida; não é possível "
                    "interpolar com os dados disponíveis."
                )
            point = interpolate_at_frequency(self.measurement.points, frequency_hz)
            if point is None:
                raise ControllerError("Não foi possível interpolar a frequência.")
            stored_frequency = frequency_hz
            measured = nearest_point(self.measurement.points, frequency_hz)
            estimated = measured is None or measured.frequency_hz != frequency_hz
        else:
            point = nearest_point(self.measurement.points, frequency_hz)
            if point is None:
                raise ControllerError("Não foi possível localizar o ponto mais próximo.")
            stored_frequency = point.frequency_hz
            estimated = False
        marker_id = max((marker.id for marker in self.markers), default=0) + 1
        marker = Marker(
            id=marker_id,
            name=name or f"Marcador {marker_id}",
            frequency_hz=stored_frequency,
            estimated=estimated,
            note=note,
        )
        self.markers.append(marker)
        self.measurement.markers = self.markers
        self.log(f"Marcador criado: {marker.name}.", "info")
        return marker

    def create_marker_at_point(
        self, frequency_hz: int, name: str | None = None
    ) -> Marker:
        return self.create_marker(frequency_hz, name, interpolate=False)

    def remove_marker(self, marker_id: int) -> None:
        self.markers[:] = [
            marker for marker in self.markers if marker.id != marker_id
        ]
        if self.measurement is not None:
            self.measurement.markers = self.markers
        self.log(f"Marcador {marker_id} removido.", "info")

    def rename_marker(self, marker_id: int, name: str) -> None:
        for marker in self.markers:
            if marker.id == marker_id:
                marker.name = name
                self.log(f"Marcador {marker_id} renomeado para {name}.", "info")
                return
        raise ControllerError("Marcador não encontrado.")

    def save_measurement(self, path: str) -> None:
        if self.measurement is None:
            raise ControllerError("Não há medição para salvar.")
        self.measurement.markers = self.markers
        save_measurement(path, self.measurement)
        self.log(f"Medição salva em {path}.", "info")

    def load_measurement(self, path: str) -> Measurement:
        measurement = load_measurement(path)
        self.measurement = measurement
        self.markers = measurement.markers
        self.log(f"Medição carregada de {path}.", "info")
        return measurement

    def export_csv(self, path: str) -> None:
        if self.measurement is None:
            raise ControllerError("Não há medição para exportar.")
        export_csv(path, self.measurement)
        self.log(f"CSV exportado para {path}.", "info")

    def export_txt(
        self, path: str, target_frequency_hz: int | None = None, swr_limit: float = 2.0
    ) -> None:
        if self.measurement is None:
            raise ControllerError("Não há medição para exportar.")
        export_txt(path, self.measurement, swr_limit, target_frequency_hz)
        self.log(f"TXT exportado para {path}.", "info")

    def export_touchstone(self, path: str) -> None:
        if self.measurement is None:
            raise ControllerError("Não há medição para exportar.")
        export_touchstone_s1p(path, self.measurement)
        self.log(f"Touchstone exportado para {path}.", "info")

    def compare_with(
        self,
        path: str,
        target_frequency_hz: int | None = None,
        swr_limit: float = 2.0,
    ) -> tuple[Measurement, ComparisonResult]:
        if self.measurement is None:
            raise ControllerError("Não há medição atual para comparar.")
        other = load_measurement(path)
        result = compare(
            self.measurement, other, target_frequency_hz, swr_limit
        )
        self.log(f"Comparação concluída com {path}.", "info")
        return other, result

    def read_battery_status(self) -> BatteryStatus:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para consultar a bateria.")
        return self.device.read_battery_status()

    def list_sd_files(self) -> list[SdFile]:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para listar o cartão SD.")
        return self.device.list_sd_files()

    def read_sd_file(self, name: str) -> bytes:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para ler o cartão SD.")
        return self.device.read_sd_file(name)

    def delete_sd_file(self, name: str) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para excluir do cartão SD.")
        return self.device.delete_sd_file(name)

    def load_calibration_slots(self) -> list[CalibrationSlotRecord]:
        return load_calibration_slots()

    def save_calibration_slot(
        self, record: CalibrationSlotRecord
    ) -> list[CalibrationSlotRecord]:
        records = save_calibration_slot_record(record)
        self.log(
            f"Registro local da calibração atualizado: slot {record.slot} "
            f"({record.name}).",
            "info",
        )
        return records

    def read_current_sweep_config(self) -> SweepConfig | None:
        if self.device is None:
            return None
        try:
            response = self.device.diagnostic_command("sweep", 3.0)
        except Exception:
            return None
        parts = response.split()
        if len(parts) < 3:
            return None
        try:
            return SweepConfig(int(parts[0]), int(parts[1]), int(parts[2]))
        except (TypeError, ValueError):
            return None

    def verify_calibration_with_load(
        self, config: SweepConfig
    ) -> SwrMaximum | None:
        """Faz varredura de conferência sem substituir a medição atual."""
        if self.device is None:
            raise DeviceError(
                "Conecte o equipamento para conferir a calibração com a carga LOAD."
            )
        points = self.device.scan(config)
        return max_swr_point(points)

    def read_cal_status(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para consultar a calibração.")
        return self.device.read_cal_status()

    def cal_reset(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para redefinir a calibração.")
        return self.device.cal_reset()

    def cal_open(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para coletar o padrão OPEN.")
        return self.device.cal_open()

    def cal_short(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para coletar o padrão SHORT.")
        return self.device.cal_short()

    def cal_load(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para coletar o padrão LOAD.")
        return self.device.cal_load()

    def cal_thru(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para coletar o padrão THRU.")
        return self.device.cal_thru()

    def cal_isolation(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para coletar o padrão ISOLN.")
        return self.device.cal_isolation()

    def cal_done(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para finalizar a calibração.")
        return self.device.cal_done()

    def cal_on(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para habilitar a correção.")
        return self.device.cal_on()

    def cal_off(self) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para desabilitar a correção.")
        return self.device.cal_off()

    def save_calibration(self, slot: int) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para salvar a calibração.")
        return self.device.save_calibration(slot)

    def load_calibration(self, slot: int) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento para recuperar a calibração.")
        return self.device.load_calibration(slot)

    def validate_sweep_config(self, start_hz: int, stop_hz: int, points: int) -> None:
        if self.device is None:
            raise DeviceError("Conecte o equipamento antes de validar a faixa.")
        from ..domain.models import SweepConfig

        config = SweepConfig(start_hz=start_hz, stop_hz=stop_hz, points=points)
        self.device._validate_config(config)

    def apply_sweep_config(self, start_hz: int, stop_hz: int, points: int) -> str:
        if self.device is None:
            raise DeviceError("Conecte o equipamento antes de aplicar a faixa.")
        from ..domain.models import SweepConfig

        config = SweepConfig(start_hz=start_hz, stop_hz=stop_hz, points=points)
        return self.device.apply_sweep_config(config)

    def save_settings(self) -> None:
        try:
            save_settings(self.settings)
            self.log("Configurações salvas.", "info")
        except OSError as exc:
            raise ControllerError(f"Não foi possível salvar configurações: {exc}") from exc

    def log(self, message: str, category: str = "info") -> None:
        try:
            self._log(message, category)
        except Exception:
            pass


__all__ = [
    "AppController",
    "ControllerError",
    "ExportError",
    "StorageError",
]
