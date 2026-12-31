import wx
import pytest

from vna_acessivel.domain.models import SweepConfig
from vna_acessivel.domain.result_fields import (
    CATEGORY_TITLES,
    FIELD_LABELS,
    FIELD_ORDER,
)
from vna_acessivel.persistence.storage import load_settings
from vna_acessivel.ui.main_frame import MainFrame
from vna_acessivel.ui.panels.settings_panel import ResultFieldsDialog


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


def all_descendants(window):
    children = []
    for child in window.GetChildren():
        children.append(child)
        children.extend(all_descendants(child))
    return children


def test_settings_button_and_description_are_accessible(frame):
    panel = frame.settings_panel
    assert panel.result_fields_button.GetLabel() == (
        "Campos exibidos nos resultados"
    )
    assert panel.result_fields_button.GetName() == (
        "Campos exibidos nos resultados"
    )
    assert panel.result_fields_description.GetName().strip()
    description = " ".join(
        panel.result_fields_description.GetLabel().split()
    )
    assert "parâmetros" in description
    assert "tabela de resultados" in description
    assert panel.result_fields_status.GetLabel() == (
        "Todos os 13 campos selecionados."
    )
    assert panel.result_fields_status.GetName().startswith(
        "Resumo dos campos exibidos nos resultados"
    )
    settings_checkbox_names = {
        child.GetName()
        for child in all_descendants(panel)
        if isinstance(child, wx.CheckBox)
    }
    assert not any("Frequência medida" in name for name in settings_checkbox_names)
    assert not any("Impedância e ROE" in name for name in settings_checkbox_names)


def test_result_fields_dialog_groups_checkboxes_by_category(frame):
    dialog = ResultFieldsDialog(
        frame.settings_panel,
        frame.settings.displayed_result_fields,
        frame,
    )
    try:
        assert dialog.GetName() == "Janela de campos exibidos nos resultados"
        assert list(dialog.checkboxes) == list(FIELD_ORDER)
        for key, checkbox in dialog.checkboxes.items():
            label = FIELD_LABELS[key]
            category = next(
                title
                for category_key, title in CATEGORY_TITLES.items()
                if key in _fields_for(category_key)
            )
            assert checkbox.GetLabel() == label
            assert checkbox.GetValue() is True
            assert checkbox.GetName() == f"{label} — {category}"
            assert category in checkbox.GetName()
            assert checkbox.AcceptsFocus()
        category_boxes = [
            child
            for child in dialog.scroll.GetChildren()
            if isinstance(child, wx.StaticBox)
        ]
        assert {box.GetLabel() for box in category_boxes} == set(
            CATEGORY_TITLES.values()
        )
        assert all(box.GetName().startswith("Categoria ") for box in category_boxes)
        assert dialog.selection_label.GetName() == "Campos selecionados"
        assert "Todos os 13 campos selecionados." in (
            dialog.selection_label.GetLabel()
        )
        assert dialog.ok_button.GetName() == (
            "Aplicar campos exibidos nos resultados"
        )
        assert dialog.cancel_button.GetName() == (
            "Cancelar edição dos campos exibidos nos resultados"
        )
    finally:
        dialog.Destroy()


def _fields_for(category_key):
    from vna_acessivel.domain.result_fields import FIELDS_BY_CATEGORY

    return FIELDS_BY_CATEGORY[category_key]


