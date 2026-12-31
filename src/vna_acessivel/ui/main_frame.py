from __future__ import annotations

import logging
import math
import sys
import threading
from datetime import datetime

import wx

from .. import APP_NAME, APP_VERSION
from .. import updater
from ..application.controller import AppController
from ..remote_diagnostics import get_shared_diagnostics
from ..devices.base import OperationCancelled
from ..devices.serial_ports import normalize_serial_port, serial_port_error
from ..domain.calculations import min_swr_point
from ..domain.formatting import format_marker, format_swr
from ..domain.result_fields import normalize_result_fields, selected_fields_summary
from ..domain.models import (
    FONT_COLOR_KEYS,
    Marker,
    Measurement,
    SweepConfig,
    SweepPoint,
)
from .panels.antenna_panel import AntennaPanel
from .panels.calibration_panel import CalibrationPanel
from .panels.equipment_panel import EquipmentPanel
from .panels.history_panel import HistoryPanel
from .panels.markers_panel import MarkersPanel
from .panels.measurement_panel import MeasurementPanel
from .panels.results_panel import ResultsPanel
from .panels.s21_panel import S21Panel
from .panels.settings_panel import SettingsPanel
from .panels.tools_panel import ToolsPanel
from .util import resolve_display_colors

PAGE_EQUIPMENT = 0
PAGE_MEASUREMENT = 1
PAGE_RESULTS = 2
PAGE_MARKERS = 3
PAGE_ANTENNA = 4
PAGE_S21 = 5
PAGE_CALIBRATION = 6
PAGE_TOOLS = 7
PAGE_HISTORY = 8
PAGE_SETTINGS = 9


class _UpdateDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, info, default_install: bool = False) -> None:
        super().__init__(parent, title="Atualização disponível")
        sizer = wx.BoxSizer(wx.VERTICAL)
        frozen = bool(getattr(sys, "frozen", False))
        action = (
            "O programa vai fechar e abrir de novo depois da instalação."
            if frozen
            else "Nesta execução pelo código-fonte, a atualização será apenas baixada."
        )
        message = (
            f"Nova versão {info.version} disponível.\n\n"
            f"Versão atual: {APP_VERSION}.\n\n"
            f"Deseja baixar e instalar agora?\n{action}"
        )
        text = wx.StaticText(self, label=message)
        text.Wrap(520)
        sizer.Add(text, 0, wx.ALL, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.install_button = wx.Button(
            self, wx.ID_OK, "Instalar agora", name="Instalar atualização agora"
        )
        self.install_button.SetName("Instalar atualização agora")
        self.later_button = wx.Button(
            self, wx.ID_CANCEL, "Depois", name="Instalar atualização depois"
        )
        self.later_button.SetName("Instalar atualização depois")
        buttons.Add(self.install_button, 0, wx.ALL, 6)
        buttons.Add(self.later_button, 0, wx.ALL, 6)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 6)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.SetAffirmativeId(wx.ID_OK)
        self.CentreOnParent()
        (self.install_button if default_install else self.later_button).SetFocus()


