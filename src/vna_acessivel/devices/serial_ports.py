from __future__ import annotations

import re

_WINDOWS_COM_RE = re.compile(r"^COM([1-9][0-9]{0,2})$", re.IGNORECASE)
_POSIX_PORT_RE = re.compile(r"^/dev/[A-Za-z0-9._/-]+$")


def normalize_serial_port(value: str | None) -> str | None:
    """Valida e normaliza um nome de porta serial.

    Aceita COM1 a COM256 no Windows (com ou sem o prefixo ``\\\\.\\``)
    e caminhos de porta POSIX como ``/dev/ttyUSB0``. Retorna ``None``
    quando o texto não é uma porta válida.
    """
    if value is None:
        return None
    text = str(value).strip().strip('"').strip("'")
    if not text:
        return None
    if text.startswith("\\\\.\\"):
        text = text[4:].strip()
    match = _WINDOWS_COM_RE.fullmatch(text)
    if match:
        number = int(match.group(1))
        if 1 <= number <= 256:
            return f"COM{number}"
        return None
    if _POSIX_PORT_RE.fullmatch(text):
        return text
    return None


def _port_priority(device: str, description: str) -> tuple[int, int, int, str]:
    lower = description.lower()
    is_bluetooth = (
        "bluetooth" in lower
        or "bth" in lower
        or "bluetooth" in device.lower()
    )
    is_usb = any(
        token in lower
        for token in ("usb", "cp210", "ch340", "ftdi", "uart", "acm")
    )
    match = re.search(r"([0-9]+)$", device)
    number = int(match.group(1)) if match else 9999
    return (
        1 if is_bluetooth else 0,
        0 if is_usb else 1,
        number,
        device.casefold(),
    )


def sort_serial_ports(
    ports: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Coloca portas USB/COM antes das Bluetooth, sem ocultar nenhuma."""
    return sorted(
        ports,
        key=lambda item: _port_priority(
            str(item[0] or ""), str(item[1] or "")
        ),
    )


def serial_port_error(value: str | None) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        return (
            "Informe a porta serial do equipamento, por exemplo COM5, "
            "ou marque Usar simulador sem hardware."
        )
    return (
        f'Porta serial inválida: "{text}". '
        "Digite um nome como COM5 ou escolha uma porta da lista."
    )
