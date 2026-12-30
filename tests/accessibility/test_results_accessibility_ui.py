import time

import pytest

wx = pytest.importorskip("wx")

from vna_acessivel.domain.calculations import group_delay_seconds_at_point
from vna_acessivel.domain.models import SweepConfig
from vna_acessivel.domain.results_accessibility import (
    CATEGORY_TITLES,
    build_results_view,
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


def populate_simulated(frame, points=21):
    frame.controller.connect_simulated()
    measurement = frame.controller.scan(
        SweepConfig(76_000_000, 108_000_000, points)
    )
    frame.set_measurement(measurement)
    return measurement


def test_results_semantic_categories_and_accessible_titles(frame):
    populate_simulated(frame)
    panel = frame.results_panel
    assert panel.view is not None
    assert panel.summary_list is not None
    assert panel.summary_list.GetCount() == 4
    assert "Resumo" in panel.summary_list.GetName()
    assert panel.summary_list.GetName() == (
        "Resumo da medição: Frequência, ROE, Resistência e Reatância"
    )
    expected_counts = {
        "frequency": 1,
        "impedance_swr": 5,
        "s11": 3,
        "s21": 4,
    }
    for key, count in expected_counts.items():
        heading = panel.category_headings[key]
        assert heading.GetName() == f"Categoria {CATEGORY_TITLES[key]}"
        assert heading.GetLabel() == CATEGORY_TITLES[key]
        listbox = panel.category_lists[key]
        assert listbox.GetName() == f"Medidas de {CATEGORY_TITLES[key]}"
        assert listbox.GetCount() == count
        assert listbox.IsEnabled()
        for index in range(count):
            text = listbox.GetString(index)
            assert f"{CATEGORY_TITLES[key]}" not in text or key == "frequency"
            assert ": " in text
            assert "." in text  # descrição acessível separada por ponto final


def test_results_have_no_single_control_with_all_values(frame):
    populate_simulated(frame)
    panel = frame.results_panel
    # Cada medida fica em um item próprio; nenhuma caixa de texto única
    # concentra todos os resultados.
    assert not hasattr(panel, "detail_text")
    assert not hasattr(panel, "summary_text")
    for index in range(panel.summary_list.GetCount()):
        text = panel.summary_list.GetString(index)
        assert text.count("ROE") <= 1
        assert text.count("S11") <= 1
    assert panel.category_lists["s11"].GetCount() == 3
    assert panel.category_lists["s21"].GetCount() == 4


def test_results_controls_and_headings_have_accessible_names(frame):
    populate_simulated(frame)
    panel = frame.results_panel
    controls = [
        panel.summary_list,
        panel.copy_measure_button,
        panel.copy_summary_button,
        panel.list_ctrl,
        *panel.category_headings.values(),
        *panel.category_lists.values(),
    ]
    for control in controls:
        assert control.GetName().strip()
    assert panel.selected_label.GetName().strip()
    assert panel.results_scroll.GetName().strip()


def test_keyboard_navigation_and_individual_copy(frame, monkeypatch):
    populate_simulated(frame)
    panel = frame.results_panel
    copied: list[str] = []
    monkeypatch.setattr(
        "vna_acessivel.ui.panels.results_panel.copy_text",
        lambda text: copied.append(text),
    )
    # Listas são focáveis e aceitam seleção por setas.
    for listbox in [panel.summary_list, *panel.category_lists.values()]:
        assert listbox.AcceptsFocus()
        assert listbox.GetWindowStyleFlag() & wx.LB_SINGLE
    panel.summary_list.SetSelection(1)
    panel._active_list = panel.summary_list
    expected = panel.view.summary[1]

    class CtrlCEvent:
        skipped = False

        def ControlDown(self):
            return True

        def GetKeyCode(self):
            return ord("C")

        def Skip(self):
            self.skipped = True

    event = CtrlCEvent()
    panel._on_list_key(event)
    assert copied == [expected.copy_text]
    assert not event.skipped
    assert "para 1" in copied[0]

    # Valor individual de uma categoria também pode ser copiado.
    s11_list = panel.category_lists["s11"]
    s11_list.SetSelection(2)
    panel._active_list = s11_list
    panel.copy_selected_measure()
    assert copied[-1] == panel.view.category("s11").items[2].copy_text
    assert "decibéis" in copied[-1]


def test_summary_and_details_levels_are_both_accessible(frame, monkeypatch):
    populate_simulated(frame)
    panel = frame.results_panel
    copied: list[str] = []
    monkeypatch.setattr(
        "vna_acessivel.ui.panels.results_panel.copy_text",
        lambda text: copied.append(text),
    )
    panel._on_copy_summary(None)
    assert copied
    assert "Frequência:" in copied[0]
    assert "ROE:" in copied[0]
    assert "Resistência:" in copied[0]
    assert "Reatância:" in copied[0]
    # Detalhes técnicos incluem as categorias completas e valores falados.
    assert "Módulo da impedância" in panel.category_lists["impedance_swr"].GetString(3)
    assert "nanossegundos" in " ".join(
        panel.category_lists["s21"].GetString(i)
        for i in range(panel.category_lists["s21"].GetCount())
    ) or "não disponível" in panel.category_lists["s21"].GetString(3)


def test_changing_frequency_updates_all_measure_categories(frame):
    measurement = populate_simulated(frame, points=21)
    panel = frame.results_panel
    initial_summary = [
        panel.summary_list.GetString(i)
        for i in range(panel.summary_list.GetCount())
    ]
    panel.select_index(10, notify=True)
    assert panel.view is not None
    selected_point = measurement.points[10]
    group_delay = (
        group_delay_seconds_at_point(measurement.points, 10)
        if selected_point.s21 is not None
        else None
    )
    expected = build_results_view(
        selected_point,
        measurement.z0,
        frame.settings.decimal_places,
        group_delay,
    )
    updated_summary = [
        panel.summary_list.GetString(i)
        for i in range(panel.summary_list.GetCount())
    ]
    assert updated_summary != initial_summary
    assert updated_summary == [item.accessible_text for item in expected.summary]
    for category in expected.categories:
        listbox = panel.category_lists[category.key]
        assert [
            listbox.GetString(i) for i in range(listbox.GetCount())
        ] == [item.accessible_text for item in category.items]
    assert frame.selected_point == measurement.points[10]


def test_changing_frequency_does_not_announce_each_step_in_status_bar(frame):
    populate_simulated(frame)
    panel = frame.results_panel
    for _ in range(10):
        wx.Yield()
        time.sleep(0.01)
    frame.set_status_message("MARCO DE STATUS")
    panel.select_index(5, notify=True)
    panel.select_index(8, notify=True)
    wx.Yield()
    time.sleep(0.05)
    assert frame.GetStatusBar().GetStatusText(0) == "MARCO DE STATUS"


def test_results_brazilian_values_in_semantic_lists(frame):
    populate_simulated(frame)
    panel = frame.results_panel
    summary = [
        panel.summary_list.GetString(i)
        for i in range(panel.summary_list.GetCount())
    ]
    assert any("megahertz" in text for text in summary)
    assert any(" para 1" in text for text in summary)
    assert any("ohms" in text for text in summary)
    for key, listbox in panel.category_lists.items():
        for index in range(listbox.GetCount()):
            text = listbox.GetString(index)
            value_part = text.split(". ")[0]
            assert "." not in value_part
            assert "," in value_part or "não disponível" in value_part or any(
                unit in value_part
                for unit in (
                    "megahertz",
                    "quilohertz",
                    "hertz",
                    "ohms",
                    "graus",
                    "para 1",
                    "decibéis",
                    "adimensional",
                    "nanossegundos",
                    "microssegundos",
                    "milissegundos",
                    "segundos",
                )
            )