def test_result_fields_dialog_selection_and_validation(frame, monkeypatch):
    dialog = ResultFieldsDialog(
        frame.settings_panel,
        frame.settings.displayed_result_fields,
        frame,
    )
    ended: list[int] = []
    monkeypatch.setattr(dialog, "EndModal", lambda code: ended.append(code))
    try:
        dialog.checkboxes["swr"].SetValue(False)
        dialog.checkboxes["resistance"].SetValue(False)
        dialog._update_selection_label()
        assert dialog._selected_fields() == tuple(
            key for key in FIELD_ORDER if key not in ("swr", "resistance")
        )
        assert "11 de 13" in dialog.selection_label.GetLabel()

        dialog._on_clear_all(None)
        assert dialog._selected_fields() == ()
        assert "Nenhum campo selecionado." in dialog.selection_label.GetLabel()
        messages: list[str] = []
        monkeypatch.setattr(
            wx,
            "MessageBox",
            lambda message, *args, **kwargs: messages.append(message),
        )
        dialog._on_ok(None)
        assert not ended
        assert messages
        assert "Selecione pelo menos um campo" in messages[0]

        dialog.checkboxes["frequency"].SetValue(True)
        dialog.checkboxes["swr"].SetValue(True)
        dialog._update_selection_label()
        dialog._on_ok(None)
        assert ended == [wx.ID_OK]
        assert dialog.result_fields == ("frequency", "swr")
        assert dialog.checkboxes["s11_db"].GetValue() is False
    finally:
        dialog.Destroy()


def test_settings_button_applies_selected_fields_to_results_and_file(
    frame, monkeypatch
):
    measurement = populate_simulated(frame)
    panel = frame.settings_panel

    class FakeDialog:
        def __init__(self, parent, current_fields, main_frame=None):
            self.result_fields = ("frequency", "swr")

        def ShowModal(self):
            return wx.ID_OK

        def Destroy(self):
            pass

    monkeypatch.setattr(
        "vna_acessivel.ui.panels.settings_panel.ResultFieldsDialog",
        FakeDialog,
    )
    panel._on_edit_result_fields(None)
    assert panel._result_fields == ("frequency", "swr")
    assert "2 de 13" in panel.result_fields_status.GetLabel()

    panel._on_save(None)
    assert frame.settings.displayed_result_fields == ("frequency", "swr")
    assert load_settings().displayed_result_fields == ("frequency", "swr")

    results = frame.results_panel
    assert [item.key for item in results.view.summary] == ["frequency", "swr"]
    assert results.summary_list.GetCount() == 2
    assert results.summary_list.IsShown()
    assert results.category_lists["frequency"].GetCount() == 1
    assert results.category_lists["impedance_swr"].GetCount() == 1
    assert not results.category_lists["s11"].IsShown()
    assert results.category_lists["s11"].GetCount() == 0
    assert not results.category_lists["s21"].IsShown()
    assert results.list_ctrl.GetColumnCount() == 3
    headers = [
        results.list_ctrl.GetColumn(i).GetText()
        for i in range(results.list_ctrl.GetColumnCount())
    ]
    assert headers == ["#", "Frequência (MHz)", "ROE"]
    assert "MHz" in results.selected_label.GetLabel()
    results.select_index(5, notify=True)
    assert results.summary_list.GetCount() == 2
    assert not results.category_lists["s11"].IsShown()
    assert results.category_lists["s11"].GetCount() == 0
    assert frame.selected_point == measurement.points[5]


def test_s11_only_selection_hides_summary_and_frequency_column(frame):
    populate_simulated(frame)
    frame.apply_settings(
        decimals=frame.settings.decimal_places,
        z0=frame.settings.z0,
        font_size=frame.settings.font_size,
        announce_level=frame.settings.announce_level,
        displayed_result_fields=("s11_db", "s11_phase", "return_loss"),
    )
    results = frame.results_panel
    assert results.view.summary == ()
    assert not results.summary_list.IsShown()
    assert results.summary_list.GetCount() == 0
    assert not results.copy_summary_button.IsEnabled()
    assert not results.category_headings["frequency"].IsShown()
    assert results.category_lists["s11"].GetCount() == 3
    assert results.category_lists["s11"].IsShown()
    assert results.list_ctrl.GetColumnCount() == 4
    assert [
        results.list_ctrl.GetColumn(i).GetText()
        for i in range(results.list_ctrl.GetColumnCount())
    ] == ["#", "RL (dB)", "S11 (dB)", "Fase S11 (graus)"]
    assert "MHz" not in results.selected_label.GetLabel()
    assert results.selected_label.GetLabel().startswith("Ponto 1 de 21")
