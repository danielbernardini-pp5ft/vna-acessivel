import csv

import pytest

from vna_acessivel.application.export_service import (
    ExportError,
    export_csv,
    export_touchstone_s1p,
    export_txt,
)
from vna_acessivel.domain.models import (
    DeviceInfo,
    Marker,
    Measurement,
    SweepConfig,
    SweepPoint,
)


def build_measurement(points=5):
    start = 76_000_000
    stop = 108_000_000
    frequencies = [
        int(start + (stop - start) * index / (points - 1)) for index in range(points)
    ]
    sweep_points = [
        SweepPoint(frequency, complex(0.1 + 0.01 * index, -0.02 * index))
        for index, frequency in enumerate(frequencies)
    ]
    return Measurement(
        config=SweepConfig(start, stop, points),
        points=sweep_points,
        device=DeviceInfo(model="NanoVNA-H4", firmware="1.2.44"),
    )


def test_export_csv_header_and_rows(tmp_path):
    path = tmp_path / "medicao.csv"
    export_csv(path, build_measurement())
    text = path.read_text(encoding="utf-8")
    rows = list(csv.reader(text.splitlines(), delimiter=";"))
    assert rows[0][0] == "Frequencia_Hz"
    assert len(rows) == 6
    assert int(rows[1][0]) == 76_000_000
    assert float(rows[1][3]) < 0


def test_export_txt_contains_summary_analysis_and_markers(tmp_path):
    measurement = build_measurement()
    measurement.markers.append(Marker(1, "Teste", 92_000_000))
    path = tmp_path / "medicao.txt"
    export_txt(path, measurement, swr_limit=2.0, target_frequency_hz=92_000_000)
    text = path.read_text(encoding="utf-8")
    assert "Resumo da medição" in text
    assert "Análise de antena" in text
    assert "Pontos medidos" in text
    assert "Marcadores" in text
    assert "Teste" in text


def test_export_touchstone_s1p(tmp_path):
    measurement = build_measurement()
    path = tmp_path / "medicao.s1p"
    export_touchstone_s1p(path, measurement)
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    header_index = next(
        index for index, line in enumerate(lines) if line.startswith("# Hz S RI R 50")
    )
    assert header_index >= 1
    assert any("NanoVNA-H4" in line for line in lines[:header_index])
    assert len(lines) == header_index + 1 + len(measurement.points)
    first = lines[header_index + 1].split()
    assert int(first[0]) == 76_000_000
    assert len(first) == 3


def test_export_csv_failure_raises(tmp_path):
    target = tmp_path / "pasta_inexistente" / "medicao.csv"
    with pytest.raises(ExportError):
        export_csv(target, build_measurement())
