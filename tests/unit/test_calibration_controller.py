import pytest

from vna_acessivel.application.controller import AppController


def connected_controller(**kwargs):
    from vna_acessivel.devices.transports import FakeTransport

    transport = FakeTransport(**kwargs)
    controller = AppController()
    controller.device = None
    controller.transport = transport
    # Simular conexão direta no driver para testes de controller
    from vna_acessivel.devices.nanovna_h4 import NanoVNAH4

    driver = NanoVNAH4(transport)
    info = driver.connect()
    controller.device = driver
    controller.transport = transport
    controller.device_info = info
    controller.capabilities = driver.capabilities
    controller.connected_port = "SIMULADOR"
    return controller


def test_controller_cal_reset():
    controller = connected_controller()
    response = controller.cal_reset()
    assert response == "Calibration reset."


def test_controller_cal_open_short_load():
    controller = connected_controller()
    assert controller.cal_open() == "Open standard collected."
    assert controller.cal_short() == "Short standard collected."
    assert controller.cal_load() == "Load standard collected."


def test_controller_cal_thru_isoln_done():
    controller = connected_controller()
    assert controller.cal_thru() == "Thru standard collected."
    assert controller.cal_isolation() == "Isolation standard collected."
    done = controller.cal_done()
    assert "cal'ed" in done


def test_controller_cal_on_off():
    controller = connected_controller()
    assert controller.cal_on() == "Calibration correction enabled."
    assert controller.cal_off() == "Calibration correction disabled."


def test_controller_save_load_calibration():
    controller = connected_controller()
    assert controller.save_calibration(1) == "Calibration saved to slot 1."
    assert controller.load_calibration(1) == "Calibration recalled from slot 1."


def test_controller_cal_invalid_slot():
    controller = connected_controller()
    with pytest.raises(Exception):
        controller.save_calibration(-1)
    with pytest.raises(Exception):
        controller.save_calibration(5)
    with pytest.raises(Exception):
        controller.load_calibration(-1)
    with pytest.raises(Exception):
        controller.load_calibration(5)


def test_controller_cal_requires_connection():
    controller = AppController()
    # Sem device conectado
    with pytest.raises(Exception):
        controller.cal_reset()
    with pytest.raises(Exception):
        controller.cal_open()
    with pytest.raises(Exception):
        controller.cal_short()
    with pytest.raises(Exception):
        controller.cal_load()
    with pytest.raises(Exception):
        controller.cal_thru()
    with pytest.raises(Exception):
        controller.cal_isolation()
    with pytest.raises(Exception):
        controller.cal_done()
    with pytest.raises(Exception):
        controller.cal_on()
    with pytest.raises(Exception):
        controller.cal_off()
    with pytest.raises(Exception):
        controller.save_calibration(0)
    with pytest.raises(Exception):
        controller.load_calibration(0)
    with pytest.raises(Exception):
        controller.read_cal_status()


def test_controller_validate_sweep_config():
    controller = connected_controller()
    # Configuração válida deve passar
    controller.validate_sweep_config(76_000_000, 108_000_000, 101)

    # Configuração inválida deve levantar erro
    with pytest.raises(Exception):
        controller.validate_sweep_config(108_000_000, 76_000_000, 101)
    with pytest.raises(Exception):
        controller.validate_sweep_config(0, 100_000_000, 101)


def test_controller_apply_sweep_config_applies_on_device():
    controller = connected_controller()
    controller.apply_sweep_config(144_000_000, 148_000_000, 201)
    assert controller.device.diagnostic_command("sweep") == "144000000 148000000 201"


def test_controller_apply_sweep_config_requires_connection():
    controller = AppController()
    with pytest.raises(Exception):
        controller.apply_sweep_config(144_000_000, 148_000_000, 101)
