import pytest

from vna_acessivel.devices.base import DeviceError
from vna_acessivel.devices.nanovna_h4 import NanoVNAH4
from vna_acessivel.devices.transports import FakeTransport


def connected_driver(**kwargs):
    transport = FakeTransport(**kwargs)
    driver = NanoVNAH4(transport)
    info = driver.connect()
    return transport, driver, info


def test_cal_reset_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_reset()
    assert response == "Calibration reset."


def test_cal_open_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_open()
    assert response == "Open standard collected."


def test_cal_short_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_short()
    assert response == "Short standard collected."


def test_cal_load_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_load()
    assert response == "Load standard collected."


def test_cal_thru_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_thru()
    assert response == "Thru standard collected."


def test_cal_isolation_returns_success():
    _, driver, _ = connected_driver()
    response = driver.cal_isolation()
    assert response == "Isolation standard collected."


def test_cal_done_returns_status():
    _, driver, _ = connected_driver()
    # Coletar alguns padrões antes do DONE
    driver.cal_open()
    driver.cal_short()
    driver.cal_load()
    response = driver.cal_done()
    assert "cal'ed" in response
    assert "C0" in response


def test_cal_on_and_off():
    _, driver, _ = connected_driver()
    assert driver.cal_on() == "Calibration correction enabled."
    assert driver.cal_off() == "Calibration correction disabled."


def test_save_calibration_slot():
    _, driver, _ = connected_driver()
    response = driver.save_calibration(0)
    assert response == "Calibration saved to slot 0."


def test_load_calibration_slot():
    _, driver, _ = connected_driver()
    response = driver.load_calibration(1)
    assert response == "Calibration recalled from slot 1."


def test_save_calibration_invalid_slot():
    _, driver, _ = connected_driver()
    with pytest.raises(DeviceError):
        driver.save_calibration(-1)
    with pytest.raises(DeviceError):
        driver.save_calibration(5)


def test_load_calibration_invalid_slot():
    _, driver, _ = connected_driver()
    with pytest.raises(DeviceError):
        driver.load_calibration(-1)
    with pytest.raises(DeviceError):
        driver.load_calibration(5)


def test_calibration_commands_require_connection():
    transport = FakeTransport()
    driver = NanoVNAH4(transport)
    # Não conectado: deve levantar DeviceError
    with pytest.raises(DeviceError):
        driver.cal_reset()
    with pytest.raises(DeviceError):
        driver.cal_open()
    with pytest.raises(DeviceError):
        driver.cal_short()
    with pytest.raises(DeviceError):
        driver.cal_load()
    with pytest.raises(DeviceError):
        driver.cal_thru()
    with pytest.raises(DeviceError):
        driver.cal_isolation()
    with pytest.raises(DeviceError):
        driver.cal_done()
    with pytest.raises(DeviceError):
        driver.cal_on()
    with pytest.raises(DeviceError):
        driver.cal_off()
    with pytest.raises(DeviceError):
        driver.save_calibration(0)
    with pytest.raises(DeviceError):
        driver.load_calibration(0)


def test_cal_status_after_calibration_steps():
    _, driver, _ = connected_driver()
    # Estado inicial calibrado do simulador
    status = driver.read_cal_status()
    assert "cal'ed" in status

    # Reset limpa o estado
    driver.cal_reset()
    status = driver.read_cal_status()
    assert status == ""

    # Após coletar OPEN e SHORT o estado reflete os sinalizadores
    driver.cal_open()
    assert "open" in driver.read_cal_status()
    driver.cal_short()
    status = driver.read_cal_status()
    assert "open" in status and "short" in status
    driver.cal_load()
    response = driver.cal_done()
    assert "cal'ed" in response
    final_status = driver.read_cal_status()
    assert "load" in final_status and "Es" in final_status and "Er" in final_status


def test_full_solt_sequence():
    _, driver, _ = connected_driver()
    driver.cal_reset()
    assert driver.cal_open() == "Open standard collected."
    assert driver.cal_short() == "Short standard collected."
    assert driver.cal_load() == "Load standard collected."
    done = driver.cal_done()
    assert "cal'ed" in done
    assert driver.cal_on() == "Calibration correction enabled."
    saved = driver.save_calibration(2)
    assert saved == "Calibration saved to slot 2."
    recalled = driver.load_calibration(2)
    assert recalled == "Calibration recalled from slot 2."


def test_apply_sweep_config_sends_sweep_to_device():
    from vna_acessivel.domain.models import SweepConfig

    _, driver, _ = connected_driver()
    config = SweepConfig(start_hz=144_000_000, stop_hz=148_000_000, points=101)
    driver.apply_sweep_config(config)
    assert driver.diagnostic_command("sweep") == "144000000 148000000 101"


def test_apply_sweep_config_requires_connection():
    from vna_acessivel.domain.models import SweepConfig

    driver = NanoVNAH4(FakeTransport())
    config = SweepConfig(start_hz=144_000_000, stop_hz=148_000_000, points=101)
    with pytest.raises(DeviceError):
        driver.apply_sweep_config(config)


def test_apply_sweep_config_rejects_out_of_range():
    from vna_acessivel.domain.models import SweepConfig

    _, driver, _ = connected_driver()
    config = SweepConfig(start_hz=144_000_000, stop_hz=3_000_000_000, points=101)
    with pytest.raises(DeviceError):
        driver.apply_sweep_config(config)
    assert driver.diagnostic_command("sweep") == "50000 1500000000 101"
