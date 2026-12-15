from vna_acessivel.domain.formatting import (
    format_angle,
    format_db,
    format_frequency_hz,
    format_measurement_summary,
    format_metrics,
    format_swr,
)
from vna_acessivel.domain.calculations import metrics_for_point
from vna_acessivel.domain.models import (
    DeviceInfo,
    Measurement,
    SweepConfig,
    SweepPoint,
)


def test_format_db_handles_edge_values():
    assert format_db(float("nan")) == "não disponível"
    assert format_db(float("-inf")) == "menos infinito dB"
    assert format_db(float("inf")) == "infinito dB"


def test_format_angle_uses_explicit_unit():
    assert format_angle(12.345, 2) == "12.35 graus"


def test_format_swr_and_frequency_units():
    assert format_swr(2.0) == "2.00:1"
    assert format_frequency_hz(50_000) == "50.000 kHz"
    assert format_frequency_hz(100_000_000) == "100.000000 MHz"


def test_format_metrics_includes_phase_and_angles():
    point = SweepPoint(100_000_000, complex(0.1, 0.1), complex(0.0, 0.0))
    text = format_metrics(metrics_for_point(point, 50.0))
    assert "ângulo de Z" in text
    assert "fase de S11" in text
    assert "graus" in text


def test_measurement_summary_has_date_and_interpretation_note():
    measurement = Measurement(
        config=SweepConfig(76_000_000, 108_000_000, 2),
        points=[
            SweepPoint(76_000_000, 0.1 + 0j),
            SweepPoint(108_000_000, 0.2 + 0j),
        ],
        timestamp="2026-12-09T12:00:00+00:00",
        device=DeviceInfo(model="NanoVNA-H4", firmware="1.2.44"),
    )
    text = format_measurement_summary(measurement)
    assert "Data e hora:" in text
    assert "/" in text
    assert "dependem da calibração" in text
