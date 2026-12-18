import math

import pytest

from vna_acessivel.application.analysis import analyze, format_analysis
from vna_acessivel.devices.transports import synthetic_s11
from vna_acessivel.domain.calculations import (
    group_delay_seconds_at_frequency,
    group_delay_seconds_at_point,
    max_swr_point,
    s21_db,
    wrap_phase_radians,
    zero_reactance_frequency_hz,
)
from vna_acessivel.domain.formatting import (
    format_group_delay,
    format_marker,
    format_measurement_summary,
    format_point,
    format_q,
)
from vna_acessivel.domain.models import (
    DeviceInfo,
    Marker,
    Measurement,
    SweepConfig,
    SweepPoint,
)


def impedance_point(frequency_hz, resistance, reactance):
    impedance = complex(resistance, reactance)
    gamma = (impedance - 50.0) / (impedance + 50.0)
    return SweepPoint(frequency_hz, gamma)


def s21_point(frequency_hz, magnitude, phase_rad=0.0, s11=0.1):
    return SweepPoint(
        frequency_hz,
        complex(s11, 0.0),
        complex(magnitude * math.cos(phase_rad), magnitude * math.sin(phase_rad)),
    )


def test_group_delay_central_and_edges_with_constant_delay():
    tau = 10e-9
    points = [
        s21_point(frequency, 1.0, -2.0 * math.pi * frequency * tau)
        for frequency in (100_000_000, 101_000_000, 102_000_000)
    ]
    assert group_delay_seconds_at_point(points, 0) == pytest.approx(tau, rel=1e-5)
    assert group_delay_seconds_at_point(points, 1) == pytest.approx(tau, rel=1e-5)
    assert group_delay_seconds_at_point(points, 2) == pytest.approx(tau, rel=1e-5)
    assert group_delay_seconds_at_frequency(points, 100_500_000) == pytest.approx(
        tau, rel=1e-5
    )


def test_group_delay_requires_s21_and_two_points():
    points = [
        SweepPoint(100_000_000, 0.1 + 0j),
        SweepPoint(101_000_000, 0.1 + 0j),
    ]
    assert group_delay_seconds_at_point(points, 0) is None
    assert group_delay_seconds_at_frequency(points, 100_000_000) is None
    single = [s21_point(100_000_000, 1.0)]
    assert group_delay_seconds_at_point(single, 0) is None


def test_group_delay_wraps_phase_between_plus_and_minus_pi():
    assert wrap_phase_radians(0.5) == pytest.approx(0.5)
    assert wrap_phase_radians(2.0 * math.pi - 0.5) == pytest.approx(-0.5)
    assert wrap_phase_radians(-2.0 * math.pi + 0.5) == pytest.approx(0.5)
    first = s21_point(100_000_000, 1.0, math.radians(170.0))
    second = s21_point(101_000_000, 1.0, math.radians(-170.0))
    delay = group_delay_seconds_at_point([first, second], 0)
    # Delta de fase corrigido = +20 graus; atraso = -delta / (2*pi*df)
    expected = -math.radians(20.0) / (2.0 * math.pi * 1_000_000)
    assert delay == pytest.approx(expected, rel=1e-6)


def test_zero_reactance_interpolates_and_selects_nearest_to_resonance():
    points = [
        impedance_point(100_000_000, 50.0, -10.0),
        impedance_point(102_000_000, 50.0, 10.0),
        impedance_point(104_000_000, 50.0, -10.0),
        impedance_point(106_000_000, 50.0, 10.0),
    ]
    assert zero_reactance_frequency_hz(points, 50.0, 100_000_000) == pytest.approx(
        101_000_000
    )
    assert zero_reactance_frequency_hz(points, 50.0, 106_000_000) == pytest.approx(
        105_000_000
    )
    assert zero_reactance_frequency_hz([], 50.0, 100_000_000) is None


def test_max_swr_point_returns_worst_match():
    points = [
        SweepPoint(100_000_000, 0.0 + 0j),
        SweepPoint(101_000_000, 0.5 + 0j),
        SweepPoint(102_000_000, 0.2 + 0j),
    ]
    worst = max_swr_point(points)
    assert worst is not None
    assert worst.frequency_hz == 101_000_000
    assert worst.swr == pytest.approx(3.0)
    assert max_swr_point([]) is None


def synthetic_measurement(points=101):
    start, stop = 76_000_000, 108_000_000
    step = (stop - start) / (points - 1)
    sweep_points = []
    for index in range(points):
        frequency = int(round(start + step * index))
        sweep_points.append(SweepPoint(frequency, synthetic_s11(frequency)))
    return Measurement(
        config=SweepConfig(start, stop, points),
        points=sweep_points,
        device=DeviceInfo(model="NanoVNA-H4", firmware="sim"),
    )


