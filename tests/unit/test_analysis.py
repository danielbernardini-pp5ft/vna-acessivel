import pytest

from vna_acessivel.application.analysis import (
    analyze,
    compare,
    format_analysis,
    format_comparison,
)
from vna_acessivel.devices.transports import synthetic_s11
from vna_acessivel.domain.models import (
    DeviceInfo,
    Measurement,
    SweepConfig,
    SweepPoint,
)


def synthetic_measurement(start=76_000_000, stop=108_000_000, points=101):
    step = (stop - start) / (points - 1)
    sweep_points = [
        SweepPoint(
            int(round(start + step * index)),
            synthetic_s11(int(round(start + step * index))),
        )
        for index in range(points)
    ]
    return Measurement(
        config=SweepConfig(start, stop, points),
        points=sweep_points,
        device=DeviceInfo(model="NanoVNA-H4", firmware="sim"),
    )


def test_analyze_finds_resonance_and_target():
    measurement = synthetic_measurement()
    result = analyze(measurement, target_frequency_hz=100_000_000, swr_limit=2.0)
    assert abs(result.min_frequency_hz - 100_000_000) < 2_000_000
    assert result.min_swr < 1.2
    assert result.min_impedance is not None
    assert result.target_point is not None
    assert result.target_swr is not None
    assert result.target_distance_hz is not None
    assert result.regions
    assert result.regions[0].width_hz > 0


def test_analysis_text_mentions_limit_and_resonance():
    measurement = synthetic_measurement()
    text = format_analysis(analyze(measurement, 100_000_000, 2.0))
    assert "Análise de antena" in text
    assert "Limite de ROE adotado" in text
    assert "Menor ROE" in text
    assert "Regiões contínuas" in text
    assert "não necessariamente a ressonância física global" in text


def test_analysis_without_regions_reports_none():
    measurement = synthetic_measurement()
    text = format_analysis(analyze(measurement, swr_limit=1.0 + 1e-9))
    assert "Nenhuma região contínua" in text


def test_analysis_rejects_invalid_limit():
    measurement = synthetic_measurement()
    with pytest.raises(ValueError):
        analyze(measurement, swr_limit=1.0)


def test_compare_measurements():
    first = synthetic_measurement()
    second = synthetic_measurement()
    second.points = [
        SweepPoint(point.frequency_hz, point.s11 * 0.9, point.s21)
        for point in second.points
    ]
    result = compare(first, second, 100_000_000, 2.0)
    assert result.min_swr_delta <= 0
    assert result.min_frequency_delta_hz == 0
    assert result.target_swr_delta is not None
    assert result.first_bandwidth_hz >= 0
    assert result.second_bandwidth_hz >= 0
    assert result.bandwidth_delta_hz == (
        result.second_bandwidth_hz - result.first_bandwidth_hz
    )
    text = format_comparison(result)
    assert "Comparação de medições" in text
    assert "Variação do menor ROE" in text
    assert "Largura de banda" in text
