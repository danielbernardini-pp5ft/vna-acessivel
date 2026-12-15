from __future__ import annotations

import csv
from pathlib import Path

from ..domain.calculations import metrics_for_point
from ..domain.formatting import format_measurement_summary
from ..domain.models import Measurement
from .analysis import format_analysis


class ExportError(Exception):
    pass


CSV_HEADER = (
    "Frequencia_Hz",
    "S11_real",
    "S11_imag",
    "S11_dB",
    "ROE",
    "R_ohm",
    "X_ohm",
    "Z_modulo_ohm",
    "Z_angulo_graus",
    "Perda_retorno_dB",
    "Fase_S11_graus",
)


def export_csv(path: str | Path, measurement: Measurement) -> None:
    try:
        with Path(path).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(CSV_HEADER)
            for point in measurement.points:
                metrics = metrics_for_point(point, measurement.z0)
                writer.writerow(
                    [
                        point.frequency_hz,
                        f"{point.s11.real:.9f}",
                        f"{point.s11.imag:.9f}",
                        _number(metrics.s11_db),
                        _number(metrics.swr),
                        _number(metrics.impedance.real if metrics.impedance else None),
                        _number(metrics.impedance.imag if metrics.impedance else None),
                        _number(metrics.z_magnitude),
                        _number(metrics.z_angle_deg),
                        _number(metrics.return_loss_db),
                        _number(metrics.s11_phase_deg),
                    ]
                )
    except OSError as exc:
        raise ExportError(f"Não foi possível exportar CSV: {exc}") from exc


def export_txt(
    path: str | Path,
    measurement: Measurement,
    swr_limit: float = 2.0,
    target_frequency_hz: int | None = None,
) -> None:
    from .analysis import analyze

    lines = [
        format_measurement_summary(measurement),
        "",
        format_analysis(
            analyze(measurement, target_frequency_hz, swr_limit)
        ),
        "",
        "Pontos medidos",
    ]
    for point in measurement.points:
        metrics = metrics_for_point(point, measurement.z0)
        lines.append(
            f"{point.frequency_hz} Hz; {point.s11.real:.9f}; {point.s11.imag:.9f}; "
            f"ROE {_text(metrics.swr)}; R {_text(metrics.impedance.real if metrics.impedance else None)}; "
            f"X {_text(metrics.impedance.imag if metrics.impedance else None)}; "
            f"S11 {_text(metrics.s11_db)} dB; "
            f"fase de S11 {_text(metrics.s11_phase_deg)} graus; "
            f"perda de retorno {_text(metrics.return_loss_db)} dB"
        )
    if measurement.markers:
        lines.append("")
        lines.append("Marcadores")
        for marker in measurement.markers:
            lines.append(
                f"{marker.id}; {marker.name}; {marker.frequency_hz} Hz; "
                f"estimado={marker.estimated}; {marker.note}"
            )
    try:
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ExportError(f"Não foi possível exportar TXT: {exc}") from exc


def export_touchstone_s1p(path: str | Path, measurement: Measurement) -> None:
    if not measurement.points:
        raise ExportError("A medição não contém pontos para exportar.")
    summary = format_measurement_summary(measurement).splitlines()
    lines = [
        "! Exportado pelo VNA Acessível",
        *(f"! {line}" for line in summary[1:5]),
        f"# Hz S RI R {measurement.z0:g}",
    ]
    for point in measurement.points:
        lines.append(
            f"{point.frequency_hz} {point.s11.real:.12e} {point.s11.imag:.12e}"
        )
    try:
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ExportError(f"Não foi possível exportar Touchstone: {exc}") from exc


def _number(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.9g}"


def _text(value: float | None) -> str:
    if value is None:
        return "não disponível"
    return f"{value:.6g}"
