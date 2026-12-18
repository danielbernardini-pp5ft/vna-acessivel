import pytest

from vna_acessivel.application.controller import AppController
from vna_acessivel.devices.base import DeviceError
from vna_acessivel.devices.nanovna_h4 import NanoVNAH4
from vna_acessivel.devices.transports import FakeTransport
from vna_acessivel.domain.calculations import (
    battery_percent_estimate,
    parse_battery_millivolts,
)
from vna_acessivel.domain.formatting import format_battery_reading


def connected_driver(**kwargs):
    transport = FakeTransport(**kwargs)
    driver = NanoVNAH4(transport)
    driver.connect()
    return transport, driver


def test_parse_battery_accepts_millivolts_and_volts_comma():
    assert parse_battery_millivolts("4123mV") == 4123
    assert parse_battery_millivolts("4,123 V") == 4123
    assert parse_battery_millivolts("4.123V") == 4123
    assert parse_battery_millivolts("4123") == 4123


def test_parse_battery_rejects_errors_and_empty():
    assert parse_battery_millivolts("") is None
    assert parse_battery_millivolts("Command not recognised.") is None
    assert parse_battery_millivolts("usage: vbat") is None
    assert parse_battery_millivolts("erro") is None


def test_battery_percent_clamps_between_zero_and_hundred():
    assert battery_percent_estimate(3300) == 0
    assert battery_percent_estimate(3750) == 50
    assert battery_percent_estimate(4200) == 100
    assert battery_percent_estimate(3000) == 0
    assert battery_percent_estimate(4300) == 100
    assert battery_percent_estimate(0) is None


def test_format_battery_reading():
    assert format_battery_reading(4123) == "4.123 V (estimativa 91%)"
    assert format_battery_reading(None) == "não disponível"
    assert format_battery_reading(0) == "não disponível"


def test_driver_reads_battery_from_simulator():
    _, driver = connected_driver()
    status = driver.read_battery_status()
    assert status.supported
    assert status.voltage_mv == 4123
    assert "4123" in status.raw


def test_driver_battery_unsupported_reports_not_available_without_hang():
    _, driver = connected_driver(
        error_commands={"vbat": "Command not recognised."}
    )
    status = driver.read_battery_status()
    assert not status.supported
    assert status.voltage_mv is None
    assert "not recognised" in status.raw.lower()


def test_driver_battery_timeout_is_reported_as_unsupported():
    _, driver = connected_driver(fail_commands=("vbat",))
    status = driver.read_battery_status()
    assert not status.supported
    assert status.voltage_mv is None


def test_controller_battery_requires_connection():
    controller = AppController()
    with pytest.raises(DeviceError):
        controller.read_battery_status()
    controller.connect_simulated()
    status = controller.read_battery_status()
    assert status.supported
    assert status.voltage_mv == 4123


def test_simulator_detects_sd_support_from_help():
    _, driver = connected_driver()
    assert driver.capabilities.supports_sd_card


def test_driver_without_sd_commands_in_help_rejects_sd_access():
    class NoSdTransport(FakeTransport):
        def __init__(self):
            super().__init__(
                error_commands={"help": "Commands: scan cal sweep version"}
            )
            self.capabilities_hint = None

    transport = NoSdTransport()
    driver = NanoVNAH4(transport)
    driver.connect()
    assert not driver.capabilities.supports_sd_card
    with pytest.raises(DeviceError):
        driver.list_sd_files()
    with pytest.raises(DeviceError):
        driver.read_sd_file("cal_fm.cal")


def test_list_sd_files_returns_name_and_size():
    _, driver = connected_driver()
    files = driver.list_sd_files()
    assert [file.name for file in files] == ["cal_fm.cal", "medicao_fm.s2p"]
    expected = FakeTransport.default_sd_files()
    for file in files:
        assert file.size_bytes == len(expected[file.name])


def test_read_sd_file_binary_with_prompt_markers_preserves_exact_bytes():
    _, driver = connected_driver()
    data = driver.read_sd_file("cal_fm.cal")
    assert data == FakeTransport.default_sd_files()["cal_fm.cal"]
    assert b"\r\nch>" in data
    assert len(data) == 13


def test_read_sd_file_missing_returns_clear_error():
    _, driver = connected_driver()
    with pytest.raises(DeviceError) as info:
        driver.read_sd_file("nao_existe.cal")
    assert "não encontrado" in str(info.value)


def test_read_sd_file_no_card_returns_clear_error():
    _, driver = connected_driver(sd_card_present=False)
    with pytest.raises(DeviceError) as info:
        driver.read_sd_file("cal_fm.cal")
    assert "microSD não encontrado" in str(info.value)


def test_list_sd_files_no_card_returns_clear_error():
    _, driver = connected_driver(sd_card_present=False)
    with pytest.raises(DeviceError) as info:
        driver.list_sd_files()
    assert "microSD não encontrado" in str(info.value)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "com espaco.cal",
        'com"aspas.cal',
        "com'aspas.cal",
        "com\tcontrole.cal",
        "a" * 49 + ".cal",
    ],
)
def test_invalid_sd_file_names_are_rejected(name):
    _, driver = connected_driver()
    with pytest.raises(DeviceError):
        driver.read_sd_file(name)
    with pytest.raises(DeviceError):
        driver.delete_sd_file(name)


def test_delete_sd_file_removes_from_simulator():
    transport, driver = connected_driver()
    response = driver.delete_sd_file("cal_fm.cal")
    assert response == "delete: cal_fm.cal OK"
    assert [file.name for file in driver.list_sd_files()] == ["medicao_fm.s2p"]
    assert "sd_delete cal_fm.cal" in transport.calls


def test_delete_missing_sd_file_returns_error_with_response():
    _, driver = connected_driver()
    with pytest.raises(DeviceError) as info:
        driver.delete_sd_file("nao_existe.cal")
    assert "Não foi possível excluir" in str(info.value)
    assert "err" in str(info.value)


def test_delete_no_card_returns_clear_error():
    _, driver = connected_driver(sd_card_present=False)
    with pytest.raises(DeviceError) as info:
        driver.delete_sd_file("cal_fm.cal")
    assert "microSD não encontrado" in str(info.value)


def test_controller_sd_operations_require_connection_and_use_simulator():
    controller = AppController()
    with pytest.raises(DeviceError):
        controller.list_sd_files()
    with pytest.raises(DeviceError):
        controller.read_sd_file("cal_fm.cal")
    with pytest.raises(DeviceError):
        controller.delete_sd_file("cal_fm.cal")
    controller.connect_simulated()
    files = controller.list_sd_files()
    assert len(files) == 2
    data = controller.read_sd_file("cal_fm.cal")
    assert data == FakeTransport.default_sd_files()["cal_fm.cal"]
    assert controller.delete_sd_file("cal_fm.cal") == "delete: cal_fm.cal OK"
    assert len(controller.list_sd_files()) == 1
