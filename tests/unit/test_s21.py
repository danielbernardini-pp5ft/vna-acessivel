import pytest

from vna_acessivel.application.controller import AppController
from vna_acessivel.devices.base import DeviceError
from vna_acessivel.devices.nanovna_h4 import NanoVNAH4
from vna_acessivel.devices.transports import FakeTransport
from vna_acessivel.domain.models import SweepConfig
from vna_acessivel.ui.panels.s21_panel import format_s21_result


def connected_controller():
    transport = FakeTransport()
    driver = NanoVNAH4(transport)
    info = driver.connect()
    controller = AppController()
    controller.device = driver
    controller.transport = transport
    controller.device_info = info
    controller.capabilities = driver.capabilities
    controller.connected_port = "SIMULADOR"
    return controller


def test_simulator_capabilities_support_s21():
    controller = connected_controller()
    assert controller.capabilities.supports_s21
    assert controller.capabilities.supports_cal_status


def test_controller_scan_s21_returns_transmission_points():
    controller = connected_controller()
    measurement = controller.scan_s21(SweepConfig(3_000_000, 30_000_000, 21))
    assert len(measurement.points) == 21
    for point in measurement.points:
        assert point.s21 is not None
        assert 0.9 < abs(point.s21) < 1.0
    # Não sobrescreve a medição de reflexão (S11).
    assert controller.measurement is None


def test_controller_scan_s21_requires_connection():
    controller = AppController()
    with pytest.raises(DeviceError):
        controller.scan_s21(SweepConfig(3_000_000, 30_000_000, 21))


def test_controller_scan_s21_rejects_missing_s21_data():
    controller = connected_controller()

    class NoS21Transport(FakeTransport):
        def _scan(self, command: str) -> str:
            # Simula resposta antiga com máscara só de S11 (sem dados S21).
            return super()._scan(command.rsplit(" ", 1)[0] + " 3")

    transport = NoS21Transport()
    driver = NanoVNAH4(transport)
    info = driver.connect()
    controller.device = driver
    controller.capabilities = driver.capabilities
    controller.device_info = info
    with pytest.raises(DeviceError):
        controller.scan_s21(SweepConfig(3_000_000, 30_000_000, 21))


def test_format_s21_result_contains_summary_and_table():
    controller = connected_controller()
    measurement = controller.scan_s21(SweepConfig(3_000_000, 30_000_000, 11))
    text = format_s21_result(measurement)
    assert "Maior transmissão" in text
    assert "Menor transmissão" in text
    assert "Frequência (MHz) ; |S21| ; S21 (dB)" in text
    assert "30.0000" in text
