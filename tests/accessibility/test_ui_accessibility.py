import time

import pytest

wx = pytest.importorskip("wx")

from vna_acessivel.domain.models import SweepConfig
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


def test_main_frame_has_all_pages(frame):
    pages = [
        frame.notebook.GetPageText(index)
        for index in range(frame.notebook.GetPageCount())
    ]
    assert pages == [
        "Equipamento",
        "Medição",
        "Resultados",
        "Marcadores",
        "Antenas",
        "S21",
        "Calibração",
        "Ferramentas",
        "Histórico",
        "Configurações",
    ]


def test_all_interactive_controls_have_accessible_names(frame):
    interactive = (
        wx.Button,
        wx.TextCtrl,
        wx.Choice,
        wx.SpinCtrl,
        wx.CheckBox,
        wx.ComboBox,
        wx.ListCtrl,
        wx.ListBox,
    )
    unnamed: list[str] = []

    def walk(window):
        for child in window.GetChildren():
            if isinstance(child, interactive) and not child.GetName().strip():
                unnamed.append(type(child).__name__)
            walk(child)

    walk(frame)
    assert unnamed == []


def test_results_table_has_explicit_headers(frame):
    headers = [
        frame.results_panel.list_ctrl.GetColumn(index).GetText()
        for index in range(frame.results_panel.list_ctrl.GetColumnCount())
    ]
    assert headers[1] == "Frequência (MHz)"
    assert "ROE" in headers
    assert "S11 (dB)" in headers
    assert "Fase S11 (graus)" in headers
    assert "Ângulo Z (graus)" in headers


def test_history_is_persistent_and_filterable(frame):
    frame.log("Evento de teste", "info")
    frame.log("Falha de teste", "erro")
    frame.history_panel.refresh()
    assert "Evento de teste" in frame.history_panel.text.GetValue()
    frame.history_panel.filter_errors.SetValue(True)
    frame.history_panel.refresh()
    filtered = frame.history_panel.text.GetValue()
    assert "Falha de teste" in filtered
    assert "Evento de teste" not in filtered


def test_announce_level_controls_status_bar(frame):
    frame.settings.announce_level = "nenhum"
    frame.SetStatusText("anterior", 0)
    frame.log("Mensagem informativa", "info")
    assert frame.GetStatusBar().GetStatusText(0) == "anterior"
    frame.log("Mensagem de erro", "erro")
    assert "Mensagem de erro" in frame.GetStatusBar().GetStatusText(0)
    frame.settings.announce_level = "normal"
    frame.log("Outra mensagem", "info")
    assert "Outra mensagem" in frame.GetStatusBar().GetStatusText(0)
    frame.settings.announce_level = "curto"
    frame.log("Mensagem informativa curta", "info")
    assert "Outra mensagem" in frame.GetStatusBar().GetStatusText(0)
    frame.log("Aviso curto", "aviso")
    assert "Aviso curto" in frame.GetStatusBar().GetStatusText(0)


def test_measurement_populates_results_markers_and_analysis(frame):
    frame.controller.connect_simulated()
    measurement = frame.controller.scan(
        SweepConfig(76_000_000, 108_000_000, 101)
    )
    frame.set_measurement(measurement)
    assert frame.results_panel.list_ctrl.GetItemCount() == 101
    assert "ROE" in frame.results_panel.detail_text.GetValue()
    assert frame.results_panel.summary_text.GetValue()
    frame.create_marker_from_frequency(100_000_000, False)
    assert frame.markers_panel.marker_list.GetCount() == 1
    frame._on_new_marker(None)
    assert frame.markers_panel.marker_list.GetCount() == 2
    frame.antenna_panel.target_field.SetValue("100")
    frame.antenna_panel._on_analyze(None)
    text = frame.antenna_panel.result_text.GetValue()
    assert "Menor ROE" in text
    assert "Análise de antena" in text


def test_connect_and_disconnect_via_menu_handler(frame):
    frame.equipment_panel.simulated_check.SetValue(True)
    frame._on_connect_menu(None)
    deadline = time.time() + 20
    while (
        (not frame.controller.is_connected
        or not frame.equipment_panel.info_text.GetValue())
        and time.time() < deadline
    ):
        wx.Yield()
        time.sleep(0.01)
    assert frame.controller.is_connected
    assert "NanoVNA-H4" in frame.equipment_panel.info_text.GetValue()
    frame._on_disconnect_menu(None)
    assert not frame.controller.is_connected
    assert frame.equipment_panel.info_text.GetValue() == ""


