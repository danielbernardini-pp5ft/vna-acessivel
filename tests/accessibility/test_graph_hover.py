import wx
import pytest

from vna_acessivel.domain.calculations import (
    group_delay_seconds_at_point,
    swr_from_gamma,
)
from vna_acessivel.domain.models import (
    DeviceInfo,
    Measurement,
    SweepConfig,
    SweepPoint,
)
from vna_acessivel.domain.results_accessibility import build_results_view
from vna_acessivel.ui.main_frame import MainFrame


@pytest.fixture(scope="module")
def wx_app():
    app = wx.App(False)
    yield app
    app.Destroy()


@pytest.fixture
def frame(wx_app, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    window = MainFrame()
    yield window
    window._closing = True
    window.controller.disconnect()
    window.Destroy()
    wx.Yield()


class FakeMouseEvent:
    def __init__(self, x, y):
        self._x = x
        self._y = y
        self.skipped = False

    def GetPosition(self):
        return wx.Point(self._x, self._y)

    def Skip(self):
        self.skipped = True


def enable_graph(frame, **overrides):
    settings = frame.settings
    values = {
        "decimals": settings.decimal_places,
        "z0": settings.z0,
        "font_size": settings.font_size,
        "announce_level": settings.announce_level,
        "font_color": settings.font_color,
        "auto_contrast": settings.auto_contrast,
        "show_analysis_graph": True,
        "send_diagnostics": settings.send_diagnostics,
        "displayed_result_fields": settings.displayed_result_fields,
    }
    values.update(overrides)
    frame.apply_settings(**values)
    return frame.antenna_panel.graph


def build_measurement(with_s21=True):
    return Measurement(
        config=SweepConfig(100_000_000, 101_000_000, 2),
        points=[
            SweepPoint(
                100_000_000,
                complex(0.2, -0.1),
                complex(0.5, 0.2) if with_s21 else None,
            ),
            SweepPoint(
                101_000_000,
                complex(0.1, 0.05),
                complex(0.6, -0.1) if with_s21 else None,
            ),
        ],
        device=DeviceInfo(model="NanoVNA-H4", firmware="1.2.44"),
        z0=50.0,
    )


def test_graph_hover_shows_all_selected_parameters_from_measurement(frame):
    measurement = build_measurement(with_s21=True)
    frame.set_measurement(measurement)
    graph = enable_graph(
        frame, decimals=3, displayed_result_fields=None
    )
    point = measurement.points[0]
    delay = group_delay_seconds_at_point(measurement.points, 0)
    lines = graph.hover_lines_for_point(point, delay)
    assert [line.split(":", 1)[0] for line in lines] == [
        "Frequência",
        "ROE",
        "Resistência",
        "Reatância",
        "Módulo da impedância",
        "Ângulo da impedância",
        "S11",
        "Fase de S11",
        "Perda de retorno",
        "S21",
        "Módulo de S21",
        "Fase de S21",
        "Atraso de grupo",
    ]
    expected = build_results_view(
        point,
        measurement.z0,
        3,
        delay,
        None,
    )
    expected_items = {
        item.key: item
        for category in expected.categories
        for item in category.items
    }
    for line in lines:
        label, rest = line.split(": ", 1)
        item = next(
            value for value in expected_items.values() if value.label == label
        )
        assert item.value in rest
    frequency_line = lines[0]
    assert "100 MHz" in frequency_line
    assert lines[1].startswith("ROE: ")
    assert lines[1].endswith(" para 1.")
    assert "ohms." in lines[2]
    assert "decibéis." in lines[6]
    assert all(not line.endswith("não disponível.") for line in lines)


def test_graph_hover_respects_selected_fields_and_omits_unavailable_s21(frame):
    measurement = build_measurement(with_s21=True)
    frame.set_measurement(measurement)
    selected = (
        "frequency",
        "swr",
        "resistance",
        "z_magnitude",
        "s11_db",
    )
    graph = enable_graph(frame, displayed_result_fields=selected)
    lines = graph.hover_lines_for_point(measurement.points[0])
    assert [line.split(":", 1)[0] for line in lines] == [
        "Frequência",
        "ROE",
        "Resistência",
        "Módulo da impedância",
        "S11",
    ]
    assert "Reatância" not in "\n".join(lines)
    assert "S21" not in "\n".join(lines)
    assert "100 MHz" in lines[0]

    no_s21 = build_measurement(with_s21=False)
    frame.set_measurement(no_s21)
    graph = enable_graph(
        frame,
        displayed_result_fields=("frequency", "s21_db", "s21_magnitude"),
    )
    lines = graph.hover_lines_for_point(no_s21.points[0])
    assert [line.split(":", 1)[0] for line in lines] == ["Frequência"]
    assert "S21" not in "\n".join(lines)
    assert "não disponível" not in "\n".join(lines)


def test_graph_mouse_motion_selects_nearest_point_and_clears_outside(
    frame, monkeypatch
):
    measurement = build_measurement(with_s21=True)
    frame.set_measurement(measurement)
    graph = enable_graph(
        frame, displayed_result_fields=("frequency", "swr")
    )
    monkeypatch.setattr(graph, "Refresh", lambda: None)
    points = measurement.points
    values = [swr_from_gamma(point.s11) for point in points]
    delays = [
        group_delay_seconds_at_point(points, index)
        for index in range(len(points))
    ]
    graph._plot_snapshot = {
        "points": points,
        "values": values,
        "group_delays": delays,
        "screen_points": [(100, 100), (200, 80)],
        "xs": [100, 200],
        "plot": (50, 20, 300, 200),
    }
    graph._on_motion(FakeMouseEvent(190, 100))
    assert graph._hover_index == 1
    assert graph.hover_text.splitlines()[0] == "Frequência: 101 MHz."
    assert graph.hover_text.splitlines()[1].startswith("ROE: ")
    graph._on_motion(FakeMouseEvent(110, 100))
    assert graph._hover_index == 0
    assert graph.hover_text.splitlines()[0] == "Frequência: 100 MHz."
    graph._on_motion(FakeMouseEvent(40, 100))
    assert graph._hover_index is None
    assert graph.hover_text == ""
    graph._on_motion(FakeMouseEvent(110, 100))
    assert graph._hover_index == 0
    graph._on_leave_window(FakeMouseEvent(0, 0))
    assert graph._hover_index is None
    assert graph.hover_text == ""


def test_graph_set_data_resets_hover(frame):
    graph = enable_graph(frame)
    graph._hover_index = 0
    graph.hover_text = "texto antigo"
    graph.set_data(None)
    assert graph._hover_index is None
    assert graph.hover_text == ""
