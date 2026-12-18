from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .models import SweepPoint


@dataclass(frozen=True)
class PointMetrics:
    frequency_hz: int
    gamma: complex
    s11_db: float
    swr: float
    impedance: complex | None
    z_magnitude: float | None
    z_angle_deg: float | None
    return_loss_db: float
    s11_phase_deg: float = 0.0


@dataclass(frozen=True)
class SwrRegion:
    start_hz: int
    end_hz: int
    width_hz: int
    min_swr: float
    min_frequency_hz: int


@dataclass(frozen=True)
class SwrMaximum:
    swr: float
    frequency_hz: int


def swr_from_gamma(gamma: complex) -> float:
    magnitude = abs(gamma)
    if not math.isfinite(magnitude) or magnitude >= 1.0:
        return math.inf
    return (1.0 + magnitude) / (1.0 - magnitude)


def impedance_from_gamma(gamma: complex, z0: float = 50.0) -> complex | None:
    denominator = 1.0 - gamma
    if abs(denominator) < 1e-15:
        return None
    return z0 * (1.0 + gamma) / denominator


def s11_db(gamma: complex) -> float:
    magnitude = abs(gamma)
    if magnitude == 0.0:
        return -math.inf
    if not math.isfinite(magnitude):
        return math.inf
    return 20.0 * math.log10(magnitude)


def return_loss_db(gamma: complex) -> float:
    magnitude = abs(gamma)
    if magnitude == 0.0:
        return math.inf
    if not math.isfinite(magnitude):
        return -math.inf
    return -20.0 * math.log10(magnitude)


def metrics_for_point(point: SweepPoint, z0: float = 50.0) -> PointMetrics:
    impedance = impedance_from_gamma(point.s11, z0)
    if impedance is None:
        magnitude = None
        angle = None
    else:
        magnitude = abs(impedance)
        angle = math.degrees(math.atan2(impedance.imag, impedance.real))
    return PointMetrics(
        frequency_hz=point.frequency_hz,
        gamma=point.s11,
        s11_db=s11_db(point.s11),
        swr=swr_from_gamma(point.s11),
        impedance=impedance,
        z_magnitude=magnitude,
        z_angle_deg=angle,
        return_loss_db=return_loss_db(point.s11),
        s11_phase_deg=math.degrees(math.atan2(point.s11.imag, point.s11.real)),
    )


def sort_points(points: list[SweepPoint]) -> list[SweepPoint]:
    return sorted(points, key=lambda p: p.frequency_hz)


def nearest_point(points: list[SweepPoint], frequency_hz: int) -> SweepPoint | None:
    if not points:
        return None
    return min(points, key=lambda p: abs(p.frequency_hz - frequency_hz))


def interpolate_points(
    first: SweepPoint, second: SweepPoint, frequency_hz: int
) -> SweepPoint:
    if first.frequency_hz == second.frequency_hz:
        return first
    ratio = (frequency_hz - first.frequency_hz) / (
        second.frequency_hz - first.frequency_hz
    )
    s11 = first.s11 + ratio * (second.s11 - first.s11)
    if first.s21 is None or second.s21 is None:
        s21 = None
    else:
        s21 = first.s21 + ratio * (second.s21 - first.s21)
    return SweepPoint(frequency_hz=frequency_hz, s11=s11, s21=s21)


def interpolate_at_frequency(
    points: list[SweepPoint], frequency_hz: int
) -> SweepPoint | None:
    ordered = sort_points(points)
    if not ordered:
        return None
    if frequency_hz <= ordered[0].frequency_hz:
        return ordered[0]
    if frequency_hz >= ordered[-1].frequency_hz:
        return ordered[-1]
    for first, second in zip(ordered, ordered[1:]):
        if first.frequency_hz <= frequency_hz <= second.frequency_hz:
            return interpolate_points(first, second, frequency_hz)
    return None


def min_swr_point(
    points: list[SweepPoint],
) -> tuple[SweepPoint, float] | None:
    if not points:
        return None
    best_point = min(points, key=lambda p: swr_from_gamma(p.s11))
    return best_point, swr_from_gamma(best_point.s11)


def swr_regions(
    points: list[SweepPoint], limit: float
) -> list[SwrRegion]:
    ordered = sort_points(points)
    regions: list[SwrRegion] = []
    current: list[tuple[int, float]] = []

    def close_region() -> None:
        if not current:
            return
        start_hz = current[0][0]
        end_hz = current[-1][0]
        best_freq, best_swr = min(current, key=lambda item: item[1])
        regions.append(
            SwrRegion(
                start_hz=start_hz,
                end_hz=end_hz,
                width_hz=end_hz - start_hz,
                min_swr=best_swr,
                min_frequency_hz=best_freq,
            )
        )
        current.clear()

    for point in ordered:
        value = swr_from_gamma(point.s11)
        if value <= limit:
            current.append((point.frequency_hz, value))
        else:
            close_region()
    close_region()
    return regions


def max_swr_point(points: list[SweepPoint]) -> SwrMaximum | None:
    """Pior ROE da lista, usada para conferir a calibração com carga de 50 Ω."""
    if not points:
        return None
    worst: SwrMaximum | None = None
    for point in points:
        raw = swr_from_gamma(point.s11)
        swr = math.inf if math.isnan(raw) else raw
        if worst is None or swr > worst.swr:
            worst = SwrMaximum(swr=swr, frequency_hz=point.frequency_hz)
    return worst


