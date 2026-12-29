import pytest

from vna_acessivel.application.controller import AppController, ControllerError
from vna_acessivel.devices.base import DeviceError
from vna_acessivel.domain.models import AppSettings, SweepConfig


@pytest.fixture
def controller(tmp_path):
    settings = AppSettings(last_directory=str(tmp_path))
    return AppController(settings=settings)


def test_connect_and_disconnect_simulated(controller):
    info = controller.connect_simulated()
    assert "NanoVNA-H4" in info.model
    assert controller.is_connected
    assert controller.capabilities is not None
    assert controller.connected_port == "SIMULADOR"
    controller.disconnect()
    assert not controller.is_connected


def test_scan_creates_measurement(controller):
    controller.connect_simulated()
    measurement = controller.scan(SweepConfig(76_000_000, 108_000_000, 101))
    assert len(measurement.points) == 101
    assert controller.measurement is measurement
    assert measurement.device.model.startswith("NanoVNA-H4")


def test_scan_requires_connection(controller):
    with pytest.raises(DeviceError):
        controller.scan(SweepConfig(76_000_000, 108_000_000, 101))


def test_markers_nearest_and_interpolated(controller):
    controller.connect_simulated()
    measurement = controller.scan(SweepConfig(76_000_000, 108_000_000, 101))
    marker = controller.create_marker_at_point(100_000_000)
    assert marker.frequency_hz in measurement.frequencies
    assert not marker.estimated
    interpolated = controller.create_marker(100_000_100, interpolate=True)
    assert interpolated.estimated
    assert interpolated.frequency_hz == 100_000_100
    controller.rename_marker(interpolated.id, "Interpolado")
    assert any(m.name == "Interpolado" for m in controller.markers)
    controller.remove_marker(marker.id)
    assert all(m.id != marker.id for m in controller.markers)


def test_marker_requires_measurement(controller):
    with pytest.raises(ControllerError):
        controller.create_marker(100_000_000)


def test_interpolated_marker_rejects_frequency_outside_sweep(controller):
    controller.connect_simulated()
    controller.scan(SweepConfig(76_000_000, 108_000_000, 21))
    with pytest.raises(ControllerError):
        controller.create_marker(120_000_000, interpolate=True)
    nearest = controller.create_marker(120_000_000, interpolate=False)
    assert nearest.frequency_hz == 108_000_000


def test_analysis_requires_measurement(controller):
    with pytest.raises(ControllerError):
        controller.analyze()


def test_save_load_export_and_compare(controller, tmp_path):
    controller.connect_simulated()
    controller.scan(SweepConfig(76_000_000, 108_000_000, 101))
    controller.create_marker(100_000_000)
    json_path = tmp_path / "medicao.json"
    controller.save_measurement(str(json_path))
    assert json_path.exists()

    controller.measurement = None
    controller.markers = []
    loaded = controller.load_measurement(str(json_path))
    assert len(loaded.points) == 101

    csv_path = tmp_path / "medicao.csv"
    txt_path = tmp_path / "medicao.txt"
    s1p_path = tmp_path / "medicao.s1p"
    controller.export_csv(str(csv_path))
    controller.export_txt(str(txt_path), 100_000_000, 2.0)
    controller.export_touchstone(str(s1p_path))
    assert csv_path.exists()
    assert txt_path.exists()
    assert s1p_path.exists()

    other, result = controller.compare_with(str(json_path), 100_000_000, 2.0)
    assert len(other.points) == 101
    assert result.min_swr_delta == pytest.approx(0.0)


def test_cal_status(controller):
    with pytest.raises(DeviceError):
        controller.read_cal_status()
    controller.connect_simulated()
    assert "cal'ed" in controller.read_cal_status()


def test_save_settings(controller, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    controller.settings.decimal_places = 5
    controller.save_settings()
    from vna_acessivel.persistence.storage import load_settings

    assert load_settings().decimal_places == 5


def test_disconnect_is_idempotent(controller):
    controller.disconnect()
    controller.disconnect()
    assert not controller.is_connected


def test_connect_serial_rejects_invalid_port_before_opening(controller):
    with pytest.raises(ValueError, match="Porta serial inválida"):
        controller.connect_serial("COM257")
    assert not controller.is_connected
    assert controller.connected_port is None
