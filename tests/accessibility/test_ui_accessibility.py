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
    panel = frame.results_panel
    assert panel.view is not None
    assert panel.summary_list.GetCount() == 4
    assert any("ROE" in panel.summary_list.GetString(i) for i in range(4))
    assert panel.category_lists["s11"].GetCount() == 3
    assert "S11" in panel.category_lists["s11"].GetString(0)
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
    frame.apply_settings(
        decimals=2,
        z0=75.0,
        font_size=12,
        announce_level="curto",
        font_color="yellow",
        auto_contrast=True,
        show_analysis_graph=True,
    )
    assert frame.settings.decimal_places == 2
    assert frame.measurement.z0 == 75.0
    assert frame.settings.font_color == "yellow"
    assert frame.settings.auto_contrast is True
    assert frame.settings.show_analysis_graph is True
    assert frame.antenna_panel.graph_section.IsShown()
    frame.antenna_panel._on_analyze(None)
    description = frame.antenna_panel.graph_description.GetLabel()
    assert "Gráfico de ROE por frequência" in description
    assert "Menor ROE" in description
    frame.apply_settings(
        decimals=2,
        z0=75.0,
        font_size=12,
        announce_level="curto",
        font_color="auto",
        auto_contrast=True,
        show_analysis_graph=False,
    )
    assert frame.antenna_panel.graph_section is None
    assert frame.antenna_panel.graph is None


def test_display_colors_apply_auto_contrast():
    from vna_acessivel.ui.util import resolve_display_colors

    foreground, background = resolve_display_colors("yellow", True)
    assert foreground is not None and foreground.Red() == 255
    assert background is not None and background.Red() == 0
    foreground, background = resolve_display_colors("black", True)
    assert foreground is not None and foreground.Red() == 0
    assert background is not None and background.Red() == 255
    foreground, background = resolve_display_colors("cyan", False)
    assert foreground is not None
    assert background is None
    foreground, background = resolve_display_colors("auto", True)
    assert foreground is None and background is None


def test_actions_disabled_before_connection(frame):
    assert not frame.measurement_panel.start_button.IsEnabled()
    assert not frame.measurement_panel.assistant_button.IsEnabled()
    assert not frame.measurement_panel.recall_button.IsEnabled()
    assert not frame.calibration_panel.button_assistant.IsEnabled()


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


def test_measurement_panel_is_simplified_and_highlights_calibration(frame):
    panel = frame.measurement_panel
    assert not hasattr(panel, "profile_choice")
    assert not hasattr(panel, "channel_spin")
    assert not hasattr(panel, "center_field")
    assert not hasattr(panel, "span_field")
    assert panel.assistant_button.GetLabel() == "Assistente de calibração"
    assert panel.recall_button.GetLabel() == "Recuperar calibração"
    config = panel.build_config()
    assert config.start_hz == 76_000_000
    assert config.stop_hz == 108_000_000
    frame.controller.connect_simulated()
    panel.set_connected(True)
    assert panel.assistant_button.IsEnabled()
    assert panel.recall_button.IsEnabled()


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


