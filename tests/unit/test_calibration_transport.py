import pytest

from vna_acessivel.devices.transports import FakeTransport


def test_fake_transport_cal_reset():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal reset\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Calibration reset." in response


def test_fake_transport_cal_open():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal open\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Open standard collected." in response


def test_fake_transport_cal_short():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal short\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Short standard collected." in response


def test_fake_transport_cal_load():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal load\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Load standard collected." in response


def test_fake_transport_cal_thru():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal thru\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Thru standard collected." in response


def test_fake_transport_cal_isoln():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal isoln\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Isolation standard collected." in response


def test_fake_transport_cal_done():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal open\r")
    transport.read_until(b"ch>", 3.0)
    transport.write(b"cal short\r")
    transport.read_until(b"ch>", 3.0)
    transport.write(b"cal load\r")
    transport.read_until(b"ch>", 3.0)
    transport.write(b"cal done\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"cal'ed" in response


def test_fake_transport_cal_on_off():
    transport = FakeTransport()
    transport.open()
    transport.write(b"cal on\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Calibration correction enabled." in response

    transport.write(b"cal off\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Calibration correction disabled." in response


def test_fake_transport_save_recall_calibration():
    transport = FakeTransport()
    transport.open()
    transport.write(b"save 3\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Calibration saved to slot 3." in response

    transport.write(b"recall 3\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Calibration recalled from slot 3." in response


def test_fake_transport_save_invalid_slot():
    transport = FakeTransport()
    transport.open()
    transport.write(b"save 9\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Save slot must be 0-4." in response


def test_fake_transport_recall_invalid_slot():
    transport = FakeTransport()
    transport.open()
    transport.write(b"recall -1\r")
    response = transport.read_until(b"ch>", 3.0)
    assert b"Recall slot must be 0-4." in response


def test_fake_transport_cal_requires_open():
    transport = FakeTransport()
    # Não aberto
    with pytest.raises(Exception):
        transport.write(b"cal open\r")