def test_scan_runs_in_background_and_updates_ui(frame):
    frame.controller.connect_simulated()
    frame.start_scan(SweepConfig(88_000_000, 108_000_000, 51))
    deadline = time.time() + 20
    while frame.measurement is None and time.time() < deadline:
        wx.Yield()
        time.sleep(0.01)
    assert frame.measurement is not None
    assert len(frame.measurement.points) == 51
    assert frame.results_panel.list_ctrl.GetItemCount() == 51


def test_settings_apply_updates_display(frame, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    frame.controller.connect_simulated()
    measurement = frame.controller.scan(
        SweepConfig(76_000_000, 108_000_000, 21)
    )
    frame.set_measurement(measurement)
    frame.apply_settings(decimals=2, z0=75.0, font_size=12, announce_level="curto")
    assert frame.settings.decimal_places == 2
    assert frame.measurement.z0 == 75.0


def test_actions_disabled_before_connection(frame):
    assert not frame.measurement_panel.start_button.IsEnabled()
    assert not frame.calibration_panel.button_reset.IsEnabled()


def test_measurement_form_rejects_invalid_ranges(frame):
    panel = frame.measurement_panel
    panel.start_field.SetValue("108")
    panel.stop_field.SetValue("76")
    with pytest.raises(ValueError):
        panel.build_config()
    panel.start_field.SetValue("abc")
    panel.stop_field.SetValue("108")
    with pytest.raises(ValueError):
        panel.build_config()


def test_fm_channel_and_profile_fill_measurement_fields(frame):
    panel = frame.measurement_panel
    panel.channel_spin.SetValue(198)
    panel._on_use_channel(None)
    config = panel.build_config()
    assert config.start_hz == 87_400_000
    assert config.stop_hz == 87_600_000
    assert config.center_hz == 87_500_000
    assert "RadCom" in panel.channel_info.GetLabel()
    panel.profile_choice.SetSelection(4)
    panel._on_profile(None)
    config = panel.build_config()
    assert config.start_hz == 76_000_000
    assert config.stop_hz == 108_000_000


def test_s21_panel_controls_have_accessible_names(frame):
    panel = frame.s21_panel
    controls = [
        panel.field_start,
        panel.field_stop,
        panel.field_points,
        panel.measure_button,
        panel.copy_button,
        panel.result_text,
    ]
    assert all(control.GetName().strip() for control in controls)
    assert not panel.measure_button.IsEnabled()
    panel.set_connected(True)
    assert panel.measure_button.IsEnabled()
    panel.set_connected(False)
    assert not panel.measure_button.IsEnabled()


def test_update_button_menu_and_dialog_are_accessible(frame):
    from vna_acessivel import APP_VERSION, updater
    from vna_acessivel.ui.main_frame import _UpdateDialog

    assert frame.tools_panel.update_button.GetName().strip() == "Verificar atualizações"
    assert APP_VERSION in frame.tools_panel.update_button.GetParent().GetChildren()[0].GetValue()
    dialog = _UpdateDialog(
        frame,
        updater.UpdateInfo(
            version="9.9.9",
            tag="v9.9.9",
            notes="",
            asset_name="VNA-Acessivel-Setup-9.9.9.exe",
            download_url="https://example.com/setup.exe",
        ),
        default_install=True,
    )
    try:
        assert dialog.install_button.GetName().strip()
        assert dialog.later_button.GetName().strip()
        assert dialog.GetTitle() == "Atualização disponível"
    finally:
        dialog.Destroy()


def test_frozen_startup_schedules_automatic_update_check_not_manual(monkeypatch, wx_app, tmp_path):
    import sys
    import wx as wx_module
    from vna_acessivel.ui.main_frame import MainFrame

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    calls = []
    original_call_after = wx_module.CallAfter

    def capture(func, *args, **kwargs):
        if getattr(func, "__name__", "") == "start_update_check":
            calls.append((func, args, kwargs))
            return
        return original_call_after(func, *args, **kwargs)

    monkeypatch.setattr(wx_module, "CallAfter", capture)
    window = MainFrame()
    try:
        assert len(calls) == 1
        assert calls[0][1] == (False,)
    finally:
        window._closing = True
        window.controller.disconnect()
        window.Destroy()
        wx_module.Yield()
