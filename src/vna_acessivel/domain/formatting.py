from __future__ import annotations

import math
from datetime import datetime

from .calculations import PointMetrics, metrics_for_point
from .frequency_profiles import (
    CATEGORY_RADCOM,
    fm_channel_category,
    fm_channel_frequency_hz,
)
from .models import Marker, Measurement, SweepPoint


def format_frequency_hz(frequency_hz: int, decimals: int = 6) -> str:
    if frequency_hz >= 1_000_000:
        return f"{frequency_hz / 1_000_000:.{decimals}f} MHz"
    if frequency_hz >= 1_000:
        return f"{frequency_hz / 1_000:.3f} kHz"
    return f"{frequency_hz} Hz"


def format_number(value: float, decimals: int = 3) -> str:
    if math.isnan(value):
        return "não disponível"
    if math.isinf(value):
        return "infinita" if value > 0 else "indefinida"
    return f"{value:.{decimals}f}"


def format_swr(value: float, decimals: int = 2) -> str:
    if math.isinf(value):
        return "infinita"
    if math.isnan(value):
        return "não disponível"
    return f"{value:.{decimals}f}:1"


def format_ohms(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "não disponível"
    return f"{value:.{decimals}f} Ω"


def format_impedance(impedance: complex | None, decimals: int = 2) -> str:
    if impedance is None:
        return "não disponível"
    return f"{impedance.real:.{decimals}f}{impedance.imag:+.{decimals}f}j Ω"


def format_angle(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "não disponível"
    return f"{value:.{decimals}f} graus"


def format_db(value: float, decimals: int = 2) -> str:
    if math.isnan(value):
        return "não disponível"
    if math.isinf(value):
        return "menos infinito dB" if value < 0 else "infinito dB"
    return f"{value:.{decimals}f} dB"


def format_point(point: SweepPoint, z0: float = 50.0, decimals: int = 3) -> str:
    metrics = metrics_for_point(point, z0)
    return format_metrics(metrics, decimals)


def format_metrics(metrics: PointMetrics, decimals: int = 3) -> str:
    parts = [
        format_frequency_hz(metrics.frequency_hz),
        f"ROE {format_swr(metrics.swr)}",
        f"R {format_ohms(metrics.impedance.real if metrics.impedance else None, decimals)}",
        f"X {format_ohms(metrics.impedance.imag if metrics.impedance else None, decimals)}",
        f"|Z| {format_ohms(metrics.z_magnitude, decimals)}",
        f"ângulo de Z {format_angle(metrics.z_angle_deg, decimals)}",
        f"S11 {format_db(metrics.s11_db, decimals)}",
        f"fase de S11 {format_angle(metrics.s11_phase_deg, decimals)}",
        f"perda de retorno {format_db(metrics.return_loss_db, decimals)}",
    ]
    if metrics.impedance is None:
        parts.append("impedância não calculável para este valor de S11")
    return ", ".join(parts)


def format_marker(marker: Marker, measurement: Measurement, decimals: int = 3) -> str:
    from .calculations import interpolate_at_frequency, nearest_point

    if marker.estimated:
        point = interpolate_at_frequency(measurement.points, marker.frequency_hz)
    else:
        point = nearest_point(measurement.points, marker.frequency_hz)
    prefix = f"Marcador {marker.id} {marker.name}"
    if point is None:
        return f"{prefix}: sem dados"
    text = f"{prefix}: {format_point(point, measurement.z0, decimals)}"
    if marker.estimated:
        text += " (estimativa por interpolação)"
    if marker.note:
        text += f" Observação: {marker.note}"
    return text


def format_measurement_summary(
    measurement: Measurement, decimals: int = 3
) -> str:
    lines = [
        "Resumo da medição",
        f"Data e hora: {format_timestamp(measurement.timestamp)}",
        f"Equipamento: {measurement.device.model}",
        f"Firmware: {measurement.device.firmware}",
        f"Faixa: {format_frequency_hz(measurement.config.start_hz)} a "
        f"{format_frequency_hz(measurement.config.stop_hz)}",
        f"Centro: {format_frequency_hz(measurement.config.center_hz)}",
        f"Span: {format_frequency_hz(measurement.config.span_hz)}",
        f"Pontos: {len(measurement.points)}",
        f"Z0: {format_ohms(measurement.z0)}",
    ]
    if measurement.markers:
        lines.append(f"Marcadores: {len(measurement.markers)}")
    if measurement.notes:
        lines.append(f"Observações: {measurement.notes}")
    lines.append(
        "Observação: ROE, impedância e perda de retorno dependem da calibração, "
        "cabos, conectores e montagem do ensaio."
    )
    return "\n".join(lines)


def format_fm_channel(number: int) -> str:
    frequency_hz = fm_channel_frequency_hz(number)
    category = fm_channel_category(number)
    suffix = " (reservado à RadCom)" if category == CATEGORY_RADCOM else ""
    return f"Canal {number}: {format_frequency_hz(frequency_hz)}{suffix}"


def format_timestamp(timestamp: str) -> str:
    try:
        parsed = datetime.fromisoformat(timestamp)
    except ValueError:
        return timestamp
    return parsed.astimezone().strftime("%d/%m/%Y %H:%M:%S")