def s21_db(s21: complex) -> float:
    magnitude = abs(s21)
    if magnitude == 0.0:
        return -math.inf
    if not math.isfinite(magnitude):
        return math.inf
    return 20.0 * math.log10(magnitude)


def s21_phase_rad(s21: complex) -> float:
    return math.atan2(s21.imag, s21.real)


def s21_phase_deg(s21: complex) -> float:
    return math.degrees(s21_phase_rad(s21))


def wrap_phase_radians(delta: float) -> float:
    if not math.isfinite(delta):
        return delta
    two_pi = 2.0 * math.pi
    value = delta
    while value > math.pi:
        value -= two_pi
    while value < -math.pi:
        value += two_pi
    return value


def group_delay_seconds_at_point(
    points: list[SweepPoint], index: int
) -> float | None:
    """Atraso de grupo em segundos no ponto de índice informado.

    Usa diferença central quando há vizinhos e diferença simples nas bordas.
    Só é calculável quando os pontos têm S21.
    """
    ordered = sort_points(points)
    if index < 0 or index >= len(ordered):
        return None
    if ordered[index].s21 is None:
        return None
    prev_point = ordered[index - 1] if index > 0 else None
    next_point = ordered[index + 1] if index + 1 < len(ordered) else None
    if prev_point is not None and prev_point.s21 is None:
        prev_point = None
    if next_point is not None and next_point.s21 is None:
        next_point = None
    if prev_point is not None and next_point is not None:
        first, second = prev_point, next_point
    elif next_point is not None:
        first, second = ordered[index], next_point
    elif prev_point is not None:
        first, second = prev_point, ordered[index]
    else:
        return None
    assert first.s21 is not None and second.s21 is not None
    delta_frequency = second.frequency_hz - first.frequency_hz
    if delta_frequency <= 0:
        return None
    delta_phase = wrap_phase_radians(
        s21_phase_rad(second.s21) - s21_phase_rad(first.s21)
    )
    return -delta_phase / (2.0 * math.pi * delta_frequency)


def group_delay_seconds_at_frequency(
    points: list[SweepPoint], frequency_hz: int
) -> float | None:
    """Atraso de grupo em segundos na frequência informada, interpolando vizinhos."""
    ordered = [point for point in sort_points(points) if point.s21 is not None]
    if len(ordered) < 2:
        return None
    for index, point in enumerate(ordered):
        if point.frequency_hz == frequency_hz:
            return group_delay_seconds_at_point(ordered, index)
    for first, second in zip(ordered, ordered[1:]):
        if first.frequency_hz <= frequency_hz <= second.frequency_hz:
            assert first.s21 is not None and second.s21 is not None
            delta_frequency = second.frequency_hz - first.frequency_hz
            if delta_frequency <= 0:
                return None
            delta_phase = wrap_phase_radians(
                s21_phase_rad(second.s21) - s21_phase_rad(first.s21)
            )
            return -delta_phase / (2.0 * math.pi * delta_frequency)
    return None


def zero_reactance_frequency_hz(
    points: list[SweepPoint],
    z0: float = 50.0,
    near_frequency_hz: int | None = None,
) -> int | None:
    """Frequência interpolada em que X cruza zero, mais próxima da referência."""
    ordered = sort_points(points)
    if not ordered:
        return None
    reference = near_frequency_hz
    best: int | None = None
    best_distance = math.inf

    def consider(frequency: float) -> None:
        nonlocal best, best_distance
        rounded = int(round(frequency))
        distance = abs(rounded - (reference if reference is not None else rounded))
        if distance < best_distance:
            best_distance = distance
            best = rounded

    values: list[tuple[int, float | None]] = []
    for point in ordered:
        impedance = impedance_from_gamma(point.s11, z0)
        x_value = impedance.imag if impedance is not None else None
        values.append((point.frequency_hz, x_value))
    for frequency, x_value in values:
        if x_value is not None and x_value == 0.0:
            consider(frequency)
    for (first_freq, first_x), (second_freq, second_x) in zip(
        values, values[1:]
    ):
        if first_x is None or second_x is None:
            continue
        if first_x == 0.0 or second_x == 0.0:
            continue
        if (first_x < 0.0 < second_x) or (second_x < 0.0 < first_x):
            ratio = first_x / (first_x - second_x)
            frequency = first_freq + (second_freq - first_freq) * ratio
            consider(frequency)
    return best


def parse_battery_millivolts(response: str) -> int | None:
    """Extrai a tensão da bateria em mV da resposta do comando vbat."""
    text = response.strip()
    if not text:
        return None
    lower = text.lower()
    if any(
        token in lower
        for token in ("not recognised", "not recognized", "unknown", "error", "usage")
    ):
        return None
    match = re.search(r"(-?[0-9]+(?:[.,][0-9]+)?)", text)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", "."))
    except ValueError:
        return None
    if "mv" in lower:
        return int(round(value))
    if value > 100.0:
        return int(round(value))
    if 1.0 <= value <= 10.0:
        return int(round(value * 1000.0))
    return None


def battery_percent_estimate(voltage_mv: int) -> int | None:
    """Estimativa de carga Li-ion de célula única (3300 mV a 4200 mV)."""
    if voltage_mv <= 0:
        return None
    percent = (voltage_mv - 3300.0) / (4200.0 - 3300.0) * 100.0
    return int(max(0, min(100, round(percent))))