def test_analysis_advanced_fields_and_text():
    result = analyze(synthetic_measurement(), 100_000_000, 2.0)
    assert result.bandwidth_hz is not None and result.bandwidth_hz > 0
    assert result.band_start_hz is not None
    assert result.band_end_hz == result.band_start_hz + result.bandwidth_hz
    assert result.q_factor == pytest.approx(
        result.min_frequency_hz / result.bandwidth_hz
    )
    assert result.zero_reactance_frequency_hz is not None
    assert result.s21_peak_frequency_hz is None
    text = format_analysis(result)
    assert "Métricas automáticas" in text
    assert "Largura de banda automática" in text
    assert "Fator Q estimado" in text
    assert "Frequência com X = 0" in text
    assert "S21: não disponível" in text
    assert "2 portas" in text


def test_bandwidth_warning_when_region_touches_sweep_edges():
    points = [
        SweepPoint(100_000_000, 0.1 + 0j),
        SweepPoint(101_000_000, 0.1 + 0j),
        SweepPoint(102_000_000, 0.1 + 0j),
    ]
    measurement = Measurement(
        config=SweepConfig(100_000_000, 102_000_000, 3), points=points
    )
    result = analyze(measurement, swr_limit=2.0)
    assert result.bandwidth_hz == 2_000_000
    assert result.bandwidth_limited_by_sweep
    text = format_analysis(result)
    assert "atingiu o limite da varredura" in text


def test_s21_peak_and_minus_3db_bandwidth_and_q():
    frequencies = [100_000_000 + index * 1_000_000 for index in range(7)]
    magnitudes = [0.5, 0.6, 0.8, 1.0, 0.8, 0.6, 0.5]
    points = [
        s21_point(frequency, magnitude, s11=0.1)
        for frequency, magnitude in zip(frequencies, magnitudes)
    ]
    measurement = Measurement(
        config=SweepConfig(frequencies[0], frequencies[-1], len(frequencies)),
        points=points,
    )
    result = analyze(measurement, swr_limit=2.0)
    assert result.s21_peak_frequency_hz == 103_000_000
    assert result.s21_peak_db == pytest.approx(0.0, abs=1e-6)
    assert result.s21_bandwidth_3db_hz == 2_000_000
    assert result.s21_q_factor == pytest.approx(103_000_000 / 2_000_000)
    assert not result.s21_bandwidth_limited_by_sweep
    text = format_analysis(result)
    assert "pico de ganho" in text
    assert "Largura de banda de -3 dB do S21" in text
    assert "fator Q estimado do S21" in text
    assert "THRU + ISOLN" in text


def test_s21_bandwidth_warning_when_touching_sweep_edges():
    points = [
        s21_point(100_000_000, 1.0, s11=0.1),
        s21_point(101_000_000, 0.9, s11=0.1),
    ]
    measurement = Measurement(
        config=SweepConfig(100_000_000, 101_000_000, 2), points=points
    )
    result = analyze(measurement, swr_limit=2.0)
    assert result.s21_peak_frequency_hz == 100_000_000
    assert result.s21_bandwidth_3db_hz == 1_000_000
    assert result.s21_bandwidth_limited_by_sweep
    text = format_analysis(result)
    assert "largura de banda de -3 dB do S21 atingiu o limite da varredura" in text


def test_format_group_delay_q_battery_and_s21_point():
    assert format_group_delay(None) == "não disponível"
    assert format_group_delay(10e-9, 3) == "10.000 ns"
    assert format_group_delay(1.5e-6, 3) == "1.500 µs"
    assert format_group_delay(2.0e-3, 3) == "2.000 ms"
    assert format_q(None) == "não disponível"
    assert format_q(12.345, 2) == "12.35"
    point = s21_point(100_000_000, 0.98, math.radians(-45.0), s11=0.1)
    text = format_point(point, 50.0, 3, 10e-9)
    assert "S21" in text
    assert "|S21|" in text
    assert "fase de S21" in text
    assert "atraso de grupo 10.000 ns" in text


def test_marker_and_summary_include_s21_group_delay_note():
    points = [
        s21_point(100_000_000, 1.0, 0.0, s11=0.1),
        s21_point(101_000_000, 1.0, -0.062831853, s11=0.1),
        s21_point(102_000_000, 1.0, -0.125663706, s11=0.1),
    ]
    measurement = Measurement(
        config=SweepConfig(100_000_000, 102_000_000, 3),
        points=points,
        device=DeviceInfo(model="NanoVNA-H4", firmware="1.2.44"),
    )
    marker = Marker(1, "Teste", 101_000_000)
    text = format_marker(marker, measurement, 3)
    assert "S21" in text
    assert "atraso de grupo" in text
    summary = format_measurement_summary(measurement)
    assert "S21 presente" in summary
    assert "2 portas" in summary
    assert s21_db(complex(1.0, 0.0)) == pytest.approx(0.0)
