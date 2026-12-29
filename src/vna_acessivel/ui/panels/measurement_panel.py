from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.models import DeviceCapabilities, SweepConfig
from ..util import format_mhz, parse_mhz, wrap_text_for_control

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class MeasurementPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._scanning = False
        self._connected = False
        self._build()
        self._set_default_range(76_000_000, 108_000_000)
        self.set_connected(False)

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        cal_box_ctrl = wx.StaticBox(self, label="Calibração do NanoVNA")
        cal_box = wx.StaticBoxSizer(cal_box_ctrl, wx.VERTICAL)
        self._cal_help_text = (
            "Faça a calibração guiada antes de medir. O assistente mostra "
            "qual conector usar em cada etapa e pergunta o slot de memória "
            "somente ao final. Para usar uma calibração já salva no "
            "aparelho, recupere pelo slot."
        )
        self.cal_help = wx.StaticText(cal_box_ctrl, label=self._cal_help_text)
        cal_box.Add(self.cal_help, 0, wx.EXPAND | wx.ALL, 8)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.assistant_button = wx.Button(
            cal_box_ctrl,
            label="Assistente de calibração",
            name="Abrir assistente de calibração",
        )
        self.assistant_button.SetName("Abrir assistente de calibração")
        self.assistant_button.SetMinSize((260, 44))
        self.recall_button = wx.Button(
            cal_box_ctrl,
            label="Recuperar calibração",
            name="Recuperar calibração salva no NanoVNA",
        )
        self.recall_button.SetName("Recuperar calibração salva no NanoVNA")
        self.recall_button.SetMinSize((240, 44))
        button_row.Add(self.assistant_button, 0, wx.RIGHT, 10)
        button_row.Add(self.recall_button, 0)
        cal_box.Add(button_row, 0, wx.ALL, 8)
        main.Add(cal_box, 0, wx.EXPAND | wx.ALL, 12)

        form_box_ctrl = wx.StaticBox(self, label="Varredura")
        form_box = wx.StaticBoxSizer(form_box_ctrl, wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=4, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        grid.AddGrowableCol(3, 1)

        self.start_field = self._add_field(
            form_box_ctrl, grid, "Início (MHz):", "Frequência inicial em MHz"
        )
        self.stop_field = self._add_field(
            form_box_ctrl, grid, "Fim (MHz):", "Frequência final em MHz"
        )
        points_label = wx.StaticText(form_box_ctrl, label="Pontos:")
        self.points_spin = wx.SpinCtrl(
            form_box_ctrl,
            min=2,
            max=1001,
            initial=101,
            name="Quantidade de pontos da varredura",
        )
        self.points_spin.SetName("Quantidade de pontos da varredura")
        grid.Add(points_label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.points_spin, 1, wx.EXPAND)
        form_box.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
        main.Add(form_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        action_row = wx.BoxSizer(wx.HORIZONTAL)
        self.start_button = wx.Button(
            self, label="Iniciar varredura (F5)", name="Iniciar varredura"
        )
        self.cancel_button = wx.Button(
            self, label="Cancelar (Esc)", name="Cancelar varredura"
        )
        self.cancel_button.Enable(False)
        self.start_button.Enable(False)
        action_row.Add(self.start_button, 0, wx.RIGHT, 8)
        action_row.Add(self.cancel_button, 0)
        main.Add(action_row, 0, wx.ALL, 12)

        self.status_text = wx.StaticText(
            self,
            label="Pronto. Conecte o equipamento e configure uma faixa.",
            name="Estado da varredura",
        )
        self.status_text.SetName("Estado da varredura")
        main.Add(self.status_text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        self.SetSizer(main)
        self.assistant_button.Bind(wx.EVT_BUTTON, self._on_open_assistant)
        self.recall_button.Bind(wx.EVT_BUTTON, self._on_recall)
        self.start_button.Bind(wx.EVT_BUTTON, self._on_start)
        self.cancel_button.Bind(wx.EVT_BUTTON, self._on_cancel)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self.rewrap_text()

    def rewrap_text(self) -> None:
        width = max(240, self.GetClientSize().width - 48)
        key = (width, self.cal_help.GetFont().GetPointSize())
        if getattr(self, "_wrap_key", None) == key:
            return
        self._wrap_key = key
        self.cal_help.SetLabel(
            wrap_text_for_control(self.cal_help, self._cal_help_text, width)
        )

    def _add_field(
        self, parent: wx.Window, grid: wx.FlexGridSizer, label: str, name: str
    ) -> wx.TextCtrl:
        text = wx.StaticText(parent, label=label)
        field = wx.TextCtrl(parent, name=name)
        field.SetName(name)
        grid.Add(text, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(field, 1, wx.EXPAND)
        return field

    def _set_default_range(self, start_hz: int, stop_hz: int) -> None:
        self.start_field.SetValue(format_mhz(start_hz))
        self.stop_field.SetValue(format_mhz(stop_hz))

    def _on_open_assistant(self, event: wx.CommandEvent) -> None:
        self.frame.open_calibration_assistant()

    def _on_recall(self, event: wx.CommandEvent) -> None:
        self.frame.open_calibration_recall_dialog()

    def _on_start(self, event: wx.CommandEvent) -> None:
        if self._scanning:
            return
        try:
            config = self.build_config()
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        self.frame.start_scan(config)

    def _on_cancel(self, event: wx.CommandEvent) -> None:
        self.frame.cancel_scan()

    def build_config(self) -> SweepConfig:
        start_hz = parse_mhz(self.start_field.GetValue(), "a frequência inicial")
        stop_hz = parse_mhz(self.stop_field.GetValue(), "a frequência final")
        points = self.points_spin.GetValue()
        return SweepConfig(start_hz=start_hz, stop_hz=stop_hz, points=points)

    def update_capabilities(self, capabilities: DeviceCapabilities) -> None:
        if capabilities.max_points is not None:
            self.points_spin.SetRange(
                capabilities.min_points, capabilities.max_points
            )
            if capabilities.max_points == capabilities.min_points:
                self.points_spin.SetValue(capabilities.max_points)
        else:
            self.points_spin.SetRange(2, 1001)

    def reset_capabilities(self) -> None:
        self.points_spin.SetRange(2, 1001)

    def set_scanning(self, scanning: bool) -> None:
        self._scanning = scanning
        self.start_button.SetLabel(
            "Varredura em andamento..." if scanning else "Iniciar varredura (F5)"
        )
        self._update_action_states()

    def _update_action_states(self) -> None:
        can_operate = self._connected and not self._scanning
        self.assistant_button.Enable(can_operate)
        self.recall_button.Enable(can_operate)
        self.start_button.Enable(can_operate)
        self.cancel_button.Enable(self._scanning)

    def set_status(self, text: str) -> None:
        self.status_text.SetLabel(text)

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self._update_action_states()
        if not connected:
            self.set_status("Desconectado. Conecte o equipamento para medir.")
