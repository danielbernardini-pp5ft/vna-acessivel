from vna_acessivel.devices.serial_ports import (
    normalize_serial_port,
    serial_port_error,
    sort_serial_ports,
)


def test_normalize_common_windows_serial_ports():
    assert normalize_serial_port("COM5") == "COM5"
    assert normalize_serial_port("com5") == "COM5"
    assert normalize_serial_port("  COM12  ") == "COM12"
    assert normalize_serial_port("COM256") == "COM256"
    assert normalize_serial_port(r"\\.\COM10") == "COM10"


def test_normalize_rejects_invalid_windows_ports():
    assert normalize_serial_port("") is None
    assert normalize_serial_port(None) is None
    assert normalize_serial_port("COM0") is None
    assert normalize_serial_port("COM257") is None
    assert normalize_serial_port("Com3?") is None
    assert normalize_serial_port("Nenhuma porta serial encontrada") is None


def test_normalize_accepts_posix_serial_port_and_error_messages():
    assert normalize_serial_port("/dev/ttyUSB0") == "/dev/ttyUSB0"
    assert "Informe a porta serial" in serial_port_error("")
    assert "Porta serial inválida" in serial_port_error("abc")
    assert "COM5" in serial_port_error("abc")


def test_sort_serial_ports_puts_usb_before_bluetooth_without_hiding():
    ports = [
        ("COM3", "Serial Padrão por link Bluetooth (COM3)"),
        ("COM5", "USB Serial Device (COM5)"),
        ("COM4", "Serial Padrão por link Bluetooth (COM4)"),
    ]
    assert sort_serial_ports(ports) == [
        ("COM5", "USB Serial Device (COM5)"),
        ("COM3", "Serial Padrão por link Bluetooth (COM3)"),
        ("COM4", "Serial Padrão por link Bluetooth (COM4)"),
    ]