def _wait(condition, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        wx.Yield()
        time.sleep(0.01)
        if condition():
            return True
    return False


def test_tools_has_accessible_sd_card_button(frame):
    button = frame.tools_panel.sd_button
    assert button.GetName().strip() == "Abrir cartão SD do NanoVNA"
    assert "Cartão SD" in button.GetLabel()
    assert frame.GetMenuBar() is not None


def test_equipment_port_can_be_typed_even_when_list_only_has_stale_com3(frame, monkeypatch):
    panel = frame.equipment_panel
    assert isinstance(panel.port_choice, wx.ComboBox)
    monkeypatch.setattr(
        frame.controller, "list_ports", lambda: [("COM3", "Porta antiga")]
    )
    panel.refresh_ports()
    assert panel.selected_port() == "COM3"
    panel.port_choice.SetValue("COM5")
    if hasattr(panel, "_on_port_text"):
        wx.Yield()
    assert panel.selected_port() == "COM5"
    assert "COM5" in panel.port_hint.GetLabel()

    monkeypatch.setattr(
        frame.controller,
        "list_ports",
        lambda: [("COM5", "USB Serial Device (COM5)")],
    )
    panel.refresh_ports()
    assert panel.selected_port() == "COM5"
    assert "USB Serial Device" in panel.port_choice.GetValue()


def test_equipment_refresh_keeps_same_port_when_description_changes(frame, monkeypatch):
    panel = frame.equipment_panel
    monkeypatch.setattr(
        frame.controller, "list_ports", lambda: [("COM5", "Descrição antiga")]
    )
    panel.refresh_ports()
    assert panel.selected_port() == "COM5"
    monkeypatch.setattr(
        frame.controller,
        "list_ports",
        lambda: [
            ("COM3", "Serial Padrão por link Bluetooth (COM3)"),
            ("COM5", "USB Serial Device (COM5)"),
        ],
    )
    panel.refresh_ports()
    assert panel.selected_port() == "COM5"
    assert "USB Serial Device" in panel.port_choice.GetValue()


def test_equipment_refresh_preserves_manually_typed_port(frame, monkeypatch):
    panel = frame.equipment_panel
    panel.port_choice.SetValue("COM7")
    panel._on_port_text(None)
    monkeypatch.setattr(
        frame.controller, "list_ports", lambda: [("COM3", "Porta antiga")]
    )
    panel.refresh_ports()
    assert panel.selected_port() == "COM7"
    assert panel.port_choice.GetValue() == "COM7"


def test_equipment_connect_uses_typed_port_and_rejects_invalid(frame, monkeypatch):
    panel = frame.equipment_panel
    panel.port_choice.SetValue("com9")
    panel._on_port_text(None)
    calls = []
    monkeypatch.setattr(
        frame, "connect_device", lambda port, simulated: calls.append((port, simulated))
    )
    panel._on_connect(None)
    assert calls == [("COM9", False)]

    errors = []
    monkeypatch.setattr(frame, "show_error", errors.append)
    panel.port_choice.SetValue("abc")
    panel._on_port_text(None)
    panel._on_connect(None)
    assert errors
    assert "Porta serial inválida" in errors[-1]


def test_equipment_battery_read_in_simulator_and_unsupported(frame):
    from vna_acessivel.domain.models import BatteryStatus

    frame.controller.connect_simulated()
    frame.equipment_panel.set_connected(True)
    frame.equipment_panel.start_battery_read()
    assert _wait(
        lambda: "4.123 V" in frame.equipment_panel.battery_text.GetLabel()
    )
    label = frame.equipment_panel.battery_text.GetLabel()
    assert "91%" in label
    assert frame.equipment_panel.battery_text.GetName().strip()
    frame.equipment_panel.update_battery(BatteryStatus(None, "err", False))
    assert "não disponível" in frame.equipment_panel.battery_text.GetLabel()


def test_calibration_assistant_dialog_controls_and_setup(frame):
    from vna_acessivel.application.calibration_assistant import (
        CalibrationAssistantType,
    )
    from vna_acessivel.ui.calibration_wizard_dialog import (
        CalibrationAssistantDialog,
    )

    frame.controller.connect_simulated()
    dialog = CalibrationAssistantDialog(frame, frame)
    try:
        assert dialog.GetTitle() == "Assistente de calibração"
        assert dialog.GetWindowStyle() & wx.RESIZE_BORDER
        controls = [
            dialog.radio_osl,
            dialog.radio_two,
            dialog.field_start,
            dialog.field_stop,
            dialog.field_points,
            dialog.field_name,
            dialog.start_button,
            dialog.progress_text,
            dialog.title_text,
            dialog.instruction_text,
            dialog.status_text,
            dialog.advance_button,
            dialog.cancel_button,
            dialog.close_button,
        ]
        assert all(control.GetName().strip() for control in controls)
        dialog.radio_two.SetValue(True)
        dialog.field_points.SetValue("101")
        dialog.field_name.SetValue("")
        dialog._on_start(None)
        assert dialog.wizard.started
        assert dialog.wizard.cal_type == CalibrationAssistantType.FULL_2PORT
        assert len(dialog.wizard.steps) == 9
        assert "OSL+THRU+ISOLN" in dialog.wizard.name
        assert dialog.wizard.slot is None
        assert not hasattr(dialog, "field_slot")
        assert not dialog.save_slot_panel.IsShown()
        assert dialog.title_text.GetLabel() == "Preparar faixa e redefinir"
        assert "apagar a calibração atual" in dialog.instruction_text.GetValue()
        assert "Slot de destino" not in dialog.instruction_text.GetValue()
        assert (
            dialog.advance_button.GetLabel() == "Aplicar faixa e redefinir"
        )
        assert not dialog.start_button.IsEnabled()
    finally:
        dialog._closing = True
        dialog.Destroy()
        wx.Yield()


def test_calibration_assistant_asks_slot_only_at_final_step(frame):
    from vna_acessivel.application.calibration_assistant import (
        CalibrationStepKind,
    )
    from vna_acessivel.ui.calibration_wizard_dialog import (
        CalibrationAssistantDialog,
    )

    frame.controller.connect_simulated()
    dialog = CalibrationAssistantDialog(frame, frame)
    try:
        dialog.field_points.SetValue("101")
        dialog._on_start(None)
        wizard = dialog.wizard
        assert wizard.started and wizard.slot is None
        assert not dialog.save_slot_panel.IsShown()
        wizard.step_index = len(wizard.steps) - 1
        dialog.refresh_screen(False)
        assert wizard.current_step == CalibrationStepKind.SAVE
        assert dialog.save_slot_panel.IsShown()
        instruction = dialog.instruction_text.GetValue()
        assert "Escolha abaixo o slot de 0 a 4" in instruction
        dialog.save_slot_spin.SetValue(3)
        dialog._on_slot_changed(None)
        assert wizard.slot == 3
        assert "slot 3" in dialog.instruction_text.GetValue()
        assert dialog.advance_button.GetLabel() == "Salvar no slot 3"
    finally:
        dialog._closing = True
        dialog.Destroy()
        wx.Yield()


def test_calibration_recall_dialog_recalls_selected_slot(frame):
    from vna_acessivel.ui.calibration_recall_dialog import CalibrationRecallDialog

    frame.controller.connect_simulated()
    dialog = CalibrationRecallDialog(frame, frame)
    try:
        assert dialog.GetTitle() == "Recuperar calibração"
        assert dialog.GetWindowStyle() & wx.RESIZE_BORDER
        controls = [
            dialog.slot_spin,
            dialog.record_text,
            dialog.status_text,
            dialog.recall_button,
            dialog.close_button,
        ]
        assert all(control.GetName().strip() for control in controls)
        dialog.slot_spin.SetValue(2)
        dialog.update_record_text()
        assert "slot 2" in dialog.record_text.GetValue()
        dialog._confirm = lambda title, message: True
        dialog._on_recall(None)
        assert _wait(
            lambda: not dialog._busy
            and "Calibração recuperada do slot 2"
            in dialog.status_text.GetValue()
        )
        assert "recall 2" in frame.controller.transport.calls
        assert "slot 2" in frame.calibration_panel.result_text.GetValue()
    finally:
        dialog._closing = True
        dialog.Destroy()
        wx.Yield()


def test_sd_card_dialog_lists_simulator_files_with_accessible_controls(frame):
    from vna_acessivel.ui.sd_card_dialog import SdCardDialog

    frame.controller.connect_simulated()
    dialog = SdCardDialog(frame, frame)
    try:
        assert dialog.GetTitle() == "Cartão SD do NanoVNA"
        assert dialog.GetWindowStyle() & wx.RESIZE_BORDER
        controls = [
            dialog.list_ctrl,
            dialog.refresh_button,
            dialog.download_button,
            dialog.delete_button,
            dialog.close_button,
        ]
        assert all(control.GetName().strip() for control in controls)
        assert _wait(
            lambda: not dialog._busy and dialog.list_ctrl.GetItemCount() == 2
        )
        assert [file.name for file in dialog.files] == [
            "cal_fm.cal",
            "medicao_fm.s2p",
        ]
        assert "2 arquivo(s)" in dialog.status_text.GetLabel()
        dialog.list_ctrl.SetItemState(
            0, wx.LIST_STATE_SELECTED, wx.LIST_STATE_SELECTED
        )
        dialog.update_controls()
        assert dialog.selected_file().name == "cal_fm.cal"
        assert dialog.download_button.IsEnabled()
        assert dialog.delete_button.IsEnabled()
    finally:
        dialog._closing = True
        dialog.Destroy()
        wx.Yield()


def test_calibration_records_are_displayed_in_calibration_panel(frame):
    from vna_acessivel.domain.models import CalibrationSlotRecord

    frame.controller.save_calibration_slot(
        CalibrationSlotRecord(
            slot=3,
            name="Cal FM 2 portas",
            start_hz=76_000_000,
            stop_hz=108_000_000,
            points=401,
            saved_at="2026-12-18T12:00:00+00:00",
        )
    )
    frame.calibration_panel.refresh_records()
    text = frame.calibration_panel.records_text.GetValue()
    assert "Slot 3" in text
    assert "Cal FM 2 portas" in text
    assert "401 pontos" in text


def test_s21_metrics_and_group_delay_appear_in_results_and_markers(frame):
    frame.controller.connect_simulated()
    measurement = frame.controller.scan_s21(
        SweepConfig(3_000_000, 30_000_000, 21)
    )
    frame.set_measurement(measurement)
    headers = [
        frame.results_panel.list_ctrl.GetColumn(index).GetText()
        for index in range(frame.results_panel.list_ctrl.GetColumnCount())
    ]
    assert "Atraso de grupo" in headers
    s21_items = [
        frame.results_panel.category_lists["s21"].GetString(i)
        for i in range(frame.results_panel.category_lists["s21"].GetCount())
    ]
    assert any("S21" in item for item in s21_items)
    assert any("Atraso de grupo" in item for item in s21_items)
    assert any("nanossegundos" in item for item in s21_items)
    assert frame.results_panel.list_ctrl.GetItem(0, 10).GetText() != ""
    frame.create_marker_from_frequency(3_000_000, False)
    marker_text = frame.markers_panel.detail_text.GetValue()
    assert "S21" in marker_text
    assert "atraso de grupo" in marker_text


def test_antenna_analysis_shows_advanced_metrics(frame):
    frame.controller.connect_simulated()
    measurement = frame.controller.scan(
        SweepConfig(76_000_000, 108_000_000, 101)
    )
    frame.set_measurement(measurement)
    frame.antenna_panel._on_analyze(None)
    text = frame.antenna_panel.result_text.GetValue()
    assert "Métricas automáticas" in text
    assert "Largura de banda automática" in text
    assert "Frequência com X = 0" in text
    assert "2 portas" in text