class MainFrame(wx.Frame):
    def __init__(self, start_simulated: bool = False) -> None:
        super().__init__(
            None,
            title=f"{APP_NAME} — NanoVNA acessível",
            size=(1080, 780),
        )
        self._closing = False
        self._connecting = False
        self._update_checking = False
        self._update_downloading = False
        self.history: list[tuple[str, str, str]] = []
        self.cancel_event: threading.Event | None = None
        self._scan_generation = 0
        self.measurement: Measurement | None = None
        self.selected_point: SweepPoint | None = None
        self.diagnostics = get_shared_diagnostics()
        self.controller = AppController(
            log=self._controller_log, diagnostics=self.diagnostics
        )
        self.settings = self.controller.settings
        if self.settings.send_diagnostics:
            self.diagnostics.request_upload()

        self.CreateStatusBar(2)
        self.SetStatusWidths([-3, -2])
        self._build_menu()
        self._build_panels()
        self._build_accelerators()
        self.notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._on_page_changed)
        self.Bind(wx.EVT_ACTIVATE, self._on_frame_activate)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.apply_font()
        self.update_device_status()
        self.log("Aplicativo iniciado. Use F1 para ajuda e atalhos.", "info")
        if start_simulated:
            wx.CallAfter(self.connect_device, None, True)
        if getattr(sys, "frozen", False):
            wx.CallAfter(self.start_update_check, False)

    def _build_menu(self) -> None:
        self.ID_OPEN = wx.NewIdRef()
        self.ID_SAVE = wx.NewIdRef()
        self.ID_EXPORT_CSV = wx.NewIdRef()
        self.ID_EXPORT_TXT = wx.NewIdRef()
        self.ID_EXPORT_S1P = wx.NewIdRef()
        self.ID_QUIT = wx.NewIdRef()
        self.ID_START = wx.NewIdRef()
        self.ID_CANCEL = wx.NewIdRef()
        self.ID_FOCUS_RESULTS = wx.NewIdRef()
        self.ID_FOCUS_MARKERS = wx.NewIdRef()
        self.ID_NEW_MARKER = wx.NewIdRef()
        self.ID_HISTORY = wx.NewIdRef()
        self.ID_HELP = wx.NewIdRef()
        self.ID_ABOUT = wx.NewIdRef()
        self.ID_CAL_STATUS = wx.NewIdRef()
        self.ID_CHECK_UPDATES = wx.NewIdRef()
        self.ID_SD_CARD = wx.NewIdRef()
        self.ID_DIAGNOSTICS = wx.NewIdRef()
        self.ID_CONNECT = wx.NewIdRef()
        self.ID_DISCONNECT = wx.NewIdRef()

        menu_bar = wx.MenuBar()

        file_menu = wx.Menu()
        file_menu.Append(self.ID_OPEN, "&Abrir medição...\tCtrl+O")
        file_menu.Append(self.ID_SAVE, "&Salvar medição...\tCtrl+S")
        file_menu.AppendSeparator()
        file_menu.Append(self.ID_CONNECT, "Conectar equipamento\tCtrl+Shift+C")
        file_menu.Append(self.ID_DISCONNECT, "Desconectar equipamento\tCtrl+Shift+D")
        file_menu.AppendSeparator()
        file_menu.Append(self.ID_EXPORT_CSV, "Exportar CSV...")
        file_menu.Append(self.ID_EXPORT_TXT, "Exportar TXT...")
        file_menu.Append(self.ID_EXPORT_S1P, "Exportar Touchstone .s1p...")
        file_menu.AppendSeparator()
        file_menu.Append(self.ID_QUIT, "Sair\tCtrl+Q")
        menu_bar.Append(file_menu, "&Arquivo")

        measure_menu = wx.Menu()
        measure_menu.Append(self.ID_START, "Iniciar varredura\tF5")
        measure_menu.Append(self.ID_CANCEL, "Cancelar operação\tEsc")
        measure_menu.AppendSeparator()
        measure_menu.Append(self.ID_FOCUS_RESULTS, "Ir para resultados\tF6")
        menu_bar.Append(measure_menu, "&Medição")

        marker_menu = wx.Menu()
        marker_menu.Append(self.ID_NEW_MARKER, "Criar marcador no ponto atual\tCtrl+M")
        marker_menu.Append(self.ID_FOCUS_MARKERS, "Ir para marcadores\tF7")
        menu_bar.Append(marker_menu, "&Marcadores")

        tools_menu = wx.Menu()
        tools_menu.Append(self.ID_HISTORY, "Abrir histórico de eventos\tCtrl+L")
        tools_menu.Append(self.ID_CAL_STATUS, "Consultar estado da calibração")
        tools_menu.Append(self.ID_SD_CARD, "Abrir cartão SD do NanoVNA...")
        tools_menu.Append(self.ID_DIAGNOSTICS, "Diagnóstico e relatórios de erro...")
        tools_menu.Append(self.ID_CHECK_UPDATES, "Verificar atualizações...")
        menu_bar.Append(tools_menu, "&Ferramentas")

        help_menu = wx.Menu()
        help_menu.Append(self.ID_HELP, "Ajuda e atalhos\tF1")
        help_menu.Append(self.ID_ABOUT, "Sobre")
        menu_bar.Append(help_menu, "A&juda")

        self.SetMenuBar(menu_bar)

        self.Bind(wx.EVT_MENU, self._on_open, id=self.ID_OPEN)
        self.Bind(wx.EVT_MENU, self._on_save, id=self.ID_SAVE)
        self.Bind(wx.EVT_MENU, self._on_connect_menu, id=self.ID_CONNECT)
        self.Bind(wx.EVT_MENU, self._on_disconnect_menu, id=self.ID_DISCONNECT)
        self.Bind(wx.EVT_MENU, self._on_export_csv, id=self.ID_EXPORT_CSV)
        self.Bind(wx.EVT_MENU, self._on_export_txt, id=self.ID_EXPORT_TXT)
        self.Bind(wx.EVT_MENU, self._on_export_s1p, id=self.ID_EXPORT_S1P)
        self.Bind(wx.EVT_MENU, self._on_quit, id=self.ID_QUIT)
        self.Bind(wx.EVT_MENU, self._on_start_from_menu, id=self.ID_START)
        self.Bind(wx.EVT_MENU, self._on_cancel_from_menu, id=self.ID_CANCEL)
        self.Bind(wx.EVT_MENU, self._on_focus_results, id=self.ID_FOCUS_RESULTS)
        self.Bind(wx.EVT_MENU, self._on_focus_markers, id=self.ID_FOCUS_MARKERS)
        self.Bind(wx.EVT_MENU, self._on_new_marker, id=self.ID_NEW_MARKER)
        self.Bind(wx.EVT_MENU, self._on_focus_history, id=self.ID_HISTORY)
        self.Bind(wx.EVT_MENU, self._on_help, id=self.ID_HELP)
        self.Bind(wx.EVT_MENU, self._on_about, id=self.ID_ABOUT)
        self.Bind(wx.EVT_MENU, self._on_cal_status_menu, id=self.ID_CAL_STATUS)
        self.Bind(wx.EVT_MENU, self._on_check_updates, id=self.ID_CHECK_UPDATES)
        self.Bind(wx.EVT_MENU, self._on_sd_card_menu, id=self.ID_SD_CARD)
        self.Bind(wx.EVT_MENU, self._on_diagnostics_menu, id=self.ID_DIAGNOSTICS)

    def _build_panels(self) -> None:
        self.notebook = wx.Notebook(self)
        self.equipment_panel = EquipmentPanel(self.notebook, self)
        self.measurement_panel = MeasurementPanel(self.notebook, self)
        self.results_panel = ResultsPanel(self.notebook, self)
        self.markers_panel = MarkersPanel(self.notebook, self)
        self.antenna_panel = AntennaPanel(self.notebook, self)
        self.s21_panel = S21Panel(self.notebook, self)
        self.calibration_panel = CalibrationPanel(self.notebook, self)
        self.tools_panel = ToolsPanel(self.notebook, self)
        self.history_panel = HistoryPanel(self.notebook, self)
        self.settings_panel = SettingsPanel(self.notebook, self)

        for label, panel in (
            ("Equipamento", self.equipment_panel),
            ("Medição", self.measurement_panel),
            ("Resultados", self.results_panel),
            ("Marcadores", self.markers_panel),
            ("Antenas", self.antenna_panel),
            ("S21", self.s21_panel),
            ("Calibração", self.calibration_panel),
            ("Ferramentas", self.tools_panel),
            ("Histórico", self.history_panel),
            ("Configurações", self.settings_panel),
        ):
            self.notebook.AddPage(panel, label)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.notebook, 1, wx.EXPAND)
        self.SetSizer(sizer)

    def _build_accelerators(self) -> None:
        entries = [
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("O"), self.ID_OPEN),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("S"), self.ID_SAVE),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("Q"), self.ID_QUIT),
            wx.AcceleratorEntry(
                wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord("C"), self.ID_CONNECT
            ),
            wx.AcceleratorEntry(
                wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord("D"), self.ID_DISCONNECT
            ),
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_F5, self.ID_START),
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_ESCAPE, self.ID_CANCEL),
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_F6, self.ID_FOCUS_RESULTS),
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_F7, self.ID_FOCUS_MARKERS),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("M"), self.ID_NEW_MARKER),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("L"), self.ID_HISTORY),
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_F1, self.ID_HELP),
        ]
        self.SetAcceleratorTable(wx.AcceleratorTable(entries))

    def log(self, message: str, category: str = "info") -> None:
        if self._closing:
            return
        timestamp = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        self.history.append((timestamp, category, message))
        if category == "erro":
            logging.error("%s", message)
        elif category == "aviso":
            logging.warning("%s", message)
        if hasattr(self, "history_panel"):
            self.history_panel.refresh()
        level = self.settings.announce_level
        announce = (
            category == "erro"
            or (category == "aviso" and level in ("normal", "curto"))
            or (category == "info" and level == "normal")
        )
        if announce:
            self.SetStatusText(message, 0)

    def _controller_log(self, message: str, category: str = "info") -> None:
        if self._closing:
            return
        wx.CallAfter(self.log, message, category)

    def set_status_message(self, message: str) -> None:
        self.SetStatusText(message, 0)

    def update_device_status(self) -> None:
        if self.controller.is_connected and self.controller.device_info:
            info = self.controller.device_info
            port = self.controller.connected_port or ""
            self.SetStatusText(
                f"{info.model} | firmware {info.firmware} | {port}", 1
            )
        else:
            self.SetStatusText("Desconectado", 1)

    def report_error(
        self,
        category: str,
        module: str,
        description: str,
        stack_trace: str = "",
    ) -> None:
        try:
            self.diagnostics.submit_error(
                category,
                module,
                description,
                stack_trace,
                simulated=self.diagnostics.simulated,
                auto_upload=bool(self.settings.send_diagnostics),
            )
        except Exception:
            pass

    @staticmethod
    def _looks_like_input_validation(message: str) -> bool:
        text = (message or "").strip().lower()
        prefixes = (
            "aguarde a varredura",
            "conecte o equipamento",
            "não há medição",
            "não há porta",
            "selecione ",
            "informe ",
            "z0 inválido",
            "o nome do marcador",
            "quantidade de pontos",
            "frequência inválida",
            "valor inválido",
            "casas decimais inválidas",
            "faixa de frequência inválida",
            "parâmetros inválidos",
        )
        return text.startswith(prefixes)

    def show_error(self, message: str) -> None:
        self.log(f"Erro: {message}", "erro")
        if not self._looks_like_input_validation(message):
            # Todo erro mostrado ao usuário é enviado automaticamente ao GitHub.
            self.report_error("app_error", "ui", message)
        wx.MessageBox(message, "Erro", wx.OK | wx.ICON_ERROR, self)

    def connect_device(self, port: str | None, simulated: bool) -> None:
        if self._closing:
            return
        if self._connecting:
            self.log("Uma conexão já está em andamento.", "aviso")
            return
        if self.cancel_event is not None:
            self.show_error(
                "Aguarde a varredura terminar ou cancele antes de reconectar."
            )
            return
        if not simulated:
            normalized = normalize_serial_port(port)
            if normalized is None:
                self.show_error(serial_port_error(port))
                return
            port = normalized
        self._connecting = True
        self.equipment_panel.set_busy(True)
        self.measurement_panel.set_status("Conectando ao equipamento...")
        self.log(
            "Conectando ao simulador..." if simulated else f"Conectando à porta {port}...",
            "info",
        )

        def work() -> None:
            try:
                if simulated:
                    info = self.controller.connect_simulated()
                else:
                    if not port:
                        raise ValueError("Nenhuma porta serial selecionada.")
                    info = self.controller.connect_serial(port)
            except Exception as exc:
                wx.CallAfter(self._connect_failed, str(exc))
            else:
                wx.CallAfter(self._connect_done, info)

        threading.Thread(target=work, daemon=True, name="vna-connect").start()

    def _connect_done(self, info) -> None:
        if self._closing:
            return
        self._connecting = False
        capabilities = self.controller.capabilities
        port = self.controller.connected_port or ""
        self.equipment_panel.set_busy(False)
        self.equipment_panel.set_connected(True)
        self.equipment_panel.update_device(info, capabilities, port)
        self.equipment_panel.start_battery_read()
        self.measurement_panel.update_capabilities(capabilities)
        self.measurement_panel.set_connected(True)
        self.measurement_panel.set_status(
            "Conectado. Configure a faixa e inicie a varredura."
        )
        self.calibration_panel.set_connected(
            True, info, capabilities.supports_cal_status, port
        )
        self.s21_panel.set_connected(True)
        self.update_device_status()
        baudrate = getattr(self.controller.transport, "baudrate", None)
        transport_text = (
            f"USB serial a {baudrate} baud" if baudrate else "simulador"
        )
        self.log(
            f"Conectado: {info.model}; firmware {info.firmware}; porta {port}; "
            f"transporte {transport_text}.",
            "info",
        )
        for note in capabilities.notes:
            self.log(note, "aviso" if not capabilities.validated else "info")
        self.notebook.SetSelection(PAGE_MEASUREMENT)

    def _connect_failed(self, message: str) -> None:
        if self._closing:
            return
        self._connecting = False
        self.equipment_panel.set_busy(False)
        self.equipment_panel.set_connected(False)
        self.measurement_panel.set_status("Falha na conexão.")
        self.update_device_status()
        self.show_error(message)

    def disconnect_device(self) -> None:
        if self._connecting:
            self.log(
                "Aguarde a tentativa de conexão terminar antes de desconectar.",
                "aviso",
            )
            return
        if self.cancel_event is not None:
            self.cancel_scan()
        self.controller.disconnect()
        self.equipment_panel.set_connected(False)
        self.equipment_panel.clear_device()
        self.measurement_panel.reset_capabilities()
        self.measurement_panel.set_connected(False)
        self.calibration_panel.set_connected(False, None, port="")
        self.calibration_panel.set_result(
            "O estado bruto reportado pelo firmware aparecerá aqui."
        )
        self.s21_panel.set_connected(False)
        self.update_device_status()
        self.log("Equipamento desconectado.", "info")

    def start_scan(self, config: SweepConfig) -> None:
        if self._closing:
            return
        if not self.controller.is_connected:
            self.show_error("Conecte o equipamento antes de iniciar a varredura.")
            return
        if self.cancel_event is not None:
            self.log("Já existe uma varredura em andamento.", "aviso")
            return
        self.cancel_event = threading.Event()
        self._scan_generation += 1
        generation = self._scan_generation
        self.measurement_panel.set_scanning(True)
        self.measurement_panel.set_status(
            f"Varrendo de {config.start_hz / 1e6:.6f} MHz a "
            f"{config.stop_hz / 1e6:.6f} MHz com {config.points} pontos..."
        )
        self.log(
            "Varredura solicitada: "
            f"{config.start_hz / 1e6:.6f} a {config.stop_hz / 1e6:.6f} MHz, "
            f"{config.points} pontos.",
            "info",
        )
        cancel = self.cancel_event

        def work() -> None:
            try:
                measurement = self.controller.scan(
                    config,
                    progress=lambda message: wx.CallAfter(
                        self._scan_progress, generation, message
                    ),
                    cancel=cancel,
                )
            except OperationCancelled:
                wx.CallAfter(self._scan_cancelled, generation)
            except Exception as exc:
                wx.CallAfter(self._scan_failed, generation, str(exc))
            else:
                wx.CallAfter(self._scan_finished, generation, measurement)

        threading.Thread(target=work, daemon=True, name="vna-scan").start()

    def _is_current_scan(self, generation: int) -> bool:
        return not self._closing and generation == self._scan_generation

    def _scan_progress(self, generation: int, message: str) -> None:
        if not self._is_current_scan(generation):
            return
        self.measurement_panel.set_status(message)
        self.log(message, "info")

    def _scan_finished(self, generation: int, measurement: Measurement) -> None:
        if not self._is_current_scan(generation):
            return
        self.cancel_event = None
        self.measurement_panel.set_scanning(False)
        self.set_measurement(measurement)
        best = min_swr_point(measurement.points)
        message = f"Varredura concluída com {len(measurement.points)} pontos."
        self.notebook.SetSelection(PAGE_RESULTS)
        if best is not None:
            point, swr = best
            message += (
                f" Menor ROE {format_swr(swr)} em "
                f"{point.frequency_hz / 1e6:.6f} MHz."
            )
            self.results_panel.select_frequency(point.frequency_hz)
        else:
            self.results_panel.focus_list()
        message += (
            " Resumo e detalhes técnicos organizados na aba Resultados."
        )
        self.measurement_panel.set_status(message)
        self.log(message, "info")

    def _scan_failed(self, generation: int, message: str) -> None:
        if not self._is_current_scan(generation):
            return
        self.cancel_event = None
        self.measurement_panel.set_scanning(False)
        if not self.controller.is_connected:
            self.measurement_panel.set_status(
                "Equipamento desconectado durante a varredura. "
                "Nenhum resultado parcial foi aceito."
            )
            self.log(
                f"Varredura interrompida pela desconexão: {message}", "aviso"
            )
            return
        self.measurement_panel.set_status("A varredura falhou.")
        self.show_error(message)

    def _scan_cancelled(self, generation: int) -> None:
        if not self._is_current_scan(generation):
            return
        self.cancel_event = None
        self.measurement_panel.set_scanning(False)
        self.measurement_panel.set_status(
            "Varredura cancelada. Nenhum resultado parcial foi aproveitado."
        )
        self.log(
            "Varredura cancelada pelo usuário. Nenhum resultado parcial foi "
            "aproveitado.",
            "aviso",
        )

    def cancel_scan(self) -> None:
        if self.cancel_event is None:
            self.log("Não há operação em andamento para cancelar.", "info")
            return
        self.cancel_event.set()
        self.cancel_event = None
        self._scan_generation += 1
        self.measurement_panel.set_scanning(False)
        self.measurement_panel.set_status(
            "Varredura cancelada. Nenhum resultado parcial será aproveitado."
        )
        self.log(
            "Cancelamento solicitado. Nenhum resultado parcial será "
            "aproveitado.",
            "aviso",
        )

    def set_measurement(self, measurement: Measurement) -> None:
        self.measurement = measurement
        self.controller.measurement = measurement
        self.controller.markers = measurement.markers
        self.selected_point = None
        self.results_panel.populate(measurement)
        self.markers_panel.set_measurement(measurement)
        self.antenna_panel.set_measurement(measurement)

    def set_selected_point(self, point: SweepPoint | None, text: str) -> None:
        self.selected_point = point

    def create_marker_at_selected(self) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para criar marcador.")
            return
        if self.selected_point is None:
            self.show_error(
                "Selecione um ponto na aba Resultados antes de criar o marcador."
            )
            return
        try:
            marker = self.controller.create_marker_at_point(
                self.selected_point.frequency_hz
            )
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.markers_panel.update_markers()
        self.log(
            format_marker(
                marker, self.measurement, self.settings.decimal_places
            ),
            "info",
        )

    def create_marker_from_frequency(self, frequency_hz: int, interpolate: bool) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para criar marcador.")
            return
        try:
            marker = self.controller.create_marker(
                frequency_hz, interpolate=interpolate
            )
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.markers_panel.update_markers()
        self.log(
            format_marker(
                marker, self.measurement, self.settings.decimal_places
            ),
            "info",
        )

    def remove_marker(self, marker_id: int) -> None:
        try:
            self.controller.remove_marker(marker_id)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.markers_panel.update_markers()

    def rename_marker(self, marker_id: int, name: str) -> None:
        if not name:
            self.show_error("O nome do marcador não pode ficar vazio.")
            return
        try:
            self.controller.rename_marker(marker_id, name)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.markers_panel.update_markers()

    def goto_marker(self, marker: Marker) -> None:
        self.notebook.SetSelection(PAGE_RESULTS)
        self.results_panel.select_frequency(marker.frequency_hz)

    def read_calibration_status(self) -> None:
        if not self.controller.is_connected:
            self.show_error("Conecte o equipamento para consultar a calibração.")
            return
        if not (
            self.controller.capabilities
            and self.controller.capabilities.supports_cal_status
        ):
            self.show_error(
                "O firmware não confirmou suporte à consulta de estado da "
                "calibração. Nada foi enviado ao equipamento."
            )
            return
        if self.cancel_event is not None:
            self.show_error(
                "Aguarde a varredura terminar antes de consultar a calibração."
            )
            return
        self.calibration_panel.set_result("Consultando estado da calibração...")

        def work() -> None:
            try:
                status = self.controller.read_cal_status()
            except Exception as exc:
                wx.CallAfter(
                    self._calibration_result, f"Erro: {exc}"
                )
                wx.CallAfter(self.log, f"Erro ao consultar calibração: {exc}", "erro")
            else:
                text = (
                    "Estado bruto reportado pelo firmware:\n"
                    f"{status}\n\n"
                    "Este texto não confirma que uma nova calibração foi concluída "
                    "nem substitui a validação da sequência de calibração."
                )
                wx.CallAfter(self._calibration_result, text)
                wx.CallAfter(
                    self.log,
                    f"Estado de calibração consultado: {status}",
                    "info",
                )

        threading.Thread(target=work, daemon=True, name="vna-cal").start()

    def _calibration_result(self, text: str) -> None:
        if self._closing:
            return
        self.calibration_panel.set_result(text)

    def apply_settings(
        self,
        decimals: int,
        z0: float,
        font_size: int,
        announce_level: str,
        font_color: str = "auto",
        auto_contrast: bool = True,
        show_analysis_graph: bool = False,
        send_diagnostics: bool | None = None,
        displayed_result_fields: tuple[str, ...] | None = None,
    ) -> None:
        if not math.isfinite(z0) or z0 <= 0:
            self.show_error("Z0 inválido. Use um número positivo, por exemplo 50.")
            return
        self.settings.decimal_places = max(0, min(9, int(decimals)))
        self.settings.z0 = float(z0)
        self.settings.font_size = max(8, min(36, int(font_size)))
        self.settings.announce_level = (
            announce_level
            if announce_level in ("normal", "curto", "nenhum")
            else "normal"
        )
        self.settings.font_color = (
            font_color if font_color in FONT_COLOR_KEYS else "auto"
        )
        self.settings.auto_contrast = bool(auto_contrast)
        self.settings.show_analysis_graph = bool(show_analysis_graph)
        if displayed_result_fields is not None:
            normalized_fields = normalize_result_fields(displayed_result_fields)
            if normalized_fields:
                self.settings.displayed_result_fields = normalized_fields
        if send_diagnostics is not None:
            self.settings.send_diagnostics = bool(send_diagnostics)
            if self.settings.send_diagnostics:
                self.diagnostics.request_upload()
        try:
            self.controller.save_settings()
        except Exception as exc:
            self.show_error(str(exc))
        if self.measurement is not None:
            self.measurement.z0 = self.settings.z0
            self.results_panel.populate(self.measurement)
            self.markers_panel.update_markers()
        self.apply_font()
        self.antenna_panel.refresh_graph_visibility()
        self.log(
            f"Configurações aplicadas: {self.settings.decimal_places} casas "
            f"decimais, Z0 {self.settings.z0:g} Ω, fonte "
            f"{self.settings.font_size}, cor {self.settings.font_color}, "
            f"auto-contraste {'ligado' if self.settings.auto_contrast else 'desligado'}, "
            f"gráfico {'ligado' if self.settings.show_analysis_graph else 'desligado'}, "
            f"campos dos resultados: {selected_fields_summary(self.settings.displayed_result_fields)} "
            f"Relatórios automáticos {'ligados' if self.settings.send_diagnostics else 'desligados'}.",
            "info",
        )

    def apply_font(self) -> None:
        font = wx.Font(
            self.settings.font_size,
            wx.FONTFAMILY_DEFAULT,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
        )
        fg, bg = resolve_display_colors(
            self.settings.font_color, self.settings.auto_contrast
        )
        self.SetFont(font)
        self._apply_font_recursive(self, font, fg, bg)
        self.Layout()
        for panel in (
            self.measurement_panel,
            self.calibration_panel,
            self.settings_panel,
            self.antenna_panel,
        ):
            rewrap = getattr(panel, "rewrap_text", None)
            if callable(rewrap):
                rewrap()

    def _apply_font_recursive(
        self,
        window: wx.Window,
        font: wx.Font,
        foreground: wx.Colour | None = None,
        background: wx.Colour | None = None,
    ) -> None:
        window.SetFont(font)
        if foreground is None:
            window.SetForegroundColour(
                wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)
            )
        else:
            window.SetForegroundColour(foreground)
        if background is None:
            window.SetBackgroundColour(
                wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
            )
        else:
            window.SetBackgroundColour(background)
        for child in window.GetChildren():
            self._apply_font_recursive(child, font, foreground, background)

    def _remember_directory(self, path: str) -> None:
        import os

        self.settings.last_directory = os.path.dirname(path)
        try:
            self.controller.save_settings()
        except Exception:
            pass

    def ask_open_measurement(self) -> str | None:
        dialog = wx.FileDialog(
            self,
            "Abrir medição",
            defaultDir=self.settings.last_directory,
            wildcard="Medições (*.json)|*.json|Todos os arquivos (*.*)|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        self._remember_directory(path)
        return path

    def ask_save_path(self, default_name: str, wildcard: str) -> str | None:
        dialog = wx.FileDialog(
            self,
            "Salvar",
            defaultDir=self.settings.last_directory,
            defaultFile=default_name,
            wildcard=wildcard,
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        self._remember_directory(path)
        return path

    def _default_name(self, extension: str) -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"medicao_{stamp}.{extension}"

    def _on_open(self, event: wx.CommandEvent) -> None:
        path = self.ask_open_measurement()
        if not path:
            return
        try:
            measurement = self.controller.load_measurement(path)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.set_measurement(measurement)
        self.notebook.SetSelection(PAGE_RESULTS)
        self.log(
            f"Medição carregada: {path}; {len(measurement.points)} pontos.",
            "info",
        )

    def _on_save(self, event: wx.CommandEvent) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para salvar.")
            return
        path = self.ask_save_path(
            self._default_name("json"),
            "Medição (*.json)|*.json|Todos os arquivos (*.*)|*.*",
        )
        if not path:
            return
        try:
            self.controller.save_measurement(path)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self.log(f"Medição salva em {path}.", "info")

    def _on_export_csv(self, event: wx.CommandEvent) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para exportar.")
            return
        path = self.ask_save_path(
            self._default_name("csv"),
            "CSV (*.csv)|*.csv|Todos os arquivos (*.*)|*.*",
        )
        if not path:
            return
        try:
            self.controller.export_csv(path)
        except Exception as exc:
            self.show_error(str(exc))

    def _on_export_txt(self, event: wx.CommandEvent) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para exportar.")
            return
        path = self.ask_save_path(
            self._default_name("txt"),
            "Texto (*.txt)|*.txt|Todos os arquivos (*.*)|*.*",
        )
        if not path:
            return
        try:
            self.controller.export_txt(path)
        except Exception as exc:
            self.show_error(str(exc))

    def _on_export_s1p(self, event: wx.CommandEvent) -> None:
        if self.measurement is None:
            self.show_error("Não há medição para exportar.")
            return
        path = self.ask_save_path(
            self._default_name("s1p"),
            "Touchstone (*.s1p)|*.s1p|Todos os arquivos (*.*)|*.*",
        )
        if not path:
            return
        try:
            self.controller.export_touchstone(path)
        except Exception as exc:
            self.show_error(str(exc))

    def _on_quit(self, event: wx.CommandEvent) -> None:
        self.Close()

    def _refresh_ports_if_idle(self) -> None:
        if self._closing or self._connecting or self.controller.is_connected:
            return
        if self.equipment_panel.simulated_check.GetValue():
            return
        self.equipment_panel.refresh_ports(announce=False)

    def _on_page_changed(self, event: wx.BookCtrlEvent) -> None:
        event.Skip()
        if event.GetSelection() == PAGE_EQUIPMENT:
            self._refresh_ports_if_idle()

    def _on_frame_activate(self, event: wx.ActivateEvent) -> None:
        event.Skip()
        if event.GetActive():
            self._refresh_ports_if_idle()

    def _on_connect_menu(self, event: wx.CommandEvent) -> None:
        if self.controller.is_connected:
            self.notebook.SetSelection(PAGE_EQUIPMENT)
            self.log(
                "O equipamento já está conectado. Desconecte antes de conectar "
                "novamente.",
                "info",
            )
            return
        simulated = self.equipment_panel.simulated_check.GetValue()
        if not simulated:
            self._refresh_ports_if_idle()
        port = self.equipment_panel.selected_port()
        if not simulated and not port:
            self.show_error(
                serial_port_error(self.equipment_panel.port_choice.GetValue())
            )
            self.notebook.SetSelection(PAGE_EQUIPMENT)
            self.equipment_panel.port_choice.SetFocus()
            return
        self.connect_device(port, simulated)

    def _on_disconnect_menu(self, event: wx.CommandEvent) -> None:
        if self._connecting:
            self.log(
                "A conexão está em andamento; aguarde a conclusão.", "aviso"
            )
            return
        if not self.controller.is_connected:
            self.log("O equipamento já está desconectado.", "info")
            return
        self.disconnect_device()

    def _on_start_from_menu(self, event: wx.CommandEvent) -> None:
        if self.cancel_event is not None:
            return
        self.notebook.SetSelection(PAGE_MEASUREMENT)
        try:
            config = self.measurement_panel.build_config()
        except ValueError as exc:
            self.show_error(str(exc))
            return
        self.start_scan(config)

    def _on_cancel_from_menu(self, event: wx.CommandEvent) -> None:
        self.cancel_scan()

    def _on_focus_results(self, event: wx.CommandEvent) -> None:
        self.notebook.SetSelection(PAGE_RESULTS)
        self.results_panel.focus_list()

    def _on_focus_markers(self, event: wx.CommandEvent) -> None:
        self.notebook.SetSelection(PAGE_MARKERS)
        self.markers_panel.focus_list()

    def _on_new_marker(self, event: wx.CommandEvent) -> None:
        self.create_marker_at_selected()

    def _on_focus_history(self, event: wx.CommandEvent) -> None:
        self.notebook.SetSelection(PAGE_HISTORY)
        self.history_panel.focus_text()

    def _on_cal_status_menu(self, event: wx.CommandEvent) -> None:
        self.notebook.SetSelection(PAGE_CALIBRATION)
        self.read_calibration_status()

    def _on_sd_card_menu(self, event: wx.CommandEvent) -> None:
        self.open_sd_card_dialog()

    def _on_diagnostics_menu(self, event: wx.CommandEvent) -> None:
        self.open_diagnostics_dialog()

    def open_diagnostics_dialog(self) -> None:
        from .diagnostics_dialog import DiagnosticsDialog

        dialog = DiagnosticsDialog(self, self)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def open_sd_card_dialog(self) -> None:
        from .sd_card_dialog import SdCardDialog

        dialog = SdCardDialog(self, self)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def open_calibration_assistant(self) -> None:
        if not self.controller.is_connected:
            self.show_error(
                "Conecte o equipamento antes de abrir o assistente de calibração."
            )
            return
        if self.cancel_event is not None:
            self.show_error(
                "Aguarde a varredura terminar antes de calibrar."
            )
            return
        from .calibration_wizard_dialog import CalibrationAssistantDialog

        dialog = CalibrationAssistantDialog(self, self)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        self.calibration_panel.refresh_records()

    def open_calibration_recall_dialog(self) -> None:
        if not self.controller.is_connected:
            self.show_error(
                "Conecte o equipamento antes de recuperar a calibração."
            )
            return
        if self.cancel_event is not None:
            self.show_error(
                "Aguarde a varredura terminar antes de recuperar a calibração."
            )
            return
        from .calibration_recall_dialog import CalibrationRecallDialog

        dialog = CalibrationRecallDialog(self, self)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def _on_help(self, event: wx.CommandEvent) -> None:
        text = (
            "Ajuda rápida do VNA Acessível\n\n"
            "Fluxo básico:\n"
            "1. Na aba Equipamento, atualize a lista, escolha a porta ou digite o "
            "nome dela (por exemplo, COM5) e conecte. Se a porta aparecer travada "
            "ou errada, digite o nome correto no campo Porta serial. "
            "Para testar sem hardware, marque Usar simulador.\n"
            "2. Na aba Medição, o Assistente de calibração e Recuperar "
            "calibração ficam em destaque. Informe início, fim e pontos e "
            "pressione F5 para varrer.\n"
            "3. Na aba Resultados, percorra os pontos com as setas. O ponto "
            "selecionado é descrito no campo de detalhes.\n"
            "4. Crie marcadores com Ctrl+M ou pela frequência.\n"
            "5. Use a aba Antenas para analisar menor ROE, frequência-alvo, "
            "largura de banda automática, fator Q estimado, frequência com X = 0, "
            "pico e largura de banda de S21. Em Configurações > Exibição, "
            "ligue Mostrar gráfico da análise (desligado por padrão) para ver o "
            "gráfico simples de ROE × frequência na aba Antenas. S21, atraso "
            "de grupo e largura de "
            "banda de S21 só são válidos com calibração de 2 portas na faixa medida.\n"
            "6. Para medir transmissão entre as portas 1 e 2, use a aba S21. "
            "O atraso de grupo aparece nos pontos e marcadores quando há S21.\n"
            "7. Para calibrar, use o Assistente de calibração em destaque na aba "
            "Medição ou na aba Calibração. Toda a calibração é feita dentro do "
            "assistente, que informa qual conector usar na Porta 1 e na Porta 2. "
            "Escolha OSL de 1 porta ou OSL + THRU + ISOLN de 2 portas. O slot "
            "de memória (0 a 4) é pedido somente na última etapa, ao salvar. "
            "O assistente confere o estado após cada etapa e exige ROE máxima de "
            "até 1,50:1 na carga de 50 Ω na Porta 1 para aprovar a conferência em "
            "hardware real. No simulador, a conferência física não é feita. "
            "Para usar uma calibração salva, use Recuperar calibração na aba "
            "Medição.\n"
            "8. Na aba Equipamento, o botão Ler bateria consulta vbat e mostra a "
            "tensão e a estimativa de carga Li-ion, ou não disponível.\n"
            "9. Em Ferramentas > Abrir cartão SD do NanoVNA, liste, baixe e exclua "
            "arquivos do microSD. O console USB do firmware 1.2.44 tem sd_list, "
            "sd_read e sd_delete, mas não tem sd_write: para salvar, abrir ou "
            "carregar .cal, use o menu SD CARD do próprio NanoVNA.\n"
            "10. Salve com Ctrl+S e exporte CSV, TXT ou Touchstone pelo menu Arquivo.\n\n"
            "Atalhos:\n"
            "Ctrl+O abrir; Ctrl+S salvar; Ctrl+Shift+C conectar; "
            "Ctrl+Shift+D desconectar; F5 medir; Esc cancelar; "
            "F6 resultados; F7 marcadores; Ctrl+M novo marcador; "
            "Ctrl+L histórico; F1 ajuda.\n\n"
            "Atualizações: use o menu Ferramentas > Verificar atualizações. "
            "Na versão instalada, o programa verifica sozinho ao abrir e oferece "
            "instalar a versão nova pelo GitHub Releases.\n\n"
            "Acessibilidade: todas as tarefas essenciais funcionam por teclado, "
            "sem mouse. Mensagens importantes ficam no Histórico.\n\n"
            "Segurança: o NanoVNA não é instrumento de alta potência. Não conecte "
            "a saída de um transmissor diretamente ao equipamento. Desconecte "
            "cabos e antenas quando não estiver medindo.\n\n"
            "Calibração: toda a coleta, finalização e salvamento é feita no "
            "assistente guiado; o slot de memória é escolhido no final. A "
            "recuperação de um slot salvo fica na aba Medição. Os registros "
            "locais dos slots 0 a 4 aparecem na aba Calibração. Validação das "
            "funções novas com hardware real do NanoVNA-H4 ainda é necessária.\n\n"
            "Exibição: em Configurações > Exibição para baixa visão ajuste o "
            "tamanho da fonte, a cor da fonte, o auto-contraste e ligue ou "
            "desligue o gráfico simples da análise.\n\n"
            "Compatibilidade: os modelos com console de texto, como NanoVNA-H, "
            "H4 e F, são compatíveis; o NanoVNA-H4 com firmware 1.2.44 foi "
            "validado em hardware real. Modelos com protocolo binário, como "
            "NanoVNA V2, S-A-A-2, LiteVNA e VNA6000, não são suportados.\n\n"
            "Limitações: TDR e Bluetooth não são implementados nem simulados "
            "sem validação de hardware e protocolo."
        )
        wx.MessageBox(text, "Ajuda e atalhos", wx.OK | wx.ICON_INFORMATION, self)

    def _on_check_updates(self, event: wx.CommandEvent) -> None:
        self.start_update_check(manual=True)

    def start_update_check(self, manual: bool = False) -> None:
        if self._closing:
            return
        if self._update_checking:
            if manual:
                self.log("Já existe uma verificação de atualização em andamento.", "info")
            return
        self._update_checking = True
        if manual:
            self.log("Verificando atualizações...", "info")

        def work() -> None:
            try:
                info = updater.check_for_update()
            except Exception as exc:
                wx.CallAfter(self._update_check_failed, str(exc), manual)
            else:
                wx.CallAfter(self._update_check_done, info, manual)

        threading.Thread(target=work, daemon=True, name="vna-update-check").start()

    def _update_check_failed(self, message: str, manual: bool) -> None:
        self._update_checking = False
        if self._closing:
            return
        if manual:
            self.show_error(f"Não foi possível verificar atualizações: {message}")
        else:
            self.log(f"Não foi possível verificar atualizações: {message}", "aviso")

    def _update_check_done(self, info, manual: bool) -> None:
        self._update_checking = False
        if self._closing:
            return
        if info is None:
            if manual:
                self.log(
                    f"O programa já está na versão mais recente ({APP_VERSION}).",
                    "info",
                )
                wx.MessageBox(
                    f"O programa já está na versão mais recente ({APP_VERSION}).",
                    "Atualizações",
                    wx.OK | wx.ICON_INFORMATION,
                    self,
                )
            return
        self.log(f"Nova versão {info.version} disponível.", "info")
        if manual:
            self.notebook.SetSelection(PAGE_TOOLS)
        dialog = _UpdateDialog(self, info, default_install=manual)
        try:
            result = dialog.ShowModal()
        finally:
            dialog.Destroy()
        if result == wx.ID_OK:
            self._start_update_download(info)

    def _start_update_download(self, info) -> None:
        if self._closing:
            return
        if self._update_downloading:
            self.log("Já existe um download de atualização em andamento.", "info")
            return
        self._update_downloading = True
        self.log(f"Baixando atualização {info.version}...", "info")

        def work() -> None:
            try:
                path = updater.download_update(info)
            except Exception as exc:
                wx.CallAfter(self._update_download_failed, str(exc))
            else:
                wx.CallAfter(self._update_download_done, path, info)

        threading.Thread(
            target=work, daemon=True, name="vna-update-download"
        ).start()

    def _update_download_failed(self, message: str) -> None:
        self._update_downloading = False
        if self._closing:
            return
        self.log(f"Falha na atualização: {message}", "erro")
        wx.MessageBox(
            f"Não foi possível baixar a atualização.\n\n{message}",
            "Atualizações",
            wx.OK | wx.ICON_ERROR,
            self,
        )

    def _update_download_done(self, path, info) -> None:
        self._update_downloading = False
        if self._closing:
            return
        if not getattr(sys, "frozen", False):
            self.log(f"Atualização {info.version} baixada em {path}.", "info")
            wx.MessageBox(
                f"Atualização {info.version} baixada em:\n{path}\n\n"
                "Para instalar, execute o arquivo baixado.",
                "Atualizações",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        try:
            updater.launch_update(path, updater.default_restart_executable())
        except Exception as exc:
            self._update_download_failed(str(exc))
            return
        self.log(
            f"Atualização {info.version} será instalada. "
            "O programa vai fechar e abrir de novo.",
            "info",
        )
        self.Close()

    def _on_about(self, event: wx.CommandEvent) -> None:
        wx.MessageBox(
            f"{APP_NAME}\nVersão {APP_VERSION}\n\n"
            "Aplicação acessível para operação de NanoVNA-H, H4 e F com console "
            "de texto, usando NVDA.\n"
            "Python 3 e wxPython.\n\n"
            "Requisitos condicionais permanecem sujeitos à validação com hardware.",
            "Sobre",
            wx.OK | wx.ICON_INFORMATION,
            self,
        )

    def _on_close(self, event: wx.CloseEvent) -> None:
        self._closing = True
        if self.cancel_event is not None:
            self.cancel_event.set()
        try:
            self.controller.disconnect()
        except Exception:
            pass
        try:
            self.controller.save_settings()
        except Exception:
            pass
        try:
            self.diagnostics.stop()
        except Exception:
            pass
        self.Destroy()
