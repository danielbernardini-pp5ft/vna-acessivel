from __future__ import annotations

import math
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
