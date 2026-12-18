import pytest

from vna_acessivel.devices.base import TransportError, TransportTimeout
from vna_acessivel.devices.transports.serial_transport import SerialTransport


class DummySerial:
    def __init__(self, responses=b""):
        self.buffer = responses
        self.is_open = True
        self.written = b""
        self.timeout = 0.05

    @property
    def in_waiting(self):
        return len(self.buffer)

    def read(self, size=1):
        if not self.buffer:
            return b""
        chunk = self.buffer[:size]
        self.buffer = self.buffer[size:]
        return chunk

    def write(self, data):
        self.written += data

    def flush(self):
        pass

    def close(self):
        self.is_open = False

    def reset_input_buffer(self):
        self.buffer = b""

    def reset_output_buffer(self):
        pass


def test_read_until_returns_until_marker():
    transport = SerialTransport("COM1")
    transport._serial = DummySerial(b"dados\r\nch>resto")
    data = transport.read_until(b"ch>", 1.0)
    assert data == b"dados\r\nch>"
    assert transport.is_open


def test_read_until_times_out():
    transport = SerialTransport("COM1")
    transport._serial = DummySerial(b"")
    with pytest.raises(TransportTimeout):
        transport.read_until(b"ch>", 0.05)


def test_write_and_open_state_errors():
    transport = SerialTransport("COM1")
    with pytest.raises(TransportError):
        transport.write(b"info\r")
    transport._serial = DummySerial()
    transport.write(b"info\r")
    assert transport._serial.written == b"info\r"
    transport.close()
    assert not transport.is_open


def test_write_failure_is_wrapped():
    class FailingSerial(DummySerial):
        def write(self, data):
            raise RuntimeError("quebrou")

    transport = SerialTransport("COM1")
    transport._serial = FailingSerial()
    with pytest.raises(TransportError):
        transport.write(b"info\r")


def test_read_exact_returns_exact_bytes_and_preserves_leftover():
    transport = SerialTransport("COM1")
    transport._serial = DummySerial(b"\x04\x00\x00\x00DADOSch> ")
    header = transport.read_exact(8, 1.0)
    assert header == b"\x04\x00\x00\x00DADO"
    rest = transport.read_until(b"ch>", 1.0)
    assert rest == b"Sch>"
    assert transport._read_buffer == bytearray(b" ")


def test_read_exact_times_out_when_incomplete():
    transport = SerialTransport("COM1")
    transport._serial = DummySerial(b"ab")
    with pytest.raises(TransportTimeout):
        transport.read_exact(4, 0.05)
