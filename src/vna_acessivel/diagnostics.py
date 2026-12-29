from __future__ import annotations

import argparse
import importlib.metadata
import platform
import sys
from datetime import datetime
from pathlib import Path

from .devices.nanovna_h4 import NanoVNAH4
from .devices.serial_ports import (
    normalize_serial_port,
    serial_port_error,
    sort_serial_ports,
)
from .devices.transports import FakeTransport, SerialTransport

READ_ONLY_COMMANDS = (
    ("info", 3.0),
    ("version", 3.0),
    ("help", 5.0),
    ("sweep", 3.0),
    ("SN", 3.0),
    ("cal", 3.0),
    ("frequencies", 5.0),
    ("data 0", 8.0),
)


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "não instalada"


def list_ports() -> list[tuple[str, str]]:
    try:
        from serial.tools import list_ports as serial_list_ports
    except ImportError:
        return []
    return sort_serial_ports(
        [
            (port.device, port.description or "")
            for port in serial_list_ports.comports()
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vna-diag",
        description=(
            "Diagnóstico somente leitura do NanoVNA. Não altera calibração, "
            "configuração persistente nem firmware."
        ),
    )
    parser.add_argument("--list", action="store_true", help="Lista portas seriais.")
    parser.add_argument("--port", help="Porta serial, por exemplo COM5.")
    parser.add_argument(
        "--sim", action="store_true", help="Usa o simulador para validar o utilitário."
    )
    parser.add_argument(
        "--output",
        default="diagnostico_nanovna.txt",
        help="Arquivo de saída do relatório.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list:
        ports = list_ports()
        if not ports:
            print("Nenhuma porta serial encontrada.")
            return 0
        for device, description in ports:
            print(f"{device}: {description}")
        return 0

    if not args.port and not args.sim:
        print("Informe --port COMx, use --sim ou --list.", file=sys.stderr)
        return 2

    if args.sim:
        transport = FakeTransport()
        label = "SIMULADOR"
    else:
        normalized = normalize_serial_port(args.port)
        if normalized is None:
            print(serial_port_error(args.port), file=sys.stderr)
            return 2
        transport = SerialTransport(normalized)
        label = normalized

    driver = NanoVNAH4(transport)
    sections: list[str] = [
        "Relatório de diagnóstico do NanoVNA",
        f"Gerado em: {datetime.now().isoformat(timespec='seconds')}",
        f"Porta: {label}",
        "Modo: somente leitura (sem gravação de firmware ou calibração)",
        f"Sistema: {platform.platform()}",
        f"Python: {platform.python_version()}",
        f"wxPython: {_package_version('wxPython')}",
        f"pyserial: {_package_version('pyserial')}",
        "",
    ]

    try:
        info = driver.connect()
    except Exception as exc:
        print(f"Falha ao conectar: {exc}", file=sys.stderr)
        return 1

    capabilities = driver.capabilities
    frequency_range = (
        f"{capabilities.min_frequency_hz} a "
        f"{capabilities.max_frequency_hz} Hz"
        if capabilities.min_frequency_hz is not None
        and capabilities.max_frequency_hz is not None
        else "não detectada"
    )
    sections.extend(
        [
            "Identificação detectada",
            f"Modelo: {info.model}",
            f"Firmware: {info.firmware}",
            f"Número de série: {info.serial or 'não informado'}",
            f"Faixa detectada: {frequency_range}",
            f"Pontos: mínimo {capabilities.min_points}; máximo "
            f"{capabilities.max_points if capabilities.max_points is not None else 'não confirmado'}",
            f"Comando scan: {'sim' if capabilities.supports_scan else 'não detectado'}",
            f"Estado de calibração consultável: "
            f"{'sim' if capabilities.supports_cal_status else 'não detectado'}",
            f"Validado com hardware real: {'sim' if capabilities.validated else 'não'}",
        ]
    )
    sections.extend(f"Observação: {note}" for note in capabilities.notes)
    sections.append("")

    try:
        for command, timeout in READ_ONLY_COMMANDS:
            sections.append(f"===== Comando: {command} =====")
            try:
                response = driver.diagnostic_command(command, timeout)
            except Exception as exc:
                sections.append(f"ERRO: {exc}")
            else:
                sections.append(response if response else "(sem resposta textual)")
            sections.append("")
    finally:
        driver.disconnect()

    report = "\n".join(sections)
    Path(args.output).write_text(report, encoding="utf-8")
    print(f"Relatório gravado em {args.output}")
    print(
        "Resumo: "
        f"{info.model}; firmware {info.firmware}; "
        f"scan={'sim' if capabilities.supports_scan else 'não'}; "
        f"pontos máx={capabilities.max_points or 'não confirmado'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
