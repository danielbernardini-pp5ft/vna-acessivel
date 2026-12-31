import wx
import pytest

from vna_acessivel.domain.models import SweepConfig
from vna_acessivel.ui.analysis_graph import (
    AnalysisGraphPanel,
    resolve_graph_style,
)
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


def populate_simulated(frame):
    frame.controller.connect_simulated()
    measurement = frame.controller.scan(
        SweepConfig(76_000_000, 108_000_000, 21)
    )
    frame.set_measurement(measurement)
    return measurement


def all_descendants(window):
    children = []
    for child in window.GetChildren():
        children.append(child)
        children.extend(all_descendants(child))
    return children


def test_graphs_are_disabled_by_default_and_not_created(frame):
    panel = frame.antenna_panel
    assert frame.settings.show_analysis_graph is False
    assert frame.settings_panel.graph_check.GetValue() is False
    assert panel.graph_section is None
    assert panel.graph is None
    assert panel.graph_description is None
    assert panel.main_sizer.GetItemCount() == 3
    assert not any(
        isinstance(child, AnalysisGraphPanel)
        for child in all_descendants(frame)
    )

    populate_simulated(frame)
    panel._on_analyze(None)
    assert panel.graph is None
    assert panel.graph_section is None
    assert panel.main_sizer.GetItemCount() == 3
    assert "Menor ROE" in panel.result_text.GetValue()
    assert frame.results_panel.summary_list.GetCount() == 4
    assert frame.results_panel.category_lists["s11"].GetCount() == 3


def test_enabling_and_disabling_graphs_creates_and_removes_section(frame):
    populate_simulated(frame)
    panel = frame.antenna_panel
    frame.apply_settings(
        decimals=frame.settings.decimal_places,
        z0=frame.settings.z0,
        font_size=frame.settings.font_size,
        announce_level=frame.settings.announce_level,
        font_color=frame.settings.font_color,
        auto_contrast=frame.settings.auto_contrast,
        show_analysis_graph=True,
        send_diagnostics=frame.settings.send_diagnostics,
    )
    assert panel.graph_section is not None
    assert panel.graph_section.IsShown()
    assert isinstance(panel.graph, AnalysisGraphPanel)
    assert panel.graph_description is not None
    assert "Gráfico de ROE por frequência" in (
        panel.graph_description.GetLabel()
    )
    assert panel.main_sizer.GetItemCount() == 4
    assert panel.graph.measurement is frame.measurement

    frame.apply_settings(
        decimals=frame.settings.decimal_places,
        z0=frame.settings.z0,
        font_size=frame.settings.font_size,
        announce_level=frame.settings.announce_level,
        font_color=frame.settings.font_color,
        auto_contrast=frame.settings.auto_contrast,
        show_analysis_graph=False,
        send_diagnostics=frame.settings.send_diagnostics,
    )
    assert panel.graph_section is None
    assert panel.graph is None
    assert panel.graph_description is None
    assert panel.main_sizer.GetItemCount() == 3
    assert not any(
        isinstance(child, AnalysisGraphPanel)
        for child in all_descendants(frame)
    )


def test_graph_style_applies_font_color_and_contrast_without_changing_settings(
    frame,
):
    populate_simulated(frame)
    frame.apply_settings(
        decimals=frame.settings.decimal_places,
        z0=frame.settings.z0,
        font_size=20,
        announce_level=frame.settings.announce_level,
        font_color="yellow",
        auto_contrast=True,
        show_analysis_graph=True,
        send_diagnostics=frame.settings.send_diagnostics,
    )
    foreground, background, point_size = resolve_graph_style(frame.settings)
    assert point_size == 20
    assert foreground.Red() == 255 and foreground.Green() == 230
    assert background.Red() == 0 and background.Green() == 0
    assert frame.settings.font_color == "yellow"
    assert frame.settings.auto_contrast is True
    assert frame.settings.font_size == 20
    panel = frame.antenna_panel
    assert panel.graph_description.GetFont().GetPointSize() == 20
    graph_boxes = [
        child
        for child in panel.graph_section.GetChildren()
        if isinstance(child, wx.StaticBox)
    ]
    assert graph_boxes
    assert graph_boxes[0].GetFont().GetPointSize() == 20
    assert panel.graph.GetMinSize().height == panel._graph_min_height()
    assert panel.graph.GetMinSize().height > 210

    frame.apply_settings(
        decimals=frame.settings.decimal_places,
        z0=frame.settings.z0,
        font_size=12,
        announce_level=frame.settings.announce_level,
        font_color="cyan",
        auto_contrast=False,
        show_analysis_graph=True,
        send_diagnostics=frame.settings.send_diagnostics,
    )
    foreground, background, point_size = resolve_graph_style(frame.settings)
    assert point_size == 12
    assert foreground.Red() == 0 and foreground.Blue() == 255
    assert background.Red() < 128
    assert frame.settings.font_color == "cyan"
    assert frame.settings.auto_contrast is False
