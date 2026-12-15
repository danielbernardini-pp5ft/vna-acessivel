import math

import pytest

from vna_acessivel.domain.calculations import (
    impedance_from_gamma,
    interpolate_at_frequency,
    interpolate_points,
    metrics_for_point,
    min_swr_point,
    nearest_point,
    return_loss_db,
    s11_db,
    swr_from_gamma,
    swr_regions,
)
from vna_acessivel.domain.models import SweepPoint


def test_swr_of_zero_reflection_is_one():
    assert swr_from_gamma(0j) == pytest.approx(1.0)


def test_swr_of_one_third_reflection_is_two():
    assert swr_from_gamma(complex(1 / 3, 0)) == pytest.approx(2.0)


def test_swr_at_unit_magnitude_is_infinite():
    assert math.isinf(swr_from_gamma(1 + 0j))


def test_swr_above_unit_magnitude_is_infinite():
    assert math.isinf(swr_from_gamma(1.5 + 0j))


def test_impedance_positive_and_negative_reflection():
    assert impedance_from_gamma(complex(1 / 3, 0)) == pytest.approx(complex(100, 0))
    assert impedance_from_gamma(complex(-1 / 3, 0)) == pytest.approx(complex(25, 0))


def test_impedance_of_ideal_open_is_not_available():
    assert impedance_from_gamma(1 + 0j) is None


def test_return_loss_and_s11_db():
    assert return_loss_db(0.1 + 0j) == pytest.approx(20.0)
    assert s11_db(0.1 + 0j) == pytest.approx(-20.0)
    assert math.isinf(return_loss_db(0j))
    assert s11_db(0j) == -math.inf


def test_metrics_for_point_contains_derived_values():
    point = SweepPoint(100_000_000, complex(1 / 3, 0))
    metrics = metrics_for_point(point, 50.0)
    assert metrics.swr == pytest.approx(2.0)
    assert metrics.impedance == pytest.approx(complex(100, 0))
    assert metrics.z_magnitude == pytest.approx(100.0)
    assert metrics.z_angle_deg == pytest.approx(0.0)
    assert metrics.s11_phase_deg == pytest.approx(0.0)
    assert metrics.return_loss_db == pytest.approx(9.542425, rel=1e-5)


def test_metrics_phase_of_purely_imaginary_reflection():
    point = SweepPoint(100_000_000, complex(0.0, 0.1))
    metrics = metrics_for_point(point)
    assert metrics.s11_phase_deg == pytest.approx(90.0)


def test_nearest_point():
    points = [
        SweepPoint(100_000_000, 0j),
        SweepPoint(101_000_000, 0.1 + 0j),
        SweepPoint(102_000_000, 0.2 + 0j),
    ]
    assert nearest_point(points, 101_400_000).frequency_hz == 101_000_000
    assert nearest_point(points, 101_600_000).frequency_hz == 102_000_000
    assert nearest_point([], 100) is None


def test_interpolation_between_points():
    first = SweepPoint(100_000_000, 0j)
    second = SweepPoint(102_000_000, complex(0.2, 0.2))
    middle = interpolate_points(first, second, 101_000_000)
    assert middle.frequency_hz == 101_000_000
    assert middle.s11 == pytest.approx(complex(0.1, 0.1))
    assert interpolate_at_frequency([second, first], 101_000_000).s11 == pytest.approx(
        complex(0.1, 0.1)
    )


def test_interpolation_clamps_to_measured_edges():
    points = [SweepPoint(100_000_000, 0j), SweepPoint(102_000_000, 0.2 + 0j)]
    assert interpolate_at_frequency(points, 90_000_000).frequency_hz == 100_000_000
    assert interpolate_at_frequency(points, 110_000_000).frequency_hz == 102_000_000


def test_min_swr_point():
    points = [
        SweepPoint(100_000_000, 0.5 + 0j),
        SweepPoint(101_000_000, 0.05 + 0j),
        SweepPoint(102_000_000, 0.2 + 0j),
    ]
    point, swr = min_swr_point(points)
    assert point.frequency_hz == 101_000_000
    assert swr == pytest.approx(swr_from_gamma(0.05 + 0j))
    assert min_swr_point([]) is None


def test_swr_regions_finds_contiguous_regions():
    points = [
        SweepPoint(100_000_000, 0j),
        SweepPoint(101_000_000, 0.1 + 0j),
        SweepPoint(102_000_000, 0.4 + 0j),
        SweepPoint(103_000_000, 0.1 + 0j),
        SweepPoint(104_000_000, 0.5 + 0j),
    ]
    regions = swr_regions(points, 2.0)
    assert len(regions) == 2
    assert regions[0].start_hz == 100_000_000
    assert regions[0].end_hz == 101_000_000
    assert regions[0].width_hz == 1_000_000
    assert regions[1].start_hz == 103_000_000
    assert regions[1].end_hz == 103_000_000
    assert regions[1].width_hz == 0


def test_swr_regions_without_matches_is_empty():
    points = [SweepPoint(100_000_000, 0.8 + 0j), SweepPoint(101_000_000, 0.9 + 0j)]
    assert swr_regions(points, 1.5) == []


def test_swr_regions_requires_limit_above_one():
    points = [SweepPoint(100_000_000, 0j)]
    with pytest.raises(ValueError):
        from vna_acessivel.application.analysis import analyze
        from vna_acessivel.domain.models import Measurement, SweepConfig

        analyze(
            Measurement(SweepConfig(100_000_000, 101_000_000, 2), points),
            swr_limit=1.0,
        )
